"""Phase 2 — per case: tag requirements (L5) → match (SQL) → resolve (rules) → plan (rules)
→ explain conflicts (A2) → draft answers (L6) → compose outbox (L7) → snapshot + diff.
See ARCHITECTURE.md §7."""
from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..config import settings
from ..domain import STATE_PRIORITY, track_for_section
from ..models import (
    Answer, AuditLog, Case, CaseEvent, Claim, Document, Obligation, OutboxItem, PipelineRun,
    ProfileField, Requirement, RequirementState, ReviewDecision, Segment, Topic, TopicOwner, Track, User,
)
from .. import skills as skill_lib
from . import steps
from .resolver import (
    ClaimView, RequirementView, TopicMeta, propagate_dependencies, resolve_requirement, resolve_topic,
)
from .reuse import suggestions

QUICK = ("SUPPORTED", "SUPPORTED_UNVERIFIED")


def _h(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()


def pick_area_owners(users: list[User]) -> dict[str, User]:
    """One owner per expertise area. When several people share an area, the most specialised one
    (fewest areas overall) wins — a legal-only person beats someone who covers infra AND legal.
    Ties are broken alphabetically by name. Deterministic and explainable."""
    owners: dict[str, User] = {}
    for area in {a for u in users for a in (u.expertise_areas or [])}:
        candidates = [u for u in users if area in (u.expertise_areas or [])]
        owners[area] = min(candidates, key=lambda u: (len(u.expertise_areas or []), u.name.lower()))
    return owners


def area_owners(db: Session) -> dict[str, User]:
    return pick_area_owners(db.scalars(select(User)).all())


class OwnerResolver:
    """Who owns a topic on this deal: a per-deal assignment wins, then directory expertise,
    otherwise nobody (unassigned → routed to the lead to triage, never dropped)."""

    def __init__(self, db: Session, case: Case):
        self.users = {u.id: u for u in db.scalars(select(User)).all()}
        self.by_area = area_owners(db)
        self.area_of = {t.key: t.owner_area for t in db.scalars(select(Topic)).all()}
        self.overrides = {o.topic_key: self.users.get(o.user_id)
                          for o in db.scalars(select(TopicOwner).where(TopicOwner.case_id == case.id)).all()}

    def get(self, topic: Optional[str]) -> Optional[User]:
        if not topic:
            return None
        return self.overrides.get(topic) or self.by_area.get(self.area_of.get(topic, ""))

    def source(self, topic: Optional[str]) -> str:
        if topic in self.overrides and self.overrides[topic]:
            return "deal"
        return "expertise" if self.by_area.get(self.area_of.get(topic or "", "")) else "unassigned"

    def name(self, topic: Optional[str]) -> str:
        u = self.get(topic)
        return u.name if u else ""


def load_topic_metas(db: Session, owners: "OwnerResolver") -> dict[str, TopicMeta]:
    out = {}
    for t in db.scalars(select(Topic)).all():
        o = owners.get(t.key)
        out[t.key] = TopicMeta(key=t.key, label=t.label, track=t.track, scope_level=t.scope_level,
                               comparable=t.comparable, depends_on=list(t.depends_on or []),
                               owner_area=t.owner_area, owner_name=o.name if o else "", is_meta=t.is_meta,
                               profile_fields=list(t.profile_fields or []))
    return out


def claim_views(db: Session, case_id: int) -> tuple[dict[int, ClaimView], dict[int, Claim]]:
    rows = db.scalars(select(Claim).where(or_(Claim.case_id == case_id, Claim.case_id.is_(None)),
                                          Claim.status == "active")).all()
    docs = {d.id: d for d in db.scalars(select(Document).where(
        Document.id.in_({c.document_id for c in rows} or {0}))).all()}
    views = {}
    for c in rows:
        d = docs.get(c.document_id)
        views[c.id] = ClaimView(
            id=c.id, topic_key=c.topic_key, value_text=c.value_text, value_norm=c.value_norm,
            certainty=c.certainty, scope=c.scope, source_kind=c.source_kind, quote=c.quote,
            gap_severity=c.gap_severity, valid_until=c.valid_until, speaker=c.speaker,
            scope_customer=c.scope_customer, as_of=c.as_of, order=c.id,
            document=d.filename if d else "", document_id=c.document_id, company_level=c.case_id is None,
            content_hash=d.content_hash if d else "",
        )
    return views, {c.id: c for c in rows}


def compute_topic_results(db: Session, case: Case, metas: dict[str, TopicMeta]):
    views, raw = claim_views(db, case.id)
    by_topic = defaultdict(list)
    for v in views.values():
        by_topic[v.topic_key].append(v)
    pending = {p.field for p in db.scalars(select(ProfileField).where(
        ProfileField.case_id == case.id, ProfileField.status == "pending_customer")).all()}
    today = settings.today()
    results = {}
    for key, meta in metas.items():
        results[key] = resolve_topic(meta, by_topic.get(key, []), today, case.target_date,
                                     profile_pending=bool(pending & set(meta.profile_fields)))
    propagate_dependencies(results, metas)
    return results, views


# ------------------------------------------------------------------ L5 tagging
def tag_requirements(db: Session, case: Case, run_id: int, progress: Callable) -> int:
    reqs = db.scalars(select(Requirement).where(Requirement.case_id == case.id, Requirement.tagged.is_(False))).all()
    if not reqs:
        return 0
    batches = [reqs[i:i + 20] for i in range(0, len(reqs), 20)]

    def work(batch):
        payload = [{"id": str(r.id), "section": r.section, "text": r.text,
                    **({"draft_answer": r.draft_answer} if r.draft_answer else {})} for r in batch]
        return steps.l5_tag(case, payload, run_id=run_id)

    with ThreadPoolExecutor(settings.llm_parallelism) as ex:
        outs = list(ex.map(lambda b: _safe(work, b), batches))
    n = 0
    for batch, out in zip(batches, outs):
        if out is None:
            continue
        for r in batch:
            res = out.get(str(r.id))
            if not res:
                continue
            r.topics = res.topics
            # L5's needs_customer_decision guess is not trusted: customer decisions come only from
            # customer correspondence (kind=decision) or profile fields marked pending_customer.
            r.tagged = True
            if r.kind != "question" or not r.section:
                r.track = r.track or (track_for_section(r.section))
            for dc in res.draft_claims:
                if dc.topic in r.topics:
                    db.add(Claim(case_id=case.id, document_id=r.document_id, segment_id=r.segment_id,
                                 requirement_id=r.id, topic_key=dc.topic, value_text=f"Draft answer: {r.draft_answer}",
                                 value_norm=dc.value_norm.lower(), certainty=dc.certainty, scope="this_customer",
                                 quote=r.draft_answer, source_kind="questionnaire_draft", authority_rank=1))
            n += 1
    progress(f"Tagged {n} requirement(s) with topics")
    return n


def _safe(fn, *a):
    try:
        return fn(*a)
    except Exception:
        return None


def find_followups(db: Session, case: Case) -> set[int]:
    """Customer asks that arrive AFTER we submitted answers on the same topics are follow-ups:
    the customer wasn't satisfied with what was sent, so they are new work — never duplicates."""
    reqs = db.scalars(select(Requirement).where(Requirement.case_id == case.id)).all()
    submitted = db.execute(select(Answer.requirement_id, Answer.approved_at).where(
        Answer.case_id == case.id, Answer.status == "submitted")).all()
    by_req = {r.id: r for r in reqs}
    sent_topics: dict[str, datetime] = {}
    for rid, at in submitted:
        r = by_req.get(rid)
        if r and at:
            for t in r.topics or []:
                sent_topics[t] = min(sent_topics.get(t, at), at)
    out = set()
    for a in reqs:
        if a.external_id.startswith("ASK-") and a.topics and a.created_at:
            if any(t in sent_topics and a.created_at > sent_topics[t] for t in a.topics):
                out.add(a.id)
    return out


def mark_coverage(db: Session, case: Case, followups: set[int]) -> None:
    """A customer ask whose topics are all covered by questionnaire rows is shown as 'also asked in correspondence'."""
    reqs = db.scalars(select(Requirement).where(Requirement.case_id == case.id)).all()
    q_rows = [r for r in reqs if r.kind == "question" and r.external_id and not r.external_id.startswith("ASK-") and r.topics]
    for a in reqs:
        if not a.external_id.startswith("ASK-") or a.kind == "decision" or not a.topics or a.id in followups:
            a.covered_by = [] if a.external_id.startswith("ASK-") else a.covered_by
            continue
        covering = [q.id for q in q_rows if set(q.topics) & set(a.topics)]
        covered_topics = {t for q in q_rows for t in q.topics}
        a.covered_by = covering if set(a.topics) <= covered_topics else []


# ------------------------------------------------------------------ main
def run_case(db: Session, case_id: int, run_id: int, progress: Callable[[str], None]) -> dict:
    case = db.get(Case, case_id)
    run = db.get(PipelineRun, run_id)
    tag_requirements(db, case, run_id, progress)
    db.flush()
    followups = find_followups(db, case)
    mark_coverage(db, case, followups)
    db.flush()

    owners = OwnerResolver(db, case)
    users = owners.users
    lead = users.get(case.lead_user_id)
    metas = load_topic_metas(db, owners)
    results, views = compute_topic_results(db, case, metas)
    progress("Resolved topic states")

    reqs = db.scalars(select(Requirement).where(Requirement.case_id == case.id).order_by(Requirement.id)).all()
    active = [r for r in reqs if not r.covered_by]
    req_results = {}
    for r in reqs:
        rr = resolve_requirement(RequirementView(r.id, list(r.topics or []), r.is_template, r.conditional,
                                                 r.needs_customer_decision, r.kind), results)
        req_results[r.id] = rr

    # --- follow-ups need information that arrived AFTER the follow-up (not what we already sent)
    for r in reqs:
        if r.id not in followups or req_results[r.id]["state"] not in QUICK:
            continue
        newer = db.scalar(select(Claim.id).where(
            Claim.topic_key.in_(r.topics), or_(Claim.case_id == case.id, Claim.case_id.is_(None)),
            Claim.created_at > r.created_at, Claim.source_kind != "customer_statement",
            Claim.document_id != r.document_id, Claim.certainty.in_(["confirmed", "intended"])))
        if not newer:
            req_results[r.id] = {**req_results[r.id], "state": "UNKNOWN", "unknown_kind": "research",
                                 "reason": "Customer follow-up after our submission: needs new information "
                                           "beyond what was already sent", "followup": True}
        else:
            req_results[r.id] = {**req_results[r.id], "followup": True}

    # --- conflicts: explanation + deciding question (A2)
    conflict_topics = [k for k, t in results.items() if t.state == "CONFLICTING"]

    def explain(k):
        cl = [{"id": cid, "value": views[cid].value_text, "source": views[cid].document,
               "certainty": views[cid].certainty, "speaker": views[cid].speaker} for cid in results[k].conflict]
        return k, steps.a2_conflict(case, metas[k].label, cl, run_id=run_id)

    with ThreadPoolExecutor(settings.llm_parallelism) as ex:
        for res in ex.map(lambda k: _safe(explain, k), conflict_topics):
            if res:
                k, out = res
                results[k].notes.insert(0, out.explanation)
                setattr(results[k], "deciding_question", out.deciding_question)

    # --- persist requirement states
    lead_id = case.lead_user_id
    for r in reqs:
        rr = req_results[r.id]
        wt = rr["worst_topic"]
        if rr["unknown_kind"] == "customer" or not wt:
            owner, owner_source = lead_id, "lead"
        else:
            u = owners.get(wt)
            owner, owner_source = (u.id, owners.source(wt)) if u else (lead_id, "unassigned")
        topic_detail = [{**_topic_summary(results[t], metas[t], views), "owner": owners.name(t),
                         "owner_source": owners.source(t)} for t in (r.topics or []) if t in results]
        db.add(RequirementState(run_id=run_id, case_id=case.id, requirement_id=r.id, state=rr["state"],
                                unknown_kind=rr["unknown_kind"], owner_user_id=owner,
                                detail={"reason": rr["reason"], "worst_topic": wt, "topics": topic_detail,
                                        "followup": rr.get("followup", False), "owner_source": owner_source}))
    db.flush()
    progress("Computed requirement states")

    # --- answers
    drafted = draft_answers(db, case, active, req_results, results, metas, views, run_id)
    progress(f"Drafted {drafted} answer(s)")

    # --- tracks, lifecycle, obligations
    track_info = update_tracks(db, case, reqs, req_results, users)
    update_lifecycle(db, case, reqs)

    # --- planning + outbox
    overview = build_overview(db, case, reqs, active, req_results, results, metas, views, owners, users, track_info)
    ext_ids = {r.id: (r.external_id if not r.external_id.startswith("ASK-") else "Ask") for r in reqs}
    overview["skills"] = skill_lib.evaluate(case, active, results, views, metas, owners, ext_ids)
    overview["customer_decisions"] = [
        {"track": d.track, "decision": d.decision, "condition": d.condition, "quote": d.quote,
         "status": d.status, "note": d.note}
        for d in db.scalars(select(ReviewDecision).where(ReviewDecision.case_id == case.id)
                            .order_by(ReviewDecision.id.desc())).all()]
    upsert_meta_answers(db, case, active, metas, overview)
    build_outbox(db, case, active, req_results, results, metas, owners, users, lead, run_id, overview)
    overview["next"] = next_actions(db, case, overview)
    progress("Planned next actions")

    # --- diff vs previous run
    diff = compute_diff(db, case, run_id, reqs, req_results)
    case.deal_status = _deal_status(case, overview)
    summary = {
        "overview": overview,
        "topics": {k: {**v.to_dict(), "label": metas[k].label, "track": metas[k].track,
                       "owner": owners.name(k), "owner_source": owners.source(k)}
                   for k, v in results.items()},
        "diff": diff,
    }
    return summary


def _topic_summary(r, meta: TopicMeta, views: dict[int, ClaimView]) -> dict:
    def cv(cid):
        v = views.get(cid)
        return {"id": cid, "value_text": v.value_text, "certainty": v.certainty, "document": v.document,
                "document_id": v.document_id, "speaker": v.speaker, "quote": v.quote, "scope": v.scope,
                "source_kind": v.source_kind, "company_level": v.company_level} if v else {"id": cid}
    return {
        "key": r.key, "label": meta.label, "state": r.state, "value_text": r.value_text, "value_norm": r.value_norm,
        "verified": r.verified, "blocker": r.blocker, "blocker_kind": r.blocker_kind, "blocked_by": r.blocked_by,
        "used": [cv(c) for c in r.used],
        "rejected": [{**cv(x["claim_id"]), "reason": x["reason"]} for x in r.rejected],
        "conflict": r.conflict, "overrides": r.overrides, "notes": r.notes, "draft_mismatch": r.draft_mismatch,
        "deciding_question": getattr(r, "deciding_question", None), "gaps": [cv(g) for g in r.gaps],
    }


# ------------------------------------------------------------------ answers (L6)
def _answer_format(reqs: list[Requirement]) -> str:
    tmpl = next((r for r in reqs if r.is_template), None)
    if not tmpl:
        return ""
    text = tmpl.text.split(":", 1)[-1].strip()
    return f"CUSTOMER'S REQUIRED ANSWER FORMAT: {text}"


def draft_answers(db, case, active, req_results, results, metas, views, run_id) -> int:
    all_reqs = db.scalars(select(Requirement).where(Requirement.case_id == case.id)).all()
    fmt = _answer_format(all_reqs)
    decisions = [r.text for r in all_reqs if r.kind == "decision"]
    current_values = {k: v.value_norm for k, v in results.items() if v.value_norm}
    playbooks = skill_lib.applicable_skills(case, {t for r in active for t in (r.topics or [])})
    jobs = []
    for r in active:
        rr = req_results[r.id]
        if r.is_template or not r.topics:
            continue
        if rr["state"] not in QUICK and rr["state"] != "WAITING_ON_CUSTOMER":
            continue
        if any(metas[t].is_meta for t in r.topics if t in metas):
            continue  # meta answers are generated deterministically in the overview
        claim_ids = []
        for t in r.topics:
            if t in results:
                claim_ids += [c for c in results[t].used if c not in claim_ids]
        if not claim_ids:
            continue
        claims = [{"id": c, "topic": views[c].topic_key, "value_text": views[c].value_text, "quote": views[c].quote,
                   "certainty": views[c].certainty, "source": views[c].document,
                   "speaker": views[c].speaker or None} for c in claim_ids]
        extra = [fmt] if fmt else []
        guidance = skill_lib.drafting_guidance(playbooks, list(r.topics))
        if guidance:
            extra.append(guidance)
        if rr["state"] == "WAITING_ON_CUSTOMER" and decisions:
            extra.append("CUSTOMER DECISION PENDING: " + " | ".join(decisions))
        sug = suggestions(db, case, list(r.topics), current_values, limit=1)
        if sug and sug[0]["verdict"] in ("as_is", "reword"):
            extra.append(f"REUSE TEMPLATE (from {sug[0]['source']}, verdict {sug[0]['verdict']}): {sug[0]['answer_text']}")
        extra_s = "\n".join(extra)
        h = _h(r.text, claims, extra_s)
        jobs.append((r, claims, extra_s, h))

    existing = {}
    for a in db.scalars(select(Answer).where(Answer.case_id == case.id).order_by(Answer.version)).all():
        existing[a.requirement_id] = a
    todo = [j for j in jobs if not (existing.get(j[0].id) and existing[j[0].id].input_hash == j[3])]

    # Questions that rely on exactly the same claims (e.g. Q-005 and Q-040, both "subprocessors") are
    # drafted together in one call — each still gets its own answer and its own guard checks.
    groups: dict[tuple, list] = defaultdict(list)
    for j in todo:
        r, claims, extra_s, h = j
        groups[(tuple(sorted(c["id"] for c in claims)), extra_s)].append(j)
    batches = []
    for key, js in groups.items():
        for i in range(0, len(js), 6):
            batches.append(js[i:i + 6])

    def work(batch):
        if len(batch) == 1:
            r, claims, extra_s, h = batch[0]
            return {r.id: steps.l6_draft(case, r.text, claims, extra_s, run_id=run_id)}
        _, claims, extra_s, _ = batch[0]
        try:
            got = steps.l6_draft_batch(case, [(str(r.id), r.text) for r, *_ in batch], claims, extra_s, run_id=run_id)
            return {int(k): v for k, v in got.items()}
        except Exception:  # batch failed its checks → fall back to one call per question
            out = {}
            for r, cl, ex_s, _ in batch:
                res = _safe(steps.l6_draft, case, r.text, cl, ex_s, run_id)
                if res:
                    out[r.id] = res
            return out

    results_by_req = {}
    with ThreadPoolExecutor(settings.llm_parallelism) as ex:
        for res in ex.map(lambda b: _safe(work, b), batches):
            results_by_req.update(res or {})
    outs = [results_by_req.get(j[0].id) for j in todo]
    n = 0
    for (r, claims, extra_s, h), out in zip(todo, outs):
        if out is None:
            continue
        prev = existing.get(r.id)
        if prev and prev.status == "draft":
            prev.text, prev.citations, prev.assumptions, prev.verify = out.answer, out.citations, out.assumptions, out.verify
            prev.input_hash, prev.version = h, prev.version + 1
        else:
            if prev and prev.status in ("approved", "submitted"):
                prev.status = "stale"
            db.add(Answer(case_id=case.id, requirement_id=r.id, version=(prev.version + 1) if prev else 1,
                          text=out.answer, citations=out.citations, assumptions=out.assumptions,
                          verify=out.verify + (["New information changed the sources since the last approval"] if prev else []),
                          input_hash=h, status="draft"))
        n += 1
    db.flush()
    return n


def upsert_meta_answers(db, case, active, metas, overview) -> None:
    """Questions about the process itself (delay risks, approval policy) get deterministic answers
    from the computed state — stored as normal drafts so they go through the same approval."""
    ma = overview.get("meta_answers", {})
    existing = {}
    for a in db.scalars(select(Answer).where(Answer.case_id == case.id).order_by(Answer.version)).all():
        existing[a.requirement_id] = a
    for r in active:
        keys = [t for t in (r.topics or []) if t in metas and metas[t].is_meta]
        if not keys:
            continue
        text = " ".join(ma.get(k, "") for k in keys).strip()
        h = _h("meta", text)
        prev = existing.get(r.id)
        if prev and prev.input_hash == h:
            continue
        verify = ["Computed from the deal's current blockers and approval policy; re-check before sending"]
        if prev and prev.status == "draft":
            prev.text, prev.input_hash, prev.version, prev.verify = text, h, prev.version + 1, verify
            continue
        if prev and prev.status in ("approved", "submitted"):
            prev.status = "stale"
        db.add(Answer(case_id=case.id, requirement_id=r.id, version=(prev.version + 1) if prev else 1, text=text,
                      citations=[], assumptions=[], verify=verify, input_hash=h, status="draft"))
    db.flush()


# ------------------------------------------------------------------ tracks / lifecycle
def update_tracks(db, case, reqs, req_results, users) -> dict:
    tracks = {t.track: t for t in db.scalars(select(Track).where(Track.case_id == case.id)).all()}
    for r in reqs:
        if r.track and r.track not in tracks and not r.covered_by:
            t = Track(case_id=case.id, track=r.track, requested="inferred")
            db.add(t)
            tracks[r.track] = t
    db.flush()
    info = {}
    for name, t in tracks.items():
        rs = [r for r in reqs if r.track == name and not r.covered_by]
        states = Counter(req_results[r.id]["state"] for r in rs)
        quick = sum(states[s] for s in QUICK)
        computed = "not_started" if not rs else ("ready_to_submit" if quick == len(rs) else "gathering")
        if t.manual_stage and t.manual_stage_at and any(
                r.created_at and r.created_at > t.manual_stage_at for r in rs):
            db.add(AuditLog(case_id=case.id, action="track_stage_reverted", entity="track", entity_id=t.id,
                            details={"track": name, "from": t.manual_stage, "reason": "New customer requirements arrived"}))
            t.manual_stage, t.manual_stage_at = None, None
        info[name] = {"track": name, "requested": t.requested, "total": len(rs), "quick": quick,
                      "by_state": dict(states), "computed_stage": computed, "manual_stage": t.manual_stage,
                      "stage": t.manual_stage or computed, "id": t.id}
    apply_review_decisions(db, case, tracks, info)
    return info


SUBMITTED_STAGES = ("submitted", "customer_follow_up")


def apply_review_decisions(db, case, tracks: dict, info: dict) -> None:
    """Customer sign-off ('Security is approved', 'all reviews approved') moves a track automatically —
    but ONLY if we had submitted that track, the decision arrived after the submission, and nothing in the
    track is open. Otherwise the decision is held with the reason. Conditions become obligations."""
    now = datetime.now(timezone.utc)
    for d in db.scalars(select(ReviewDecision).where(ReviewDecision.case_id == case.id,
                                                     ReviewDecision.status == "pending")
                        .order_by(ReviewDecision.id)).all():
        targets = [n for n, i in info.items() if i["total"] > 0] if d.track == "ALL" else [d.track]
        applied, held = [], []
        for name in targets:
            t, i = tracks.get(name), info.get(name)
            if not t or not i:
                held.append(f"{name}: no such review on this deal")
                continue
            if t.manual_stage in ("approved", "approved_with_conditions", "rejected"):
                continue  # already decided
            if t.manual_stage not in SUBMITTED_STAGES:
                held.append(f"{name}: not submitted yet")
                continue
            if t.manual_stage_at and d.created_at and d.created_at < t.manual_stage_at:
                held.append(f"{name}: decision arrived before the submission")
                continue
            if i["quick"] < i["total"]:
                held.append(f"{name}: {i['total'] - i['quick']} open requirement(s)")
                continue
            t.manual_stage, t.manual_stage_at = d.decision, now
            i["manual_stage"] = i["stage"] = d.decision
            i["decided_by_customer"] = d.quote
            applied.append(name)
            db.add(AuditLog(case_id=case.id, action="track_stage_from_customer", entity="track", entity_id=t.id,
                            details={"track": name, "to": d.decision, "quote": d.quote}))
            if d.decision == "approved_with_conditions" and d.condition:
                db.add(Obligation(case_id=case.id, text=f"{name}: {d.condition}", source=f"decision:{d.id}"))
        if applied and not held:
            d.status, d.note = "applied", f"Applied to {', '.join(applied)}"
        else:
            d.note = "; ".join(([f"Applied to {', '.join(applied)}"] if applied else []) + held)
    db.flush()


def update_lifecycle(db, case, reqs) -> None:
    if case.lifecycle == "completed" and case.lifecycle_at:
        new = [r for r in reqs if r.created_at and r.created_at > case.lifecycle_at]
        if new:
            case.lifecycle, case.lifecycle_at = "in_progress", datetime.now(timezone.utc)
            db.add(AuditLog(case_id=case.id, action="lifecycle_reverted",
                            details={"reason": f"{len(new)} new customer requirement(s) arrived"}))
            if case.deal_status == "won":
                case.deal_status = "active"
                db.add(AuditLog(case_id=case.id, action="deal_status_changed",
                                details={"frm": "won", "to": "active", "reason": "Deal reopened by new customer requirements"}))
    if case.lifecycle == "final_approved" and case.lifecycle_at:
        have = {o.source for o in db.scalars(select(Obligation).where(Obligation.case_id == case.id)).all()}
        for r in reqs:
            if r.created_at and r.created_at > case.lifecycle_at and f"req:{r.id}" not in have:
                db.add(Obligation(case_id=case.id, text=f"Post-approval request: {r.text}", source=f"req:{r.id}"))


def _deal_status(case: Case, overview: dict) -> str:
    if case.deal_status in ("on_hold", "won", "lost"):
        return case.deal_status
    return "at_risk" if overview["deadline"]["at_risk"] else "active"


# ------------------------------------------------------------------ overview (the 5 panels)
def build_overview(db, case, reqs, active, req_results, results, metas, views, owners, users, track_info) -> dict:
    today = settings.today()
    by_state = Counter(req_results[r.id]["state"] for r in active)
    ext = {r.id: (r.external_id if not r.external_id.startswith("ASK-") else "Ask") for r in reqs}

    # requirements referencing each topic (incl. transitive dependents)
    topic_reqs = defaultdict(set)
    for r in active:
        for t in r.topics or []:
            topic_reqs[t].add(r.id)
    dependents = defaultdict(set)
    for k, m in metas.items():
        for d in m.depends_on:
            dependents[d].add(k)

    def impacted(topic, seen=None):
        seen = seen or set()
        if topic in seen:
            return set()
        seen.add(topic)
        out = set(topic_reqs.get(topic, set()))
        for dep in dependents.get(topic, ()):
            if results[dep].state not in QUICK:
                out |= impacted(dep, seen)
        return out

    relevant_topics = {t for r in active for t in (r.topics or [])}
    # include dependencies of relevant topics (closure)
    frontier = list(relevant_topics)
    while frontier:
        t = frontier.pop()
        for d in metas[t].depends_on if t in metas else []:
            if d not in relevant_topics:
                relevant_topics.add(d)
                frontier.append(d)

    def owner_name(topic):
        m = metas.get(topic)
        return (owners.name(topic) or "Unassigned") if m else ""

    known = []
    for k in sorted(relevant_topics):
        r = results[k]
        if r.state in QUICK and not metas[k].is_meta:
            known.append({"topic": k, "label": metas[k].label, "track": metas[k].track, "state": r.state,
                          "value_text": r.value_text, "verified": r.verified,
                          "sources": sorted({views[c].document for c in r.used if c in views}),
                          "company_level": any(views[c].company_level for c in r.used if c in views),
                          "notes": r.notes[:2],
                          "draft_mismatch": bool(r.draft_mismatch)})

    blocking = []
    for k in sorted(relevant_topics):
        r = results[k]
        if r.state in ("BLOCKED", "CONFLICTING"):
            imp = impacted(k)
            blocking.append({
                "topic": k, "label": metas[k].label, "track": metas[k].track, "state": r.state,
                "kind": r.blocker_kind or ("conflict" if r.state == "CONFLICTING" else ""),
                "blocker": r.blocker or (r.notes[0] if r.notes else "Sources disagree"),
                "blocked_by": [metas[d].label for d in r.blocked_by],
                "owner": owner_name(k), "impacted": sorted(ext[i] for i in imp), "impact_count": len(imp),
                "deciding_question": getattr(r, "deciding_question", None),
            })
    blocking.sort(key=lambda b: (b["kind"] == "dependency", -b["impact_count"]))

    # critical path: root unresolved topics (not blocked by others) ranked by how much they unblock
    roots = []
    for k in relevant_topics:
        r = results[k]
        if r.state in ("UNKNOWN", "CONFLICTING", "BLOCKED") and r.blocker_kind != "dependency":
            imp = impacted(k)
            chain_targets = sorted({metas[d].label for d in _transitive_dependents(k, dependents, results)})
            if imp:
                roots.append({"topic": k, "label": metas[k].label, "state": r.state, "owner": owner_name(k),
                              "unblocks": len(imp), "unblocks_ids": sorted(ext[i] for i in imp),
                              "chain": chain_targets})
    roots.sort(key=lambda x: -x["unblocks"])

    unresolved = []
    for r in active:
        rr = req_results[r.id]
        if rr["state"] in QUICK:
            continue
        wt = rr["worst_topic"]
        tr = results.get(wt) if wt else None
        unresolved.append({
            "requirement_id": r.id, "external_id": ext[r.id], "text": r.text, "track": r.track,
            "state": rr["state"], "kind": rr["unknown_kind"], "is_template": r.is_template,
            "owner": users[case.lead_user_id].name if rr["unknown_kind"] == "customer" else (owner_name(wt) if wt else ""),
            "reason": rr["reason"] or (tr.blocker if tr and tr.blocker else (tr.notes[0] if tr and tr.notes else
                                                                                 "No admissible source yet")),
        })
    unresolved.sort(key=lambda u: (STATE_PRIORITY.index(u["state"]), u["external_id"]))

    days_left = (case.target_date - today).days if case.target_date else None
    risk_reasons = []
    if days_left is not None and days_left < 0:
        risk_reasons.append(f"Target date passed {abs(days_left)} day(s) ago")
    elif days_left is not None and days_left <= 21 and blocking:
        risk_reasons.append(f"{len(blocking)} blocker(s) with {days_left} day(s) to target")
    expired = [b for b in blocking if b["kind"] == "expiry"]
    if expired:
        risk_reasons.append("Evidence expired or expiring before target: " + ", ".join(b["label"] for b in expired))

    events = [{"kind": e.kind, "text": e.text, "date_text": e.date_text}
              for e in db.scalars(select(CaseEvent).where(CaseEvent.case_id == case.id)).all()]

    customer_reviews = [{"track": t["track"], "requested": t["requested"]} for t in track_info.values()
                        if t["requested"] in ("requested", "possible")]

    meta_answers = _meta_answers(blocking, unresolved, active, req_results, results, ext)

    return {
        "as_of": today.isoformat(),
        "total": len(active),
        "counts": dict(by_state),
        "covered_asks": len([r for r in reqs if r.covered_by]),
        "tracks": sorted(track_info.values(), key=lambda t: t["track"]),
        "customer_reviews": customer_reviews,
        "known": known,
        "unresolved": unresolved,
        "blocking": blocking,
        "critical_path": roots[:8],
        "events": events,
        "meta_answers": meta_answers,
        # Unresolved topics in play that nobody in the directory owns → the lead must pick someone.
        "unassigned": [
            {"topic": k, "label": metas[k].label, "area": metas[k].owner_area,
             "requirements": sorted(ext[i] for i in impacted(k))}
            for k in sorted(relevant_topics)
            if results[k].state not in QUICK and owners.source(k) == "unassigned" and not metas[k].is_meta
        ],
        "deadline": {"target_date": case.target_date.isoformat() if case.target_date else None,
                     "days_left": days_left, "at_risk": bool(risk_reasons), "reasons": risk_reasons},
    }


def _transitive_dependents(k, dependents, results, seen=None):
    seen = seen or set()
    for d in dependents.get(k, ()):
        if d not in seen and results[d].state not in QUICK:
            seen.add(d)
            _transitive_dependents(d, dependents, results, seen)
    return seen


def _meta_answers(blocking, unresolved, active, req_results, results, ext) -> dict:
    """Deterministic answers for questions about the process itself (no LLM)."""
    delay = [f"{b['label']}: {b['blocker']}" for b in blocking if b["kind"] != "dependency"][:8]
    unverified = sorted({ext[r.id] for r in active if req_results[r.id]["state"] == "SUPPORTED_UNVERIFIED"})
    return {
        "meta.delay_risks": ("Items currently likely to delay approval: " + "; ".join(delay) + ".")
        if delay else "No blocking items are currently identified.",
        "meta.human_approval_required": (
            "All external responses are approved by the case lead before submission. "
            + (f"These currently rely on draft or unverified sources and need owner confirmation first: {', '.join(unverified)}."
               if unverified else "No responses currently rely on unverified sources.")),
    }


# ------------------------------------------------------------------ outbox
def build_outbox(db, case, active, req_results, results, metas, owners, users, lead, run_id, overview) -> None:
    ext = {r.id: r.external_id if not r.external_id.startswith("ASK-") else f"Ask: {r.text[:60]}" for r in active}
    drafts: list[dict] = []

    # internal asks: root-cause topics grouped by owner. Nothing is ever dropped: a topic nobody owns
    # goes to the deal lead as a "find an owner" item.
    per_owner = defaultdict(list)

    def route(k: str, item: dict) -> None:
        owner = owners.get(k)
        if owner:
            if not any(i["topic"] == k for i in per_owner[owner.id]):
                per_owner[owner.id].append(item)
            return
        if lead is None or any(i["topic"] == k for i in per_owner[lead.id]):
            return
        area = metas[k].owner_area if k in metas else "?"
        per_owner[lead.id].append({
            **item, "state": "UNASSIGNED", "label": f"Find an owner · {item['label']}",
            "question": (f"Nobody in the directory covers '{area}', so this has no owner. Who should answer it? "
                         f"Assign them on the requirement (Owner → Reassign) or add the area to someone in People. "
                         f"The open question is: {item['question']}")})

    for root in overview["critical_path"] + [
            {"topic": k} for k, r in results.items()
            if r.state in ("UNKNOWN", "CONFLICTING", "BLOCKED") and r.blocker_kind != "dependency"]:
        k = root["topic"]
        r = results[k]
        reqs_for = sorted({ext[x.id] for x in active if k in (x.topics or [])})
        if not reqs_for and not root.get("unblocks"):
            continue
        if r.state == "CONFLICTING":
            q = getattr(r, "deciding_question", None) or f"Sources disagree on {metas[k].label.lower()}. Which is correct for {case.customer_name}?"
        elif r.blocker_kind == "expiry":
            q = f"{r.blocker}. Please provide the current/renewed evidence."
        elif r.blocker_kind == "gap":
            q = f"Open gap: \"{r.blocker}\". Can you resolve it and share evidence we can cite?"
        else:
            q = f"What is the {metas[k].label.lower()} for {case.customer_name}'s deployment? Please point to a source we can cite."
        route(k, {"topic": k, "label": metas[k].label, "state": r.state, "question": q,
                  "unblocks": root.get("unblocks_ids") or reqs_for})
    # follow-ups: the topic looks answered, but the customer wants more — ask the topic owner directly
    for r in active:
        rr = req_results[r.id]
        if not rr.get("followup") or rr["state"] in QUICK or not rr["worst_topic"]:
            continue
        k = rr["worst_topic"]
        if k in metas:
            route(k, {"topic": k, "label": f"Customer follow-up · {metas[k].label}", "state": "FOLLOW_UP",
                      "question": f"The customer followed up after our submission: \"{r.text}\" "
                                  "What we sent wasn't enough. Can you provide this, with evidence we can cite?",
                      "unblocks": [ext[r.id]]})
    # playbook heads-ups: prepare what the customer is likely to ask next, before they ask
    for h in overview.get("skills", {}).get("heads_up", []):
        if h["already_requested"]:
            continue
        route(h["topic"], {"topic": h["topic"], "label": f"Heads-up ({h['skill']}) · {h['title']}",
                           "state": "HEADS_UP", "question": h["message"], "unblocks": []})
    for uid, items in per_owner.items():
        u = users[uid]
        drafts.append({"kind": "internal_ask", "recipient": u.name, "recipient_user_id": uid, "items": items,
                       "topic_keys": [i["topic"] for i in items],
                       "requirement_ids": [x.id for x in active if set(x.topics or []) & {i["topic"] for i in items}]})

    # customer: one consolidated question list (undefined controls + pending decisions)
    contact = _customer_contact(db, case)
    templ = [r for r in active if r.is_template]
    cust_items = []
    if templ:
        ids = [r.external_id for r in templ]
        cust_items.append({"question": f"Please share the full question text for controls {ids[0]}–{ids[-1]} "
                                       f"({len(ids)} items). Our copy only contains placeholder text, so we cannot answer them yet.",
                           "requirements": ids})
    for r in active:
        if req_results[r.id]["unknown_kind"] == "customer" and not r.is_template:
            cust_items.append({"question": (f"Please confirm: {r.text}" if r.kind == "decision" or r.conditional
                                            else r.text), "requirements": [ext[r.id]]})
    if cust_items:
        drafts.append({"kind": "customer_question", "recipient": contact, "items": cust_items,
                       "requirement_ids": [r.id for r in active if req_results[r.id]["unknown_kind"] == "customer"],
                       "topic_keys": []})

    research = [r for r in active if req_results[r.id]["unknown_kind"] == "research"]
    if research:
        drafts.append({"kind": "acknowledgement", "recipient": contact,
                       "items": [{"requirement": ext[r.id], "track": r.track} for r in research],
                       "requirement_ids": [r.id for r in research], "topic_keys": []})

    # One answer package per recipient, built only from APPROVED answers (grouped by track inside).
    # Internal status is never passed to the message writer.
    approved = {a.requirement_id for a in db.scalars(select(Answer).where(
        Answer.case_id == case.id, Answer.status == "approved")).all()}
    ready = sorted([r for r in active if r.id in approved], key=lambda r: (r.track, r.external_id))
    if ready:
        drafts.append({"kind": "answer_package", "recipient": contact,
                       "items": [{"requirement": ext[r.id], "track": r.track} for r in ready],
                       "requirement_ids": [r.id for r in ready], "topic_keys": []})

    # reconcile with existing items (keep approved/sent ones; supersede stale drafts)
    existing = db.scalars(select(OutboxItem).where(OutboxItem.case_id == case.id)).all()
    # Only LIVE messages count as "already exists". If a set of questions comes back after its earlier
    # version was withdrawn (superseded / no longer needed / answered), it must be drafted again.
    by_fp = {o.fingerprint: o for o in existing if o.status in ("draft", "approved", "sent")}
    keep = set()
    new_items = []
    for d in drafts:
        fp = _h(d["kind"], d["recipient"], d.get("track"), d["items"])
        keep.add(fp)
        if fp in by_fp:
            continue
        new_items.append((d, fp))

    lead_name = lead.name if lead else "Deal lead"

    def compose(arg):
        d, fp = arg
        # List-style customer messages are templated: exact, consistent, free. Only internal asks use the LLM.
        if d["kind"] in TEMPLATED:
            return TEMPLATED[d["kind"]](d, case, lead_name)
        return steps.l7_message(d["kind"], d["recipient"], lead_name, case.customer_name, d["items"], run_id=run_id)

    with ThreadPoolExecutor(settings.llm_parallelism) as ex:
        msgs = list(ex.map(lambda a: _safe(compose, a), new_items))
    for (d, fp), m in zip(new_items, msgs):
        subject = m.subject if m else _fallback_subject(d, case)
        body = m.body if m else _fallback_body(d)
        db.add(OutboxItem(case_id=case.id, kind=d["kind"], recipient=d["recipient"],
                          recipient_user_id=d.get("recipient_user_id"), subject=subject, body=body,
                          items=d["items"], requirement_ids=d["requirement_ids"], topic_keys=d["topic_keys"],
                          fingerprint=fp, status="draft"))
    kinds_now = {r.id: req_results[r.id]["unknown_kind"] for r in active}
    open_heads_up = {h["topic"] for h in overview.get("skills", {}).get("heads_up", []) if not h["already_requested"]}

    def everything_resolved(o: OutboxItem) -> bool:
        """Has everything this message asked for been resolved since it was written?"""
        if o.kind == "internal_ask":
            return all(results[k].state in QUICK and k not in open_heads_up for k in o.topic_keys if k in results)
        if o.kind == "customer_question":
            return all(kinds_now.get(i) != "customer" for i in o.requirement_ids or [])
        if o.kind == "acknowledgement":
            return all(kinds_now.get(i) != "research" for i in o.requirement_ids or [])
        return False

    now = datetime.now(timezone.utc)
    for o in existing:
        if o.fingerprint in keep:
            continue
        if o.status == "draft":
            o.status = "superseded"
        elif o.status == "approved":
            # Never leave a stale message ready to send: either nothing is needed any more,
            # or a fresh draft (built above) replaces it.
            o.status = "resolved" if everything_resolved(o) else "superseded"
        elif o.status == "sent" and o.kind in ("internal_ask", "customer_question"):
            if everything_resolved(o):
                o.status, o.answered_at = "answered", now
    for o in existing:
        if o.status == "sent" and o.kind == "internal_ask" and o.topic_keys:
            spoke = db.scalar(select(Claim.id).where(Claim.case_id == case.id, Claim.topic_key.in_(o.topic_keys),
                                                     Claim.speaker.ilike(f"%{o.recipient}%"),
                                                     Claim.created_at > o.sent_at))
            if spoke:
                o.status, o.answered_at = "answered", datetime.now(timezone.utc)
    db.flush()


def _first(name: str) -> str:
    return (name or "").split(",")[0].split()[0] if name else "there"


def _by_track(items, key="requirement"):
    groups = defaultdict(list)
    for it in items:
        groups[it.get("track") or "General"].append(it[key])
    return "\n".join(f"- {t}: {', '.join(v)}" for t, v in sorted(groups.items()))


def _tpl_ack(d, case, lead):
    n = len(d["items"])
    return steps.MessageOut(
        subject=f"{case.customer_name}: {n} item(s) being confirmed",
        body=(f"Hi {_first(d['recipient'])},\n\nThank you. We've received your requests and are confirming the "
              f"following {n} item(s) with our team:\n\n{_by_track(d['items'])}\n\n"
              f"We'll follow up once each one is confirmed.\n\nBest regards,\n{lead}"))


def _tpl_customer_question(d, case, lead):
    lines = "\n\n".join(f"{i}. {it['question']}" for i, it in enumerate(d["items"], 1))
    n = len(d["items"])
    return steps.MessageOut(
        subject=f"{case.customer_name}: {n} item(s) we need from you",
        body=(f"Hi {_first(d['recipient'])},\n\nTo complete our responses we need the following from you:\n\n{lines}\n\n"
              f"Thank you,\n{lead}"))


def _tpl_answer_package(d, case, lead):
    n = len(d["items"])
    return steps.MessageOut(
        subject=f"{case.customer_name}: responses for {n} item(s)",
        body=(f"Hi {_first(d['recipient'])},\n\nPlease find attached our responses to the following {n} item(s), "
              f"with supporting evidence and accountable owners:\n\n{_by_track(d['items'])}\n\n"
              f"Let us know if anything needs clarification.\n\nBest regards,\n{lead}"))


TEMPLATED = {"acknowledgement": _tpl_ack, "customer_question": _tpl_customer_question,
             "answer_package": _tpl_answer_package}


def _customer_contact(db, case) -> str:
    if case.customer_contacts:
        c = case.customer_contacts[0]
        return c.get("name") or "Customer procurement"
    names = Counter(r.requester for r in db.scalars(select(Requirement).where(
        Requirement.case_id == case.id, Requirement.requester != "")).all())
    for n, _ in names.most_common():
        if "sourcing" in n.lower() or "procurement" in n.lower():
            return n
    return "Customer procurement"


def _fallback_subject(d, case):
    return {"internal_ask": f"{case.customer_name}: questions for you",
            "customer_question": "Clarifications needed",
            "acknowledgement": "Received: confirming a few items internally",
            "answer_package": f"{d.get('track', '')} responses"}.get(d["kind"], "Update")


def _fallback_body(d):
    lines = []
    for i, it in enumerate(d["items"], 1):
        lines.append(f"{i}. " + (it.get("question") or it.get("requirement") or json.dumps(it)))
    return "\n".join(lines)


def next_actions(db, case, overview) -> list[dict]:
    acts = []
    reviewed = [t for t in overview["tracks"] if t["total"] > 0]
    if reviewed and case.lifecycle == "in_progress" and all(
            t["stage"] in ("approved", "approved_with_conditions") for t in reviewed):
        acts.append({"kind": "lifecycle", "label": "All reviews approved by the customer: mark the deal Completed "
                                                   "(Profile & settings)", "status": "ready", "unblocks": 0})
    for o in db.scalars(select(OutboxItem).where(OutboxItem.case_id == case.id,
                                                 OutboxItem.status.in_(["draft", "approved"]))).all():
        n = len(o.requirement_ids or [])
        label = {"internal_ask": f"Send {len(o.items)} question(s) to {o.recipient}",
                 "customer_question": f"Send {len(o.items)} request(s) to {o.recipient}",
                 "acknowledgement": f"Acknowledge {len(o.items)} item(s) to {o.recipient} while we confirm",
                 "answer_package": f"Review & approve {len(o.items)} {o.items and ''}answer(s)"}[o.kind]
        if o.kind == "answer_package":
            label = f"Submit {len(o.items)} approved answer(s) to {o.recipient}"
        acts.append({"kind": o.kind, "label": label, "outbox_id": o.id, "status": o.status, "unblocks": n,
                     "recipient": o.recipient})
    overdue = []
    today = settings.today()
    for o in db.scalars(select(OutboxItem).where(OutboxItem.case_id == case.id, OutboxItem.status == "sent")).all():
        if o.expected_reply_by and o.expected_reply_by < today:
            overdue.append({"kind": "follow_up", "label": f"Follow up with {o.recipient} (reply expected {o.expected_reply_by})",
                            "outbox_id": o.id, "status": "overdue", "unblocks": len(o.requirement_ids or [])})
    order = {"lifecycle": -1, "internal_ask": 0, "customer_question": 1, "follow_up": 0, "answer_package": 2,
             "acknowledgement": 3}
    acts = overdue + acts
    acts.sort(key=lambda a: (order.get(a["kind"], 5), -a["unblocks"]))
    return acts


# ------------------------------------------------------------------ diff
def compute_diff(db, case, run_id, reqs, req_results) -> dict:
    prev_run = db.scalar(select(PipelineRun).where(PipelineRun.case_id == case.id, PipelineRun.status == "done",
                                                   PipelineRun.id != run_id).order_by(PipelineRun.id.desc()))
    if not prev_run:
        return {"previous_run": None, "changes": [], "new": len(reqs), "removed": 0}
    prev = {s.requirement_id: s.state for s in db.scalars(select(RequirementState).where(
        RequirementState.run_id == prev_run.id)).all()}
    changes, new = [], 0
    for r in reqs:
        cur = req_results[r.id]["state"]
        if r.id not in prev:
            new += 1
            changes.append({"requirement_id": r.id, "external_id": r.external_id, "text": r.text[:140],
                            "from": None, "to": cur})
        elif prev[r.id] != cur:
            changes.append({"requirement_id": r.id, "external_id": r.external_id, "text": r.text[:140],
                            "from": prev[r.id], "to": cur})
    removed = len(set(prev) - {r.id for r in reqs})
    return {"previous_run": prev_run.id, "changes": changes, "new": new, "removed": removed}
