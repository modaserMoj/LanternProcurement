"""Deterministic resolver — no LLM. Decides admissibility, ranking, conflicts, gaps, expiry,
dependencies and the state of each topic and requirement. See ARCHITECTURE.md §7.

Pure functions over plain dataclasses so every rule is unit-testable.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Optional

from ..domain import SOURCE_RANK, STATE_PRIORITY, UNKNOWN_KIND

UNRESOLVED = {"UNKNOWN", "CONFLICTING", "BLOCKED"}
NON_ANSWERS = {"unspecified", "unknown", "tbd", "separate", "not_specified", "n/a", "none_stated"}


@dataclass
class ClaimView:
    id: int
    topic_key: str
    value_text: str
    value_norm: str
    certainty: str
    scope: str
    source_kind: str
    quote: str = ""
    gap_severity: Optional[str] = None
    valid_until: Optional[date] = None
    speaker: str = ""
    scope_customer: str = ""
    as_of: Optional[date] = None
    order: int = 0  # ingestion order, tiebreak for freshness
    document: str = ""
    document_id: int = 0
    company_level: bool = False
    content_hash: str = ""  # identical files (e.g. a library copy and a deal copy) are one source

    @property
    def source_key(self):
        return self.content_hash or self.document_id

    @property
    def freshness(self):
        return (self.as_of or date.min, self.order)


@dataclass
class TopicMeta:
    key: str
    label: str
    track: str
    scope_level: str
    comparable: bool
    depends_on: list[str]
    owner_area: str
    owner_name: str = ""
    is_meta: bool = False
    profile_fields: list[str] = field(default_factory=list)


@dataclass
class TopicResult:
    key: str
    state: str
    value_norm: str = ""
    value_text: str = ""
    used: list[int] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)
    conflict: list[int] = field(default_factory=list)
    overrides: list[dict] = field(default_factory=list)
    gaps: list[int] = field(default_factory=list)
    blocker: Optional[str] = None
    blocker_kind: Optional[str] = None  # gap | expiry | dependency
    blocked_by: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    draft_mismatch: list[dict] = field(default_factory=list)
    verified: bool = False
    owner_area: str = ""
    customer_decided: bool = False

    def to_dict(self):
        return self.__dict__.copy()


def effective_rank(c: ClaimView, topic: TopicMeta) -> int:
    base = SOURCE_RANK.get(c.source_kind, 2)
    if c.source_kind == "internal_message" and c.certainty == "confirmed":
        # A confirmed statement by the topic's accountable owner outranks a draft config.
        if topic.owner_name and c.speaker and topic.owner_name.lower() in c.speaker.lower():
            base = SOURCE_RANK["internal_confirmed"]
    if c.certainty == "hedged":
        base -= 1
    return base


def admissibility(c: ClaimView, topic: TopicMeta) -> Optional[str]:
    """Returns a rejection reason, or None if the claim may be used for this customer."""
    if c.source_kind == "prior_customer_answer" or c.scope == "other_customer":
        who = c.scope_customer or "a prior customer"
        return f"Other customer ({who}): useful context, but not evidence for this customer"
    if c.source_kind == "questionnaire_draft":
        return "Existing draft answer in the working questionnaire: no traceable source"
    if c.certainty == "question":
        return "Open question, not a statement"
    if c.scope == "generic" and topic.scope_level == "deployment" and c.certainty != "gap":
        # A generic *capability* can't establish this customer's configuration — but a generic *gap*
        # ("the company-wide subprocessor list isn't approved") blocks every customer, so it stays.
        return "Generic platform capability: doesn't establish this customer's configuration"
    return None


def resolve_topic(
    topic: TopicMeta,
    claims: list[ClaimView],
    today: date,
    target_date: Optional[date] = None,
    profile_pending: bool = False,
) -> TopicResult:
    r = TopicResult(key=topic.key, state="UNKNOWN", owner_area=topic.owner_area)

    if topic.is_meta:
        r.state = "SUPPORTED_UNVERIFIED"
        r.notes.append("Answered from the system's own computed state")
        return r

    admissible: list[ClaimView] = []
    drafts: list[ClaimView] = []
    for c in claims:
        reason = admissibility(c, topic)
        if reason:
            r.rejected.append({"claim_id": c.id, "reason": reason})
            if c.source_kind == "questionnaire_draft":
                drafts.append(c)
            if c.certainty == "question":
                r.notes.append(f"Open question raised: \"{c.value_text}\"")
        else:
            admissible.append(c)

    gaps = [c for c in admissible if c.certainty == "gap"]
    stmts = []
    for c in admissible:
        if c.certainty == "gap":
            continue
        if c.value_norm in NON_ANSWERS:
            # "inference geography is separate" says the value is unknown — it is not support.
            r.notes.append(f"Source says the value is not established: \"{c.value_text}\"")
            continue
        stmts.append(c)
    stmts.sort(key=lambda c: (effective_rank(c, topic), c.freshness), reverse=True)

    # The customer stating their own decision settles a pending customer decision.
    decisions = [s for s in stmts if s.source_kind == "customer_statement" and s.certainty in ("confirmed", "intended")]
    if decisions:
        r.customer_decided = True
        if profile_pending:
            profile_pending = False
            r.notes.append(f"Customer decision received: \"{decisions[0].value_text}\"")

    # --- gaps: a blocking gap stays open unless a later, at-least-as-authoritative confirmed statement clears it
    open_gaps = []
    for g in gaps:
        g_rank = effective_rank(g, topic)
        cleared = any(
            s.certainty == "confirmed" and effective_rank(s, topic) >= g_rank and s.freshness > g.freshness
            for s in stmts
        )
        if cleared:
            r.notes.append(f"Earlier gap resolved: \"{g.value_text}\"")
        elif g.gap_severity == "caveat":
            r.notes.append(f"Caveat: {g.value_text}")
            r.gaps.append(g.id)
        else:
            open_gaps.append(g)
            r.gaps.append(g.id)

    # --- evidence expiry: judge the freshest evidence statement that carries a validity date
    dated = sorted([s for s in stmts if s.valid_until], key=lambda s: s.freshness, reverse=True)
    expiry_blocker = None
    if dated:
        vu = dated[0].valid_until
        if vu < today:
            expiry_blocker = f"Evidence expired on {vu.isoformat()}"
        elif target_date and vu < target_date:
            expiry_blocker = f"Evidence expires {vu.isoformat()}, before the target date {target_date.isoformat()}"
        elif (vu - today).days <= 45:
            r.notes.append(f"Evidence expires soon ({vu.isoformat()})")
        # older dated evidence superseded by the newest one
        for old in dated[1:]:
            r.notes.append(f"Superseded evidence: \"{old.value_text}\"")
        stmts = [s for s in stmts if not s.valid_until or s is dated[0]]

    # --- value + conflicts
    if stmts:
        top = stmts[0]
        top_rank = effective_rank(top, topic)
        r.value_norm, r.value_text = top.value_norm, top.value_text
        if topic.comparable:
            same_tier = [s for s in stmts if effective_rank(s, topic) == top_rank]
            # Same authority but clearly older (both dated) → superseded, not a conflict.
            superseded = [s for s in same_tier if top.as_of and s.as_of and s.as_of < top.as_of]
            for s in superseded:
                if s.value_norm != top.value_norm:
                    r.notes.append(f"Superseded by newer source: \"{s.value_text}\"")
            same_tier = [s for s in same_tier if s not in superseded]
            # A conflict needs two *different* sources disagreeing; facets of one document — or two copies
            # of the same file — don't conflict.
            valued = [s for s in same_tier if s.value_norm]
            if len({s.value_norm for s in valued}) > 1 and any(
                    a.value_norm != b.value_norm and a.source_key != b.source_key for a in valued for b in valued):
                r.conflict = [s.id for s in same_tier]
            r.used = [s.id for s in same_tier]
            for s in stmts:
                if effective_rank(s, topic) < top_rank:
                    if s.value_norm and s.value_norm != top.value_norm:
                        r.overrides.append({"winner": top.id, "loser": s.id,
                                            "reason": "Higher-authority or customer-specific source takes precedence"})
                    else:
                        r.used.append(s.id)
        else:
            r.used = [s.id for s in stmts[:6]]
        r.verified = top_rank >= SOURCE_RANK["internal_confirmed"] and top.certainty == "confirmed"

    # --- draft answers that contradict what the sources support
    for d in drafts:
        if r.value_norm and d.value_norm and d.value_norm != r.value_norm:
            r.draft_mismatch.append({"claim_id": d.id, "draft": d.value_norm, "supported": r.value_norm})

    # --- state
    if open_gaps:
        r.state, r.blocker, r.blocker_kind = "BLOCKED", open_gaps[0].value_text, "gap"
        r.notes.extend(f"Gap: {g.value_text}" for g in open_gaps[1:])
    elif expiry_blocker:
        r.state, r.blocker, r.blocker_kind = "BLOCKED", expiry_blocker, "expiry"
    elif r.conflict:
        r.state = "CONFLICTING"
    elif not stmts:
        r.state = "WAITING_ON_CUSTOMER" if profile_pending else "UNKNOWN"
    elif profile_pending:
        r.state = "WAITING_ON_CUSTOMER"
        r.notes.append("A customer decision is pending that may change this answer")
    elif r.verified:
        r.state = "SUPPORTED"
    else:
        r.state = "SUPPORTED_UNVERIFIED"
    return r


def propagate_dependencies(results: dict[str, TopicResult], topics: dict[str, TopicMeta]) -> None:
    """A topic that can't be answered because a topic it depends on is unresolved becomes BLOCKED
    (critical path). Runs to a fixed point."""
    for _ in range(6):
        changed = False
        for key, r in results.items():
            meta = topics.get(key)
            if not meta:
                continue
            unresolved = [d for d in meta.depends_on if d in results and results[d].state in UNRESOLVED]
            if r.state not in ("SUPPORTED", "SUPPORTED_UNVERIFIED"):
                if sorted(unresolved) != sorted(r.blocked_by):
                    r.blocked_by = unresolved
                    changed = True
            if r.state == "UNKNOWN" and unresolved:
                labels = ", ".join(f"{topics[d].label} ({results[d].state.lower()})" for d in unresolved)
                r.state, r.blocker, r.blocker_kind = "BLOCKED", f"Depends on unresolved: {labels}", "dependency"
                changed = True
        if not changed:
            break


@dataclass
class RequirementView:
    id: int
    topics: list[str]
    is_template: bool = False
    conditional: bool = False
    needs_customer_decision: bool = False
    kind: str = "question"


def resolve_requirement(req: RequirementView, results: dict[str, TopicResult]) -> dict:
    """Combine topic results into a requirement state (worst topic wins)."""
    if req.is_template:
        return {"state": "REQUIREMENT_UNDEFINED", "unknown_kind": "customer", "topics": [],
                "reason": "Placeholder control: the question text is missing; the customer must supply it",
                "worst_topic": None}
    if not req.topics:
        return {"state": "UNKNOWN", "unknown_kind": "research", "topics": [],
                "reason": "Not mapped to any known topic; needs manual triage", "worst_topic": None}
    trs = [results[t] for t in req.topics if t in results]
    states = [t.state for t in trs] or ["UNKNOWN"]
    worst = min(states, key=STATE_PRIORITY.index)
    reason = ""
    if req.kind == "decision":
        # The customer owns this decision, whatever the state of related topics — until they state it.
        if not any(t.customer_decided for t in trs):
            worst, reason = "WAITING_ON_CUSTOMER", "A decision the customer has not made yet"
    elif req.needs_customer_decision and worst in ("UNKNOWN", "SUPPORTED", "SUPPORTED_UNVERIFIED"):
        worst, reason = "WAITING_ON_CUSTOMER", "Depends on a decision the customer has not made yet"
    elif req.conditional and worst == "UNKNOWN":
        worst, reason = "WAITING_ON_CUSTOMER", "Customer to confirm whether this review applies"
    worst_topic = next((t.key for t in trs if t.state == worst), trs[0].key if trs else None)
    return {"state": worst, "unknown_kind": UNKNOWN_KIND[worst], "topics": req.topics,
            "reason": reason, "worst_topic": worst_topic}
