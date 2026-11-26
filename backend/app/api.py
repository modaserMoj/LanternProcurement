"""REST API. Permissions are enforced here (not just hidden in the UI). See ARCHITECTURE.md §2, §15."""
from __future__ import annotations

import csv
import io
import math
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from . import jobs
from .agent import ask as agent_ask
from .config import settings
from .db import get_db
from .domain import AREAS, DOC_TYPES, MANUAL_STAGES, PROFILE_FIELDS, STATES, TOPICS, TRACKS
from .llm import llm_available, model_for
from .models import (
    Answer, AnswerLibrary, AuditLog, Case, CaseEvent, Claim, Document, LLMCall, Obligation, OutboxItem,
    PipelineRun, ProfileField, Requirement, RequirementState, Segment, Topic, TopicOwner, Track, User,
)
from .pipeline import reuse
from .pipeline.ingest import parse_date, store_document
from .pipeline.parsers import supported_extensions

router = APIRouter(prefix="/api")


# ------------------------------------------------------------------ auth (prototype: user switcher)
def current_user(x_user_id: Optional[str] = Header(None), db: Session = Depends(get_db)) -> User:
    if not x_user_id:
        raise HTTPException(401, "Select a user (X-User-Id header missing)")
    u = db.get(User, int(x_user_id))
    if not u:
        raise HTTPException(401, "Unknown user")
    return u


def is_admin(u: User) -> bool:
    return u.role == "admin"


def get_case_for(db: Session, case_id: int, u: User) -> Case:
    c = db.get(Case, case_id)
    if not c:
        raise HTTPException(404, "Deal not found")
    if not (is_admin(u) or c.lead_user_id == u.id):
        raise HTTPException(403, "Only the deal's lead or an admin can access this deal")
    return c


def require_admin(u: User):
    if not is_admin(u):
        raise HTTPException(403, "Only admins can do this")


def audit(db, case_id, u, action, entity="", entity_id=None, **details):
    db.add(AuditLog(case_id=case_id, user_id=u.id if u else None, action=action, entity=entity,
                    entity_id=entity_id, details=details))


def latest_run(db: Session, case_id: int, status="done") -> Optional[PipelineRun]:
    return db.scalar(select(PipelineRun).where(PipelineRun.case_id == case_id, PipelineRun.status == status)
                     .order_by(PipelineRun.id.desc()))


def active_run(db: Session, case_id: Optional[int]) -> Optional[PipelineRun]:
    q = select(PipelineRun).where(PipelineRun.status.in_(["queued", "running"]))
    q = q.where(PipelineRun.case_id == case_id) if case_id else q.where(PipelineRun.case_id.is_(None))
    return db.scalar(q.order_by(PipelineRun.id.desc()))


def run_dict(r: Optional[PipelineRun]) -> Optional[dict]:
    if not r:
        return None
    return {"id": r.id, "trigger": r.trigger, "status": r.status, "progress": r.progress,
            "started_at": r.started_at, "finished_at": r.finished_at, "error": r.error[:500] if r.error else ""}


def user_dict(u: Optional[User]) -> Optional[dict]:
    if not u:
        return None
    return {"id": u.id, "name": u.name, "email": u.email, "title": u.title, "role": u.role,
            "expertise_areas": u.expertise_areas, "knowledge": u.knowledge, "typical_response": u.typical_response}


# ------------------------------------------------------------------ meta
@router.get("/health")
def health():
    ok = llm_available()
    return {"llm_available": ok, "model_fast": model_for("fast") if ok else None,
            "model_strong": model_for("strong") if ok else None, "as_of": settings.today().isoformat(),
            "supported_extensions": supported_extensions()}


@router.get("/meta")
def meta():
    return {"tracks": TRACKS, "states": STATES, "doc_types": DOC_TYPES, "manual_stages": MANUAL_STAGES, "areas": AREAS,
            "profile_fields": [{"key": k, "label": l, "help": h} for k, l, h in PROFILE_FIELDS],
            "topics": TOPICS, "supported_extensions": supported_extensions()}


@router.get("/users")
def users(db: Session = Depends(get_db)):
    return [user_dict(u) for u in db.scalars(select(User).order_by(User.role, User.name)).all()]


@router.get("/me")
def me(u: User = Depends(current_user)):
    return user_dict(u)


# ------------------------------------------------------------------ cases
class ProfileIn(BaseModel):
    value: str = ""
    status: str = "unknown"


class CaseIn(BaseModel):
    customer_name: str
    aliases: list[str] = []
    industry: str
    jurisdiction: str
    service: str
    engagement_type: str = "pilot"
    target_date: Optional[date] = None
    lead_user_id: int
    profile: dict[str, ProfileIn] = {}
    customer_contacts: list[dict] = []
    notes: str = ""


def case_card(db: Session, c: Case) -> dict:
    run = latest_run(db, c.id)
    ov = (run.summary or {}).get("overview", {}) if run else {}
    lead = db.get(User, c.lead_user_id)
    days_left = (c.target_date - settings.today()).days if c.target_date else None
    blocking = ov.get("blocking", [])
    return {
        "id": c.id, "customer_name": c.customer_name, "industry": c.industry, "jurisdiction": c.jurisdiction,
        "service": c.service, "engagement_type": c.engagement_type, "target_date": c.target_date,
        "days_left": days_left, "deal_status": c.deal_status, "lifecycle": c.lifecycle,
        "lead": user_dict(lead), "counts": ov.get("counts", {}), "total": ov.get("total", 0),
        "tracks": ov.get("tracks", []),
        "top_blocker": blocking[0] if blocking else None, "blocker_count": len(blocking),
        "last_run": run_dict(run), "active_run": run_dict(active_run(db, c.id)),
        "documents": db.scalar(select(func.count(Document.id)).where(Document.case_id == c.id)) or 0,
    }


@router.get("/cases")
def list_cases(u: User = Depends(current_user), db: Session = Depends(get_db), lead_id: Optional[int] = None):
    q = select(Case).order_by(Case.created_at.desc())
    if not is_admin(u):
        q = q.where(Case.lead_user_id == u.id)
    elif lead_id:
        q = q.where(Case.lead_user_id == lead_id)
    return [case_card(db, c) for c in db.scalars(q).all()]


@router.post("/cases")
def create_case(body: CaseIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    require_admin(u)
    if not db.get(User, body.lead_user_id):
        raise HTTPException(400, "Lead not found in directory")
    c = Case(customer_name=body.customer_name.strip(), aliases=[a.strip() for a in body.aliases if a.strip()],
             industry=body.industry, jurisdiction=body.jurisdiction, service=body.service,
             engagement_type=body.engagement_type, target_date=body.target_date, lead_user_id=body.lead_user_id,
             customer_contacts=body.customer_contacts, notes=body.notes, created_by=u.id)
    db.add(c)
    db.flush()
    for key, _, _ in PROFILE_FIELDS:
        p = body.profile.get(key) or ProfileIn()
        db.add(ProfileField(case_id=c.id, field=key, value=p.value, status=p.status if p.value or p.status != "value" else "unknown",
                            source="form"))
    audit(db, c.id, u, "case_created", "case", c.id, lead=body.lead_user_id)
    db.commit()
    return case_card(db, c)


@router.get("/cases/{case_id}")
def get_case(case_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    c = get_case_for(db, case_id, u)
    card = case_card(db, c)
    card.update({"aliases": c.aliases, "customer_contacts": c.customer_contacts, "notes": c.notes,
                 "can_edit": True, "is_admin": is_admin(u)})
    return card


class CasePatch(BaseModel):
    lead_user_id: Optional[int] = None
    deal_status: Optional[str] = None
    lifecycle: Optional[str] = None
    target_date: Optional[date] = None
    customer_contacts: Optional[list[dict]] = None


@router.patch("/cases/{case_id}")
def patch_case(case_id: int, body: CasePatch, u: User = Depends(current_user), db: Session = Depends(get_db)):
    c = get_case_for(db, case_id, u)
    if body.lead_user_id is not None and body.lead_user_id != c.lead_user_id:
        require_admin(u)
        audit(db, c.id, u, "lead_reassigned", "case", c.id, frm=c.lead_user_id, to=body.lead_user_id)
        c.lead_user_id = body.lead_user_id
    if body.deal_status:
        if body.deal_status not in ("active", "at_risk", "on_hold", "won", "lost"):
            raise HTTPException(400, "Invalid deal status")
        audit(db, c.id, u, "deal_status_changed", "case", c.id, frm=c.deal_status, to=body.deal_status)
        c.deal_status = body.deal_status
    if body.lifecycle:
        if body.lifecycle not in ("in_progress", "completed", "final_approved"):
            raise HTTPException(400, "Invalid lifecycle")
        if c.lifecycle == "final_approved":
            raise HTTPException(409, "This deal is final-approved and locked. New changes become obligations.")
        audit(db, c.id, u, "lifecycle_changed", "case", c.id, frm=c.lifecycle, to=body.lifecycle)
        c.lifecycle, c.lifecycle_at = body.lifecycle, datetime.now(timezone.utc)
    if body.target_date is not None:
        audit(db, c.id, u, "target_date_changed", "case", c.id, frm=str(c.target_date), to=str(body.target_date))
        c.target_date = body.target_date
    if body.customer_contacts is not None:
        c.customer_contacts = body.customer_contacts
    db.commit()
    if body.target_date is not None:
        jobs.enqueue(c.id, "recompute", "Target date changed", u.id)
    return get_case(case_id, u, db)


@router.post("/cases/{case_id}/recompute")
def recompute(case_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    c = get_case_for(db, case_id, u)
    return {"run_id": jobs.enqueue(c.id, "recompute", "Manual re-analysis", u.id)}


# ------------------------------------------------------------------ overview + requirements
@router.get("/cases/{case_id}/overview")
def overview(case_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    c = get_case_for(db, case_id, u)
    run = latest_run(db, c.id)
    ov = (run.summary or {}).get("overview") if run else None
    obligations = [{"id": o.id, "text": o.text, "status": o.status, "due": o.due}
                   for o in db.scalars(select(Obligation).where(Obligation.case_id == c.id)).all()]
    return {"case": get_case(case_id, u, db), "overview": ov, "run": run_dict(run),
            "active_run": run_dict(active_run(db, c.id)), "diff": (run.summary or {}).get("diff") if run else None,
            "obligations": obligations}


def _answers_by_req(db, case_id):
    out = {}
    for a in db.scalars(select(Answer).where(Answer.case_id == case_id).order_by(Answer.version)).all():
        out[a.requirement_id] = a
    return out


@router.get("/cases/{case_id}/requirements")
def requirements(case_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    c = get_case_for(db, case_id, u)
    run = latest_run(db, c.id)
    states = {s.requirement_id: s for s in db.scalars(select(RequirementState).where(
        RequirementState.run_id == run.id)).all()} if run else {}
    answers = _answers_by_req(db, c.id)
    users = {x.id: x.name for x in db.scalars(select(User)).all()}
    out = []
    for r in db.scalars(select(Requirement).where(Requirement.case_id == c.id).order_by(Requirement.id)).all():
        s = states.get(r.id)
        a = answers.get(r.id)
        out.append({"id": r.id, "external_id": r.external_id, "text": r.text, "section": r.section, "track": r.track,
                    "kind": r.kind, "is_template": r.is_template, "topics": r.topics, "requester": r.requester,
                    "covered_by": r.covered_by, "from_correspondence": r.external_id.startswith("ASK-"),
                    "state": s.state if s else "PENDING", "unknown_kind": s.unknown_kind if s else None,
                    "owner": users.get(s.owner_user_id) if s else None,
                    "reason": (s.detail or {}).get("reason") if s else None,
                    "answer_status": a.status if a else None, "answer_id": a.id if a else None,
                    "draft_answer": r.draft_answer})
    return out


@router.get("/requirements/{req_id}")
def requirement_detail(req_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    r = db.get(Requirement, req_id)
    if not r:
        raise HTTPException(404)
    c = get_case_for(db, r.case_id, u)
    run = latest_run(db, c.id)
    s = db.scalar(select(RequirementState).where(RequirementState.run_id == run.id,
                                                 RequirementState.requirement_id == r.id)) if run else None
    history = db.execute(select(RequirementState.state, PipelineRun.id, PipelineRun.trigger, PipelineRun.started_at)
                         .join(PipelineRun, PipelineRun.id == RequirementState.run_id)
                         .where(RequirementState.requirement_id == r.id).order_by(PipelineRun.id)).all()
    hist, last = [], None
    for st, rid, trig, at in history:
        if st != last:
            hist.append({"state": st, "run_id": rid, "trigger": trig, "at": at})
            last = st
    answers = db.scalars(select(Answer).where(Answer.requirement_id == r.id).order_by(Answer.version.desc())).all()
    seg = db.get(Segment, r.segment_id) if r.segment_id else None
    doc = db.get(Document, r.document_id)
    topics_summary = (run.summary or {}).get("topics", {}) if run else {}
    current_values = {k: v.get("value_norm") for k, v in topics_summary.items() if v.get("value_norm")}
    meta_answer = None
    if any(t.startswith("meta.") for t in r.topics or []) and run:
        ma = (run.summary or {}).get("overview", {}).get("meta_answers", {})
        meta_answer = " ".join(ma.get(t, "") for t in r.topics if t in ma)
    owner = db.get(User, s.owner_user_id) if s and s.owner_user_id else None
    return {
        "requirement": {"id": r.id, "external_id": r.external_id, "text": r.text, "section": r.section,
                        "track": r.track, "kind": r.kind, "is_template": r.is_template, "topics": r.topics,
                        "requester": r.requester, "conditional": r.conditional, "covered_by": r.covered_by,
                        "draft_answer": r.draft_answer,
                        "source": {"document": doc.filename if doc else "", "document_id": r.document_id,
                                   "segment": seg.text if seg else "", "locator": seg.locator if seg else {}}},
        "state": s.state if s else None, "unknown_kind": s.unknown_kind if s else None,
        "detail": s.detail if s else None, "owner": user_dict(owner), "history": hist,
        "answers": [{"id": a.id, "version": a.version, "text": a.text, "citations": a.citations,
                     "assumptions": a.assumptions, "verify": a.verify, "status": a.status,
                     "approved_by": a.approved_by, "approved_at": a.approved_at} for a in answers],
        "meta_answer": meta_answer,
        "reuse": reuse.suggestions(db, c, list(r.topics or []), current_values),
    }


# ------------------------------------------------------------------ answers
class ApproveIn(BaseModel):
    acknowledge_unverified: bool = False


def _approve(db: Session, c: Case, a: Answer, u: User, run: PipelineRun, ack: bool) -> Optional[str]:
    """Approve one answer. Returns an error message instead of approving when a rule says no."""
    if a.status != "draft":
        return f"Answer is {a.status}; only drafts can be approved"
    s = db.scalar(select(RequirementState).where(RequirementState.run_id == run.id,
                                                 RequirementState.requirement_id == a.requirement_id)) if run else None
    if not s or s.state not in ("SUPPORTED", "SUPPORTED_UNVERIFIED", "WAITING_ON_CUSTOMER"):
        return f"Cannot approve: requirement is {s.state if s else 'unresolved'}"
    if s.state != "SUPPORTED" and not ack:
        return ("This answer relies on draft/unverified sources or a pending customer decision. "
                "Confirm you have verified it (acknowledge_unverified).")
    a.status, a.approved_by, a.approved_at = "approved", u.id, datetime.now(timezone.utc)
    audit(db, c.id, u, "answer_approved", "answer", a.id, requirement_id=a.requirement_id, state=s.state,
          note="on behalf of lead" if u.id != c.lead_user_id else "")
    r = db.get(Requirement, a.requirement_id)
    topics = (run.summary or {}).get("topics", {})
    snapshot = {t: topics.get(t, {}).get("value_norm") for t in (r.topics or []) if topics.get(t, {}).get("value_norm")}
    db.add(AnswerLibrary(source_case_id=c.id, source_label=f"{c.customer_name} ({r.external_id})", industry=c.industry,
                         topics=list(r.topics or []), requirement_text=r.text, answer_text=a.text,
                         config_snapshot=snapshot, approved_by=u.id))
    return None


class BulkApproveIn(BaseModel):
    answer_ids: list[int]
    acknowledge_unverified: bool = False


@router.post("/cases/{case_id}/answers/approve")
def approve_bulk(case_id: int, body: BulkApproveIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    c = get_case_for(db, case_id, u)
    run = latest_run(db, c.id)
    approved, skipped = [], []
    for aid in body.answer_ids:
        a = db.get(Answer, aid)
        if not a or a.case_id != c.id:
            skipped.append({"answer_id": aid, "reason": "not found in this deal"})
            continue
        err = _approve(db, c, a, u, run, body.acknowledge_unverified)
        (skipped.append({"answer_id": aid, "reason": err}) if err else approved.append(aid))
    db.commit()
    if approved:
        jobs.enqueue(c.id, "recompute", f"{len(approved)} answer(s) approved", u.id)
    return {"approved": approved, "skipped": skipped}


@router.post("/answers/{answer_id}/approve")
def approve_answer(answer_id: int, body: ApproveIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    a = db.get(Answer, answer_id)
    if not a:
        raise HTTPException(404)
    c = get_case_for(db, a.case_id, u)
    run = latest_run(db, c.id)
    err = _approve(db, c, a, u, run, body.acknowledge_unverified)
    if err:
        raise HTTPException(409, err)
    r = db.get(Requirement, a.requirement_id)
    db.commit()
    # Re-plan so the answer package to the customer reflects the newly approved answer.
    jobs.enqueue(c.id, "recompute", f"Answer approved ({r.external_id})", u.id)
    return {"ok": True}


class AnswerEdit(BaseModel):
    text: str


@router.patch("/answers/{answer_id}")
def edit_answer(answer_id: int, body: AnswerEdit, u: User = Depends(current_user), db: Session = Depends(get_db)):
    a = db.get(Answer, answer_id)
    if not a:
        raise HTTPException(404)
    c = get_case_for(db, a.case_id, u)
    if a.status != "draft":
        raise HTTPException(409, "Only drafts can be edited")
    audit(db, c.id, u, "answer_edited", "answer", a.id)
    a.text = body.text
    a.verify = list(a.verify or []) + ([] if "Edited by lead" in (a.verify or []) else ["Edited by lead"])
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ documents
def doc_dict(d: Document, db: Session) -> dict:
    n_claims = db.scalar(select(func.count(Claim.id)).where(Claim.document_id == d.id)) or 0
    n_platform = len(promotable_claims(db, d)) if d.case_id and d.status == "extracted" else 0
    n_reqs = db.scalar(select(func.count(Requirement.id)).where(Requirement.document_id == d.id)) or 0
    meta = {k: v for k, v in (d.meta or {}).items() if k != "rows"}
    return {"id": d.id, "case_id": d.case_id, "filename": d.filename, "size": d.size, "is_paste": d.is_paste,
            "uploaded_at": d.uploaded_at, "doc_type": d.doc_type, "scope": d.scope, "scope_customer": d.scope_customer,
            "as_of": d.as_of, "as_of_text": d.as_of_text, "author": d.author, "customer_sourced": d.customer_sourced,
            "tags_source": d.tags_source, "rationale": d.rationale, "status": d.status, "error": d.error,
            "version_of": d.version_of, "meta": meta, "claims": n_claims, "requirements": n_reqs,
            "platform_claims": n_platform, "promoted_to": (d.meta or {}).get("promoted_to"),
            "promoted_from_case": (d.meta or {}).get("promoted_from_case")}


@router.get("/cases/{case_id}/documents")
def list_documents(case_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    c = get_case_for(db, case_id, u)
    docs = db.scalars(select(Document).where(Document.case_id == c.id).order_by(Document.id)).all()
    return {"documents": [doc_dict(d, db) for d in docs], "active_run": run_dict(active_run(db, c.id))}


async def _ingest_files(db, case_id, files, u, trigger_prefix):
    created, outcomes = [], []
    for f in files:
        data = await f.read()
        name = f.filename or "upload"
        doc, outcome = store_document(db, case_id, name, data, u.id)
        outcomes.append({"filename": name, "outcome": outcome, "document_id": doc.id})
        if outcome in ("new", "new_version"):
            created.append(doc.id)
    db.commit()
    run_id = None
    if created:
        run_id = jobs.enqueue(case_id, "ingest", f"{trigger_prefix}: {len(created)} file(s)", u.id, document_ids=created)
    return {"run_id": run_id, "files": outcomes}


@router.post("/cases/{case_id}/documents")
async def upload(case_id: int, files: list[UploadFile] = File(...), u: User = Depends(current_user),
                 db: Session = Depends(get_db)):
    c = get_case_for(db, case_id, u)
    if c.lifecycle == "final_approved":
        pass  # allowed: new requirements become obligations
    return await _ingest_files(db, c.id, files, u, "Upload")


class PasteIn(BaseModel):
    text: str
    author: str = ""
    as_of: str = ""
    title: str = ""


@router.post("/cases/{case_id}/paste")
def paste(case_id: int, body: PasteIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    c = get_case_for(db, case_id, u)
    if not body.text.strip():
        raise HTTPException(400, "Nothing to add")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    name = (body.title.strip() or f"pasted-{stamp}") + ".txt"
    doc, outcome = store_document(db, c.id, name, body.text.encode("utf-8"), u.id, is_paste=True,
                                  author=body.author.strip(), as_of_text=body.as_of.strip())
    db.commit()
    if outcome not in ("new", "new_version"):
        return {"run_id": None, "outcome": outcome}
    rid = jobs.enqueue(c.id, "ingest", f"Pasted update from {body.author or 'unknown'}", u.id, document_ids=[doc.id])
    return {"run_id": rid, "outcome": outcome, "document_id": doc.id}


@router.get("/documents/{doc_id}")
def document_detail(doc_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    d = db.get(Document, doc_id)
    if not d:
        raise HTTPException(404)
    if d.case_id:
        get_case_for(db, d.case_id, u)
    segs = db.scalars(select(Segment).where(Segment.document_id == d.id).order_by(Segment.ord)).all()
    claims = db.scalars(select(Claim).where(Claim.document_id == d.id)).all()
    labels = {t["key"]: t["label"] for t in TOPICS}
    reqs = db.scalars(select(Requirement).where(Requirement.document_id == d.id)).all()
    return {"document": doc_dict(d, db),
            "segments": [{"id": s.id, "ord": s.ord, "text": s.text, "locator": s.locator} for s in segs],
            "claims": [{"id": c.id, "segment_id": c.segment_id, "topic": c.topic_key, "value_text": c.value_text,
                        "value_norm": c.value_norm, "certainty": c.certainty, "scope": c.scope,
                        "speaker": c.speaker, "quote": c.quote, "valid_until": c.valid_until,
                        "source_kind": c.source_kind} for c in claims],
            "requirements": [{"id": r.id, "external_id": r.external_id, "text": r.text, "segment_id": r.segment_id,
                              "is_template": r.is_template} for r in reqs],
            "promotable": [{"id": c.id, "topic": c.topic_key, "label": labels.get(c.topic_key, c.topic_key),
                            "value_text": c.value_text, "quote": c.quote, "certainty": c.certainty,
                            "speaker": c.speaker} for c in promotable_claims(db, d)]}


@router.get("/documents/{doc_id}/file")
def document_file(doc_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    d = db.get(Document, doc_id)
    if not d:
        raise HTTPException(404)
    if d.case_id:
        get_case_for(db, d.case_id, u)
    return FileResponse(d.storage_path, filename=Path(d.filename).name)


class TagsIn(BaseModel):
    doc_type: str
    scope: str
    scope_customer: Optional[str] = None
    as_of: Optional[str] = None
    author: Optional[str] = None
    customer_sourced: Optional[bool] = None


@router.patch("/documents/{doc_id}/tags")
def set_tags(doc_id: int, body: TagsIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    d = db.get(Document, doc_id)
    if not d:
        raise HTTPException(404)
    if d.case_id:
        get_case_for(db, d.case_id, u)
    else:
        require_admin(u)
    if body.doc_type not in DOC_TYPES or body.scope not in ("this_customer", "generic", "other_customer", "unknown"):
        raise HTTPException(400, "Invalid tags")
    before = {"doc_type": d.doc_type, "scope": d.scope}
    d.doc_type, d.scope, d.scope_customer = body.doc_type, body.scope, body.scope_customer
    if body.as_of is not None:
        d.as_of_text, d.as_of = body.as_of, parse_date(body.as_of)
    if body.author is not None:
        d.author = body.author
    d.customer_sourced = body.customer_sourced if body.customer_sourced is not None else body.doc_type == "customer_request"
    d.tags_source = "human"
    audit(db, d.case_id, u, "tags_overridden", "document", d.id, before=before,
          after={"doc_type": d.doc_type, "scope": d.scope})
    db.commit()
    rid = jobs.enqueue(d.case_id, "retag", f"Tags corrected on {Path(d.filename).name}", u.id, document_ids=[d.id])
    return {"run_id": rid}


def promotable_claims(db: Session, d: Document) -> list[Claim]:
    """The facts in a deal document that are worth sharing with every deal. Single source of truth for
    the count, the preview list and the promotion itself.
    Kept: firm statements (confirmed / intended) and blocking gaps, on company-wide (platform) topics.
    Excluded: customer-specific topics, other customers' facts, anything naming this deal's customer,
    caveats, open questions and hedged chat ("should", "probably")."""
    if d.case_id is None:
        return []
    platform = {t.key for t in db.scalars(select(Topic).where(Topic.scope_level == "platform")).all()}
    src_case = db.get(Case, d.case_id)
    names = [n for n in [src_case.customer_name, *(src_case.aliases or [])] if n] if src_case else []
    name_rx = re.compile("|".join(rf"\b{re.escape(n.split()[0])}\b" for n in names), re.I) if names else None
    out = []
    for c in db.scalars(select(Claim).where(Claim.document_id == d.id, Claim.status == "active")).all():
        if c.topic_key not in platform or c.scope == "other_customer":
            continue
        if not (c.certainty in ("confirmed", "intended") or (c.certainty == "gap" and c.gap_severity == "blocking")):
            continue
        if name_rx and (name_rx.search(c.value_text) or name_rx.search(c.quote or "")):
            continue
        out.append(c)
    return out


@router.post("/documents/{doc_id}/promote")
def promote_document(doc_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    """Copy a deal document's PLATFORM-WIDE facts into the company library so every deal can use them.
    Facts about this customer's configuration (deployment topics) are never promoted. The original stays."""
    require_admin(u)
    d = db.get(Document, doc_id)
    if not d or d.case_id is None:
        raise HTTPException(404, "Deal document not found")
    if (d.meta or {}).get("promoted_to"):
        raise HTTPException(409, "Already promoted to the company library")
    claims = db.scalars(select(Claim).where(Claim.document_id == d.id, Claim.status == "active")).all()
    keep = promotable_claims(db, d)
    if not keep:
        raise HTTPException(409, "No company-wide facts in this document: everything in it is specific to this customer.")
    lib = Document(case_id=None, filename=Path(d.filename).name, content_hash=d.content_hash, storage_path=d.storage_path,
                   mime=d.mime, size=d.size, uploaded_by=u.id, doc_type=d.doc_type, scope="generic", as_of=d.as_of,
                   as_of_text=d.as_of_text, author=d.author, tags_source="human", status="extracted",
                   rationale=f"Promoted from deal #{d.case_id} by {u.name}: platform-wide facts only.",
                   meta={"promoted_from": d.id, "promoted_from_case": d.case_id})
    db.add(lib)
    db.flush()
    seg_map = {}
    for s in db.scalars(select(Segment).where(Segment.document_id == d.id).order_by(Segment.ord)).all():
        ns = Segment(document_id=lib.id, ord=s.ord, text=s.text, locator=s.locator)
        db.add(ns)
        db.flush()
        seg_map[s.id] = ns.id
    for c in keep:
        db.add(Claim(case_id=None, document_id=lib.id, segment_id=seg_map.get(c.segment_id), topic_key=c.topic_key,
                     value_text=c.value_text, value_norm=c.value_norm, certainty=c.certainty, gap_severity=c.gap_severity,
                     valid_until=c.valid_until, speaker=c.speaker, scope="generic", quote=c.quote,
                     source_kind=c.source_kind, authority_rank=c.authority_rank, as_of=c.as_of))
    d.meta = {**(d.meta or {}), "promoted_to": lib.id}
    case = db.get(Case, d.case_id)
    audit(db, d.case_id, u, "document_promoted", "document", d.id, file=Path(d.filename).name,
          promoted=len(keep), kept_deal_specific=len(claims) - len(keep))
    db.commit()
    runs = [jobs.enqueue(c.id, "recompute", f"Company library: facts promoted from {Path(d.filename).name} "
                                            f"({case.customer_name if case else 'deal'})", u.id)
            for c in db.scalars(select(Case)).all()]
    return {"library_document_id": lib.id, "promoted": len(keep), "kept_deal_specific": len(claims) - len(keep),
            "topics": sorted({c.topic_key for c in keep}), "recompute_runs": runs}


# ------------------------------------------------------------------ runs / activity
@router.get("/cases/{case_id}/runs")
def runs(case_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    c = get_case_for(db, case_id, u)
    rs = db.scalars(select(PipelineRun).where(PipelineRun.case_id == c.id).order_by(PipelineRun.id.desc()).limit(50)).all()
    users = {x.id: x.name for x in db.scalars(select(User)).all()}
    out = []
    for r in rs:
        calls = db.execute(select(func.count(LLMCall.id), func.sum(LLMCall.tokens_in), func.sum(LLMCall.tokens_out),
                                  func.count(LLMCall.id).filter(LLMCall.cached.is_(True)),
                                  func.sum(LLMCall.cached_tokens), func.sum(LLMCall.cost_usd))
                           .where(LLMCall.run_id == r.id)).first()
        out.append({**run_dict(r), "triggered_by": users.get(r.triggered_by),
                    "diff": (r.summary or {}).get("diff"), "extraction": (r.summary or {}).get("extraction"),
                    "llm": {"calls": calls[0] or 0, "tokens_in": calls[1] or 0, "tokens_out": calls[2] or 0,
                            "cached": calls[3] or 0, "prompt_cached_tokens": calls[4] or 0,
                            "cost_usd": round(calls[5] or 0, 4)}})
    log = db.scalars(select(AuditLog).where(AuditLog.case_id == c.id).order_by(AuditLog.id.desc()).limit(100)).all()
    return {"runs": out, "audit": [{"id": a.id, "user": users.get(a.user_id), "action": a.action, "entity": a.entity,
                                    "entity_id": a.entity_id, "details": a.details, "at": a.at} for a in log]}


@router.get("/runs/{run_id}")
def get_run(run_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    r = db.get(PipelineRun, run_id)
    if not r:
        raise HTTPException(404)
    if r.case_id:
        get_case_for(db, r.case_id, u)
    return run_dict(r)


# ------------------------------------------------------------------ outbox
def outbox_dict(o: OutboxItem) -> dict:
    return {"id": o.id, "kind": o.kind, "recipient": o.recipient, "subject": o.subject, "body": o.body,
            "items": o.items, "requirement_ids": o.requirement_ids, "topic_keys": o.topic_keys, "status": o.status,
            "approved_by": o.approved_by, "approved_at": o.approved_at, "sent_at": o.sent_at,
            "expected_reply_by": o.expected_reply_by, "answered_at": o.answered_at, "created_at": o.created_at,
            "case_id": o.case_id}


@router.get("/cases/{case_id}/outbox")
def outbox(case_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    c = get_case_for(db, case_id, u)
    items = db.scalars(select(OutboxItem).where(OutboxItem.case_id == c.id, OutboxItem.status != "superseded")
                       .order_by(OutboxItem.id.desc())).all()
    return [outbox_dict(o) for o in items]


class OutboxEdit(BaseModel):
    subject: Optional[str] = None
    body: Optional[str] = None


@router.patch("/outbox/{item_id}")
def edit_outbox(item_id: int, body: OutboxEdit, u: User = Depends(current_user), db: Session = Depends(get_db)):
    o = db.get(OutboxItem, item_id)
    if not o:
        raise HTTPException(404)
    get_case_for(db, o.case_id, u)
    if o.status != "draft":
        raise HTTPException(409, "Only drafts can be edited")
    if body.subject is not None:
        o.subject = body.subject
    if body.body is not None:
        o.body = body.body
    db.commit()
    return outbox_dict(o)


@router.post("/outbox/{item_id}/approve")
def approve_outbox(item_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    o = db.get(OutboxItem, item_id)
    if not o:
        raise HTTPException(404)
    c = get_case_for(db, o.case_id, u)
    if o.status != "draft":
        raise HTTPException(409, f"Item is {o.status}")
    if o.kind == "answer_package":
        answers = _answers_by_req(db, c.id)
        unapproved = [i for i in o.requirement_ids if not answers.get(i) or answers[i].status != "approved"]
        if unapproved:
            raise HTTPException(409, f"{len(unapproved)} answer(s) in this package are not approved yet. "
                                     "Approve each answer on the Requirements page first.")
    o.status, o.approved_by, o.approved_at = "approved", u.id, datetime.now(timezone.utc)
    audit(db, c.id, u, "outbox_approved", "outbox", o.id, kind=o.kind, recipient=o.recipient,
          note="on behalf of lead" if u.id != c.lead_user_id else "")
    db.commit()
    return outbox_dict(o)


@router.post("/outbox/{item_id}/sent")
def mark_sent(item_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    o = db.get(OutboxItem, item_id)
    if not o:
        raise HTTPException(404)
    c = get_case_for(db, o.case_id, u)
    if o.status != "approved":
        raise HTTPException(409, "Approve the item before marking it sent")
    days = 2.0
    if o.recipient_user_id:
        rec = db.get(User, o.recipient_user_id)
        days = rec.response_days if rec else 1.0
    o.status, o.sent_at = "sent", datetime.now(timezone.utc)
    o.expected_reply_by = settings.today() + timedelta(days=max(1, math.ceil(days)))
    if o.kind == "answer_package":
        for a in db.scalars(select(Answer).where(Answer.requirement_id.in_(o.requirement_ids or [0]),
                                                 Answer.status == "approved")).all():
            a.status = "submitted"
    audit(db, c.id, u, "outbox_sent", "outbox", o.id, kind=o.kind, recipient=o.recipient)
    db.commit()
    return outbox_dict(o)


@router.get("/outbox/{item_id}/export")
def export_outbox(item_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    o = db.get(OutboxItem, item_id)
    if not o:
        raise HTTPException(404)
    c = get_case_for(db, o.case_id, u)
    return _export_csv(db, c, o.requirement_ids or [])


@router.get("/cases/{case_id}/export")
def export_case(case_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    c = get_case_for(db, case_id, u)
    ids = db.scalars(select(Requirement.id).where(
        Requirement.case_id == c.id, func.coalesce(func.array_length(Requirement.covered_by, 1), 0) == 0)).all()
    return _export_csv(db, c, list(ids))


def _export_csv(db, c, req_ids):
    """Customer format: answer, supporting evidence, accountable owner, unresolved assumptions."""
    run = latest_run(db, c.id)
    states = {s.requirement_id: s for s in db.scalars(select(RequirementState).where(
        RequirementState.run_id == run.id)).all()} if run else {}
    answers = _answers_by_req(db, c.id)
    users = {x.id: x.name for x in db.scalars(select(User)).all()}
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "section", "question", "answer", "answer_status", "supporting_evidence", "accountable_owner",
                "assumptions_or_exceptions", "state"])
    for r in db.scalars(select(Requirement).where(Requirement.id.in_(req_ids or [0])).order_by(Requirement.id)).all():
        s = states.get(r.id)
        a = answers.get(r.id)
        evidence = set()
        for t in ((s.detail or {}).get("topics", []) if s else []):
            for cl in t.get("used", []):
                if cl.get("document"):
                    evidence.add(Path(cl["document"]).name)
        sendable = a and a.status in ("approved", "submitted")
        w.writerow([r.external_id, r.section, r.text, a.text if sendable else "", a.status if a else "",
                    "; ".join(sorted(evidence)), users.get(s.owner_user_id) if s else "",
                    "; ".join((a.assumptions if a else []) or []), s.state if s else ""])
    buf.seek(0)
    name = f"{c.customer_name.replace(' ', '_')}_responses.csv"
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ------------------------------------------------------------------ profile + tracks
@router.get("/cases/{case_id}/profile")
def get_profile(case_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    c = get_case_for(db, case_id, u)
    fields = {p.field: p for p in db.scalars(select(ProfileField).where(ProfileField.case_id == c.id)).all()}
    run = latest_run(db, c.id)
    topics = (run.summary or {}).get("topics", {}) if run else {}
    field_topics = {}
    for t in TOPICS:
        for f in t["profile_fields"]:
            field_topics.setdefault(f, []).append(t["key"])
    out = []
    for key, label, help_ in PROFILE_FIELDS:
        p = fields.get(key)
        suggestion = None
        for tk in field_topics.get(key, []):
            tr = topics.get(tk)
            if tr and tr.get("state") in ("SUPPORTED", "SUPPORTED_UNVERIFIED") and tr.get("value_text"):
                if not p or p.status != "value" or (p.value or "").strip().lower() not in tr["value_text"].lower():
                    suggestion = {"value": tr["value_text"], "topic": tk, "state": tr["state"]}
                break
        out.append({"key": key, "label": label, "help": help_, "value": p.value if p else "",
                    "status": p.status if p else "unknown", "source": p.source if p else "form", "suggestion": suggestion})
    return out


class ProfileUpdate(BaseModel):
    fields: dict[str, ProfileIn]
    source: str = "form"


@router.put("/cases/{case_id}/profile")
def put_profile(case_id: int, body: ProfileUpdate, u: User = Depends(current_user), db: Session = Depends(get_db)):
    c = get_case_for(db, case_id, u)
    for key, val in body.fields.items():
        p = db.scalar(select(ProfileField).where(ProfileField.case_id == c.id, ProfileField.field == key))
        if not p:
            p = ProfileField(case_id=c.id, field=key)
            db.add(p)
        before = (p.value, p.status)
        p.value, p.status, p.source, p.confirmed_by = val.value, val.status, body.source, u.id
        audit(db, c.id, u, "profile_changed", "profile", None, field=key, before=list(before), after=[val.value, val.status])
    db.commit()
    rid = jobs.enqueue(c.id, "recompute", "Deal profile changed (scope change)", u.id)
    return {"run_id": rid}


class StageIn(BaseModel):
    stage: Optional[str] = None


@router.post("/cases/{case_id}/tracks/{track_id}/stage")
def set_stage(case_id: int, track_id: int, body: StageIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    c = get_case_for(db, case_id, u)
    t = db.get(Track, track_id)
    if not t or t.case_id != c.id:
        raise HTTPException(404)
    if body.stage and body.stage not in MANUAL_STAGES:
        raise HTTPException(400, "Invalid stage")
    audit(db, c.id, u, "track_stage_set", "track", t.id, track=t.track, frm=t.manual_stage, to=body.stage)
    t.manual_stage = body.stage
    t.manual_stage_at = datetime.now(timezone.utc) if body.stage else None
    t.updated_by = u.id
    db.commit()
    rid = jobs.enqueue(c.id, "recompute", f"{t.track} stage set to {body.stage or 'computed'}", u.id)
    return {"run_id": rid}


# ------------------------------------------------------------------ my queue
@router.get("/queue")
def my_queue(u: User = Depends(current_user), db: Session = Depends(get_db), all_leads: bool = False):
    q = select(Case)
    if not (is_admin(u) and all_leads):
        q = q.where(Case.lead_user_id == u.id)
    cases = {c.id: c for c in db.scalars(q).all()}
    if not cases:
        return {"answers": [], "outbox": [], "overdue": []}
    users = {x.id: x.name for x in db.scalars(select(User)).all()}
    answers = []
    for a in db.scalars(select(Answer).where(Answer.case_id.in_(cases), Answer.status.in_(["draft", "stale"]))).all():
        r = db.get(Requirement, a.requirement_id)
        latest = db.scalar(select(Answer.id).where(Answer.requirement_id == a.requirement_id).order_by(Answer.version.desc()))
        if latest != a.id:
            continue
        answers.append({"answer_id": a.id, "requirement_id": r.id, "external_id": r.external_id, "text": r.text,
                        "case_id": a.case_id, "customer": cases[a.case_id].customer_name,
                        "lead": users.get(cases[a.case_id].lead_user_id), "status": a.status,
                        "verify": a.verify})
    ob = [{**outbox_dict(o), "customer": cases[o.case_id].customer_name, "lead": users.get(cases[o.case_id].lead_user_id)}
          for o in db.scalars(select(OutboxItem).where(OutboxItem.case_id.in_(cases),
                                                       OutboxItem.status.in_(["draft", "approved"]))).all()]
    today = settings.today()
    overdue = [{**outbox_dict(o), "customer": cases[o.case_id].customer_name}
               for o in db.scalars(select(OutboxItem).where(OutboxItem.case_id.in_(cases), OutboxItem.status == "sent")).all()
               if o.expected_reply_by and o.expected_reply_by < today]
    return {"answers": answers, "outbox": ob, "overdue": overdue}


# ------------------------------------------------------------------ company library
@router.get("/library/documents")
def library_documents(u: User = Depends(current_user), db: Session = Depends(get_db)):
    docs = db.scalars(select(Document).where(Document.case_id.is_(None)).order_by(Document.id)).all()
    return {"documents": [doc_dict(d, db) for d in docs], "active_run": run_dict(active_run(db, None))}


@router.post("/library/documents")
async def library_upload(files: list[UploadFile] = File(...), u: User = Depends(current_user),
                         db: Session = Depends(get_db)):
    require_admin(u)
    return await _ingest_files(db, None, files, u, "Company library upload")


@router.get("/library/evidence")
def library_evidence(u: User = Depends(current_user), db: Session = Depends(get_db)):
    """Company-level facts (platform topics) with validity, and the deals they serve."""
    rows = db.execute(select(Claim, Document.filename).join(Document, Document.id == Claim.document_id)
                      .where(Claim.case_id.is_(None), Claim.status == "active")).all()
    topics = {t["key"]: t for t in TOPICS}
    today = settings.today()
    cases = db.scalars(select(Case)).all()
    out = []
    for c, fn in rows:
        status = "valid"
        if c.valid_until:
            if c.valid_until < today:
                status = "expired"
            elif (c.valid_until - today).days <= 45:
                status = "expiring"
        if c.certainty == "gap":
            status = "gap"
        out.append({"id": c.id, "topic": c.topic_key, "label": topics.get(c.topic_key, {}).get("label", c.topic_key),
                    "value_text": c.value_text, "certainty": c.certainty, "valid_until": c.valid_until,
                    "status": status, "document": fn, "document_id": c.document_id,
                    "used_by": [{"id": x.id, "customer_name": x.customer_name} for x in cases]})
    return out


@router.get("/library/answers")
def library_answers(u: User = Depends(current_user), db: Session = Depends(get_db)):
    return [{"id": a.id, "source": a.source_label, "industry": a.industry, "topics": a.topics,
             "requirement_text": a.requirement_text, "answer_text": a.answer_text, "config": a.config_snapshot,
             "approved_at": a.approved_at} for a in db.scalars(select(AnswerLibrary).order_by(AnswerLibrary.id.desc())).all()]


@router.get("/library/skills")
def library_skills(u: User = Depends(current_user), db: Session = Depends(get_db)):
    """Playbooks, with which deals each one currently applies to."""
    from .skills import load_skills
    used = {}
    for c in db.scalars(select(Case)).all():
        run = latest_run(db, c.id)
        for s in ((run.summary or {}).get("overview", {}).get("skills", {}).get("applied", []) if run else []):
            used.setdefault(s["name"], []).append({"id": c.id, "customer_name": c.customer_name, "why": s.get("why")})
    return [{**s.summary(), "body": s.body, "used_by": used.get(s.name, [])} for s in load_skills()]


class OwnerIn(BaseModel):
    topic_key: str
    user_id: Optional[int] = None  # None = remove the deal-specific assignment (back to directory expertise)


@router.post("/cases/{case_id}/owners")
def set_topic_owner(case_id: int, body: OwnerIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    """Lead/admin assigns who owns a topic on this deal (e.g. when nobody in the directory covers it)."""
    c = get_case_for(db, case_id, u)
    if body.topic_key not in {t["key"] for t in TOPICS}:
        raise HTTPException(400, "Unknown topic")
    if body.user_id is not None and not db.get(User, body.user_id):
        raise HTTPException(400, "Unknown user")
    cur = db.scalar(select(TopicOwner).where(TopicOwner.case_id == c.id, TopicOwner.topic_key == body.topic_key))
    before = cur.user_id if cur else None
    if body.user_id is None:
        if cur:
            db.delete(cur)
    elif cur:
        cur.user_id, cur.set_by, cur.set_at = body.user_id, u.id, datetime.now(timezone.utc)
    else:
        db.add(TopicOwner(case_id=c.id, topic_key=body.topic_key, user_id=body.user_id, set_by=u.id))
    audit(db, c.id, u, "owner_assigned", "topic", None, topic=body.topic_key, frm=before, to=body.user_id)
    db.commit()
    label = next(t["label"] for t in TOPICS if t["key"] == body.topic_key)
    return {"run_id": jobs.enqueue(c.id, "recompute", f"Owner changed for {label}", u.id)}


class UserPatch(BaseModel):
    expertise_areas: Optional[list[str]] = None
    title: Optional[str] = None
    typical_response: Optional[str] = None
    response_days: Optional[float] = None


@router.patch("/users/{user_id}")
def patch_user(user_id: int, body: UserPatch, u: User = Depends(current_user), db: Session = Depends(get_db)):
    """Admins maintain the directory. Expertise areas decide who is asked about what on every deal."""
    require_admin(u)
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(404)
    if body.expertise_areas is not None:
        bad = [a for a in body.expertise_areas if a not in AREAS]
        if bad:
            raise HTTPException(400, f"Unknown area(s): {bad}")
        audit(db, None, u, "directory_changed", "user", target.id, person=target.name,
              frm=target.expertise_areas, to=body.expertise_areas)
        target.expertise_areas = body.expertise_areas
    for f in ("title", "typical_response", "response_days"):
        v = getattr(body, f)
        if v is not None:
            setattr(target, f, v)
    db.commit()
    runs = [jobs.enqueue(c.id, "recompute", f"Directory updated ({target.name})", u.id)
            for c in db.scalars(select(Case)).all()] if body.expertise_areas is not None else []
    return {**user_dict(target), "recompute_runs": runs}


@router.get("/library/people")
def library_people(u: User = Depends(current_user), db: Session = Depends(get_db)):
    owners = {}
    for t in TOPICS:
        owners.setdefault(t["owner_area"], []).append(t["label"])
    from .pipeline.case_run import pick_area_owners
    people = db.scalars(select(User).order_by(User.name)).all()
    primary = pick_area_owners(people)
    return {
        "people": [{**user_dict(x),
                    # topics this person actually owns (areas where they are the chosen owner)
                    "topics": sum((owners.get(a, []) for a in x.expertise_areas or []
                                   if primary.get(a) and primary[a].id == x.id), []),
                    "backup_areas": [a for a in x.expertise_areas or [] if primary.get(a) and primary[a].id != x.id],
                    "leads": [c.customer_name for c in db.scalars(select(Case).where(Case.lead_user_id == x.id)).all()]}
                   for x in people],
        "areas": [{"key": k, "label": v, "topics": owners.get(k, []), "covered": k in primary,
                   "owner": primary[k].name if k in primary else None,
                   "shared_with": sorted(x.name for x in people if k in (x.expertise_areas or []) and primary.get(k) and x.id != primary[k].id)}
                  for k, v in AREAS.items()],
    }


# ------------------------------------------------------------------ agent + stats
class AskIn(BaseModel):
    question: str
    history: list[dict] = []


@router.post("/cases/{case_id}/ask")
def ask(case_id: int, body: AskIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    c = get_case_for(db, case_id, u)
    if not llm_available():
        raise HTTPException(503, "No LLM key configured")
    try:
        return agent_ask(db, c.id, body.question, body.history)
    except Exception as e:
        raise HTTPException(502, f"Agent failed: {e}")


@router.get("/cases/{case_id}/llm-stats")
def llm_stats(case_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    c = get_case_for(db, case_id, u)
    run_ids = db.scalars(select(PipelineRun.id).where(PipelineRun.case_id == c.id)).all()
    rows = db.execute(select(LLMCall.step, func.count(LLMCall.id), func.sum(LLMCall.tokens_in),
                             func.sum(LLMCall.tokens_out), func.avg(LLMCall.latency_ms))
                      .where(LLMCall.run_id.in_(run_ids or [0])).group_by(LLMCall.step)).all()
    return [{"step": s, "calls": n, "tokens_in": ti or 0, "tokens_out": to or 0, "avg_ms": int(ms or 0)}
            for s, n, ti, to, ms in rows]
