"""LLM steps L1–L7 + A2. Each returns validated Pydantic objects; code-side guards reject
hallucinated quotes, unknown topics and ungrounded numbers. See ARCHITECTURE.md §8."""
from __future__ import annotations

import json
import re
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

from ..domain import DOC_TYPES, TOPIC_KEYS, TOPICS, TRACKS
from ..llm import call_json


def norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


def quote_ok(quote: str, text: str) -> bool:
    q = norm_ws(quote).strip(" .\"'")
    return bool(q) and q in norm_ws(text)


def topic_list_text(include_meta: bool = True) -> str:
    return "\n".join(
        f"- {t['key']}: {t['label']} — {t['description']}"
        for t in TOPICS if include_meta or not t["is_meta"]
    )


def segments_block(segs: list[tuple[int, str]]) -> str:
    return "<segments>\n" + "\n".join(f"[{i}] {t}" for i, t in segs) + "\n</segments>"


def case_context(case) -> str:
    if case is None:
        return "CONTEXT: Supplier company-wide library (no specific customer)."
    aliases = ", ".join(case.aliases or [])
    return (f"CURRENT CUSTOMER: {case.customer_name} (aliases: {aliases or 'none'}); industry: {case.industry}; "
            f"jurisdiction: {case.jurisdiction}; service: {case.service}; engagement: {case.engagement_type}.")


# ------------------------------------------------------------------ L1 classify
class ClassifyOut(BaseModel):
    doc_type: Literal[tuple(DOC_TYPES)]  # type: ignore
    scope: Literal["this_customer", "generic", "other_customer", "unknown"]
    scope_customer: Optional[str] = None
    as_of: Optional[str] = None
    author: Optional[str] = None
    customer_sourced: bool = False
    rationale: str = ""


def l1_classify(case, filename: str, text: str, run_id=None) -> ClassifyOut:
    body = f"{case_context(case)}\nFILENAME: {filename}\n<document>\n{text[:6000]}\n</document>"
    out = call_json("L1_classify", "l1_classify", body, ClassifyOut, tier="fast", run_id=run_id)
    # deterministic guard: "NOT <customer>" marks another customer's material
    if case is not None:
        names = [case.customer_name] + list(case.aliases or [])
        for n in names:
            first = n.split()[0] if n else ""
            # Uppercase "NOT" only: "not Northstar's pilot configuration" is a generic doc, not another customer's.
            if first and re.search(rf"\bNOT\s+(?i:{re.escape(first)})\b", text):
                out.scope = "other_customer"
    return out


# ------------------------------------------------------------------ L2 columns
class ColumnsOut(BaseModel):
    id_col: Optional[str] = None
    section_col: Optional[str] = None
    question_col: str
    answer_col: Optional[str] = None
    status_col: Optional[str] = None
    note_col: Optional[str] = None


def l2_columns(headers: list[str], rows: list[dict], run_id=None) -> ColumnsOut:
    body = json.dumps({"headers": headers, "sample_rows": rows[:5]}, ensure_ascii=False)

    def check(o: ColumnsOut):
        for v in o.model_dump().values():
            if v is not None and v not in headers:
                return f"'{v}' is not one of the headers {headers}"
    return call_json("L2_columns", "l2_columns", body, ColumnsOut, tier="fast", run_id=run_id, extra_check=check)


# ------------------------------------------------------------------ L3 customer asks
class Ask(BaseModel):
    segment: int
    text: str
    requester: Optional[str] = None
    track: str
    kind: Literal["question", "decision"] = "question"
    conditional: bool = False
    quote: str

    @field_validator("track")
    @classmethod
    def _track(cls, v):
        return v if v in TRACKS else "Supplier"


class ReviewReq(BaseModel):
    track: str
    status: Literal["requested", "possible"] = "requested"
    quote: str = ""


class Event(BaseModel):
    segment: int
    kind: Literal["deadline", "cadence", "milestone"]
    text: str
    date_text: str = ""
    quote: str = ""


class Decision(BaseModel):
    track: str
    decision: Literal["approved", "approved_with_conditions", "rejected"]
    condition: Optional[str] = None
    quote: str

    @field_validator("track")
    @classmethod
    def _track(cls, v):
        return v if v in TRACKS or v == "ALL" else "ALL" if v.lower() in ("all", "everything") else v


class AsksOut(BaseModel):
    asks: list[Ask] = Field(default_factory=list)
    reviews_requested: list[ReviewReq] = Field(default_factory=list)
    events: list[Event] = Field(default_factory=list)
    review_decisions: list[Decision] = Field(default_factory=list)


def l3_customer_asks(case, segs: list[tuple[int, str]], run_id=None) -> AsksOut:
    seg_map = dict(segs)
    body = f"{case_context(case)}\n{segments_block(segs)}"

    all_text = " ".join(seg_map.values())

    def check(o: AsksOut):
        bad = [a.quote for a in o.asks if a.segment not in seg_map or not quote_ok(a.quote, seg_map[a.segment])]
        bad += [d.quote for d in o.review_decisions if not quote_ok(d.quote, all_text)]
        if bad:
            return f"These quotes are not verbatim substrings of the text: {bad[:5]}"
        unknown = [d.track for d in o.review_decisions if d.track not in TRACKS and d.track != "ALL"]
        if unknown:
            return f"Unknown tracks {unknown}. Use one of {TRACKS} or ALL."
    return call_json("L3_customer_asks", "l3_customer_asks", body, AsksOut, tier="strong", run_id=run_id, extra_check=check)


# ------------------------------------------------------------------ L4 claims
class ClaimOut(BaseModel):
    segment: int
    topic: str
    value_text: str
    value_norm: str = ""
    certainty: Literal["confirmed", "intended", "hedged", "question", "gap"]
    gap_severity: Optional[Literal["blocking", "caveat"]] = None
    valid_until: Optional[str] = None
    speaker: Optional[str] = None
    applies_to: Literal["this_customer", "generic", "other_customer"]
    quote: str


class ClaimsOut(BaseModel):
    claims: list[ClaimOut] = Field(default_factory=list)


def l4_claims(case, doc_meta: str, segs: list[tuple[int, str]], run_id=None) -> tuple[list[ClaimOut], int]:
    """Returns (valid claims, number rejected by guards)."""
    seg_map = dict(segs)
    body = f"{case_context(case)}\nDOCUMENT: {doc_meta}\n\n{segments_block(segs)}"
    static = f"TOPIC LIST:\n{topic_list_text(include_meta=False)}"  # identical every call → prompt-cached

    def check(o: ClaimsOut):
        bad_topics = sorted({c.topic for c in o.claims if c.topic not in TOPIC_KEYS})
        if bad_topics:
            return f"Unknown topic keys {bad_topics}. Use only keys from the TOPIC LIST."
        bad_q = [c.quote for c in o.claims if c.segment not in seg_map or not quote_ok(c.quote, seg_map[c.segment])]
        if len(bad_q) > max(1, len(o.claims) // 5):
            return f"These quotes are not verbatim substrings of their segment: {bad_q[:5]}"
    out = call_json("L4_claims", "l4_claims", body, ClaimsOut, tier="strong", run_id=run_id, extra_check=check,
                    system_extra=static)
    good = [c for c in out.claims
            if c.topic in TOPIC_KEYS and c.segment in seg_map and quote_ok(c.quote, seg_map[c.segment])]
    return good, len(out.claims) - len(good)


# ------------------------------------------------------------------ L5 tag requirements
class DraftClaim(BaseModel):
    topic: str
    value_norm: str
    certainty: Literal["intended", "hedged"] = "hedged"


class TagResult(BaseModel):
    id: str
    topics: list[str] = Field(default_factory=list)
    needs_customer_decision: bool = False
    draft_claims: list[DraftClaim] = Field(default_factory=list)


class TagOut(BaseModel):
    results: list[TagResult]


def l5_tag(case, reqs: list[dict], run_id=None) -> dict[str, TagResult]:
    """reqs: [{id, section, text, draft_answer}]"""
    ids = {r["id"] for r in reqs}
    body = f"{case_context(case)}\n\nREQUIREMENTS:\n" + json.dumps(reqs, ensure_ascii=False, indent=0)
    static = f"TOPIC LIST:\n{topic_list_text()}"  # identical every call → prompt-cached

    def check(o: TagOut):
        bad = sorted({t for r in o.results for t in r.topics if t not in TOPIC_KEYS})
        if bad:
            return f"Unknown topic keys {bad}. Use only keys from the TOPIC LIST."
        missing = ids - {r.id for r in o.results}
        if missing:
            return f"Missing results for ids {sorted(missing)}"
    out = call_json("L5_tag", "l5_tag_requirements", body, TagOut, tier="fast", run_id=run_id, extra_check=check,
                    system_extra=static)
    return {r.id: r for r in out.results}


# ------------------------------------------------------------------ L6 draft answer
class DraftOut(BaseModel):
    answer: str
    citations: list[int] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    verify: list[str] = Field(default_factory=list)


_NUM = re.compile(r"\d+(?:[.,]\d+)?")


def l6_draft(case, requirement_text: str, claims: list[dict], extra: str = "", run_id=None) -> DraftOut:
    """claims: [{id, value_text, quote, certainty, source}] — admissible only."""
    allowed = {c["id"] for c in claims}
    grounding = " ".join(f"{c['value_text']} {c['quote']}" for c in claims) + " " + requirement_text + " " + extra
    body = (f"{case_context(case)}\n\nQUESTION: {requirement_text}\n\nADMISSIBLE CLAIMS:\n"
            + json.dumps(claims, ensure_ascii=False, indent=0) + (f"\n\n{extra}" if extra else ""))

    def check(o: DraftOut):
        return _draft_problem(o, allowed, grounding)
    return call_json("L6_draft", "l6_draft_answer", body, DraftOut, tier="strong", run_id=run_id, extra_check=check)


def _draft_problem(o: "DraftOut", allowed: set[int], grounding: str) -> Optional[str]:
    cited = {int(x) for x in re.findall(r"\[c(\d+)\]", o.answer)} | set(o.citations)
    if not cited:
        return "The answer must cite at least one claim like [c12]."
    bad = cited - allowed
    if bad:
        return f"Cited claim ids {sorted(bad)} are not in the admissible claims."
    stray = [n for n in _NUM.findall(re.sub(r"\[c\d+\]", "", o.answer)) if n not in grounding]
    if stray:
        return f"Numbers {stray} do not appear in any provided claim. Remove them."
    return None


class BatchDraft(DraftOut):
    id: str


class BatchDraftOut(BaseModel):
    answers: list[BatchDraft]


def l6_draft_batch(case, questions: list[tuple[str, str]], claims: list[dict], extra: str = "",
                   run_id=None) -> dict[str, DraftOut]:
    """Draft several questions that share exactly the same admissible claims in one call.
    Every answer passes the same guards as a single draft."""
    allowed = {c["id"] for c in claims}
    ids = {q for q, _ in questions}
    grounding = " ".join(f"{c['value_text']} {c['quote']}" for c in claims) + " " + \
        " ".join(t for _, t in questions) + " " + extra
    body = (f"{case_context(case)}\n\nQUESTIONS:\n" + json.dumps([{"id": i, "question": t} for i, t in questions],
                                                              ensure_ascii=False, indent=0)
            + "\n\nADMISSIBLE CLAIMS (shared by all questions):\n" + json.dumps(claims, ensure_ascii=False, indent=0)
            + (f"\n\n{extra}" if extra else ""))

    def check(o: BatchDraftOut):
        got = {a.id for a in o.answers}
        if got != ids:
            return f"Return exactly one answer per question id. Expected {sorted(ids)}, got {sorted(got)}."
        for a in o.answers:
            p = _draft_problem(a, allowed, grounding)
            if p:
                return f"Answer {a.id}: {p}"
    out = call_json("L6_draft_batch", "l6_draft_batch", body, BatchDraftOut, tier="strong", run_id=run_id,
                    extra_check=check)
    return {a.id: DraftOut(answer=a.answer, citations=a.citations, assumptions=a.assumptions, verify=a.verify)
            for a in out.answers}


# ------------------------------------------------------------------ L7 message
class MessageOut(BaseModel):
    subject: str
    body: str


def l7_message(kind: str, recipient: str, lead: str, customer: str, items: list[dict], run_id=None) -> MessageOut:
    body = json.dumps({"kind": kind, "recipient": recipient, "lead": lead, "customer": customer,
                       "item_count": len(items), "items": items},
                      ensure_ascii=False, indent=0)
    return call_json("L7_message", "l7_message", body, MessageOut, tier="fast", run_id=run_id)


# ------------------------------------------------------------------ A2 conflict
class ConflictOut(BaseModel):
    explanation: str
    deciding_question: str


def a2_conflict(case, topic_label: str, claims: list[dict], run_id=None) -> ConflictOut:
    body = f"{case_context(case)}\nTOPIC: {topic_label}\nCLAIMS:\n" + json.dumps(claims, ensure_ascii=False, indent=0)
    return call_json("A2_conflict", "a2_conflict", body, ConflictOut, tier="fast", run_id=run_id)
