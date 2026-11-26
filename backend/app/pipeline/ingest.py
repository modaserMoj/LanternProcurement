"""Phase 1 — per document: store → parse → classify (L1) → route → extract (L2/L3/L4).
See ARCHITECTURE.md §5."""
from __future__ import annotations

import hashlib
import mimetypes
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import Optional

from dateutil import parser as dateparser
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..config import settings
from ..domain import SOURCE_RANK, track_for_section
from ..llm import LLMFailed
from ..models import CaseEvent, Claim, Document, Requirement, ReviewDecision, Segment, Track
from . import steps
from .parsers import parse

NO_EXTRACTION_TYPES = {"people_directory", "reference_guidance"}
SOURCE_KIND = {
    "evidence": "evidence",
    "internal_message": "internal_message",
    "customer_config_draft": "customer_config_draft",
    "generic_product_doc": "generic_product_doc",
    "prior_customer_answer": "prior_customer_answer",
    "customer_request": "customer_statement",
}


def parse_date(s: Optional[str]) -> Optional[date]:
    if not s:
        return None
    s = s.strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}", s):
            return date.fromisoformat(s + "-01")
        return date.fromisoformat(s[:10])
    except ValueError:
        try:
            return dateparser.parse(s, default=dateparser.parse("2026-01-01")).date()
        except Exception:
            return None


# ------------------------------------------------------------------ store + parse
def store_document(db: Session, case_id: Optional[int], filename: str, data: bytes, user_id: Optional[int],
                   is_paste: bool = False, author: str = "", as_of_text: str = "") -> tuple[Document, str]:
    """Returns (document, outcome) where outcome is new | duplicate | library_duplicate | new_version | error."""
    h = hashlib.sha256(data).hexdigest()
    existing = db.scalar(select(Document).where(Document.content_hash == h, Document.case_id == case_id))
    if existing:
        return existing, "duplicate"

    ext = Path(filename).suffix.lower()
    path = settings.storage_dir / h[:2] / f"{h}{ext}"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_bytes(data)

    doc = Document(case_id=case_id, filename=filename, content_hash=h, storage_path=str(path),
                   mime=mimetypes.guess_type(filename)[0] or "", size=len(data), is_paste=is_paste,
                   uploaded_by=user_id, author=author, as_of_text=as_of_text, as_of=parse_date(as_of_text) if as_of_text else None,
                   meta={})
    outcome = "new"

    if case_id is not None:
        lib = db.scalar(select(Document).where(Document.content_hash == h, Document.case_id.is_(None)))
        if lib:
            doc.status = "duplicate"
            doc.meta = {"duplicate_of": lib.id, "note": "Identical file already in the company library; its facts apply to all deals."}
            doc.doc_type, doc.scope = lib.doc_type, lib.scope
            db.add(doc)
            db.flush()
            return doc, "library_duplicate"
    else:
        # The other direction: a file added to the library that deals already have. Link those deal copies
        # to the library version so the same file isn't analysed (and counted) twice.
        for dup in db.scalars(select(Document).where(Document.content_hash == h, Document.case_id.is_not(None),
                                                     Document.status != "duplicate")).all():
            db.execute(delete(Claim).where(Claim.document_id == dup.id))
            dup.status = "duplicate"
            dup.meta = {**(dup.meta or {}), "duplicate_of": "library",
                        "note": "Identical file added to the company library; its facts now apply to all deals."}

    # New version of a file with the same name in the same place → old derived data is replaced.
    base = Path(filename).name
    prev = db.scalars(select(Document).where(Document.case_id == case_id, Document.status != "superseded")).all()
    prev = [p for p in prev if Path(p.filename).name == base and not p.is_paste]
    if prev:
        old = prev[-1]
        doc.version_of = old.id
        old.status = "superseded"
        # Claims/events from the old version are replaced. Requirements are kept for now and
        # reconciled by id when the new version is extracted, so their history survives.
        db.execute(delete(Claim).where(Claim.document_id == old.id))
        db.execute(delete(CaseEvent).where(CaseEvent.document_id == old.id))
        outcome = "new_version"

    try:
        parsed = parse(data, filename)
        meta = {k: v for k, v in parsed.meta.items() if k != "rows"}
        if parsed.meta.get("rows") is not None:
            meta["rows"] = parsed.meta["rows"]
        doc.meta = meta
        db.add(doc)
        db.flush()
        for i, s in enumerate(parsed.segments, start=1):
            db.add(Segment(document_id=doc.id, ord=i, text=s.text, locator=s.locator))
    except Exception as e:
        doc.status, doc.error = "error", str(e)
        db.add(doc)
        db.flush()
        outcome = "error"
    return doc, outcome


def _segments(db: Session, doc_id: int) -> list[Segment]:
    return db.scalars(select(Segment).where(Segment.document_id == doc_id).order_by(Segment.ord)).all()


def doc_text(db: Session, doc: Document) -> str:
    return "\n".join(s.text for s in _segments(db, doc.id))


# ------------------------------------------------------------------ classify
def classify_documents(db: Session, docs: list[Document], case, run_id=None, progress=None) -> None:
    todo = [d for d in docs if d.status not in ("error", "duplicate", "superseded") and d.tags_source != "human"]
    texts = {d.id: doc_text(db, d) for d in todo}

    def work(d: Document):
        return d.id, steps.l1_classify(case, d.filename, texts[d.id], run_id=run_id)

    with ThreadPoolExecutor(settings.llm_parallelism) as ex:
        futures = [ex.submit(work, d) for d in todo]
        results = {}
        for f in futures:
            try:
                i, out = f.result()
                results[i] = out
            except Exception as e:  # LLM failure → needs human review, never a guess
                pass
    for d in todo:
        out = results.get(d.id)
        if not out:
            d.status, d.error = "needs_review", "Classification failed; set the tags manually."
            continue
        d.doc_type = out.doc_type
        d.scope = "generic" if (case is None and out.scope == "this_customer") else out.scope
        d.scope_customer = out.scope_customer
        if not d.as_of:
            d.as_of = parse_date(out.as_of)
            d.as_of_text = out.as_of or d.as_of_text
        d.author = d.author or (out.author or "")
        d.customer_sourced = out.customer_sourced or out.doc_type == "customer_request"
        d.rationale = out.rationale
        _apply_author_rule(db, d, case)
        d.status = "classified"
    if progress:
        progress(f"Classified {len(todo)} document(s)")


def _first_name(s: str) -> str:
    return re.split(r"[\s,(]", (s or "").strip())[0].lower()


def _apply_author_rule(db: Session, d: Document, case) -> None:
    """Deterministic override for who wrote it. Short pastes ("Approved") give the classifier nothing to
    go on, but the stated author is reliable: a customer contact → customer message; someone in our
    employee directory → internal message."""
    if case is None or not d.author:
        return
    who = _first_name(d.author)
    contacts = {_first_name(c.get("name", "")) for c in (case.customer_contacts or []) if c.get("name")}
    contacts |= {_first_name(r) for r in db.scalars(select(Requirement.requester).where(
        Requirement.case_id == case.id, Requirement.requester != "")).all()}
    from ..models import User
    staff = {_first_name(n) for n in db.scalars(select(User.name)).all()}
    if who in contacts and who not in staff:
        d.doc_type, d.customer_sourced, d.scope = "customer_request", True, "this_customer"
        d.rationale = (d.rationale + " " if d.rationale else "") + f"Author '{d.author}' is a customer contact."
    elif who in staff and d.doc_type in ("customer_request", "other"):
        d.doc_type, d.customer_sourced = "internal_message", False
        d.rationale = (d.rationale + " " if d.rationale else "") + f"Author '{d.author}' is in the employee directory."


# ------------------------------------------------------------------ extract
def clear_derived(db: Session, doc: Document) -> None:
    db.execute(delete(Claim).where(Claim.document_id == doc.id))
    db.execute(delete(Requirement).where(Requirement.document_id == doc.id))
    db.execute(delete(CaseEvent).where(CaseEvent.document_id == doc.id))
    db.execute(delete(ReviewDecision).where(ReviewDecision.document_id == doc.id))


def _template_rows(questions: list[str]) -> set[int]:
    """Deterministic: rows whose text is identical once numbers are removed, repeated ≥3 times, are placeholders."""
    normed = [re.sub(r"\d+", "#", q.strip().lower()) for q in questions]
    counts = Counter(normed)
    return {i for i, n in enumerate(normed) if counts[n] >= 3}


def _llm_extract(case, doc: Document, segs: list[Segment], run_id):
    """Pure LLM work for one document (runs in a thread). Returns a tagged tuple."""
    if doc.doc_type == "questionnaire" and doc.meta.get("tabular"):
        cols = steps.l2_columns(doc.meta.get("headers", []), doc.meta.get("rows", []), run_id=run_id)
        return ("questionnaire", cols)
    meta = (f"type={doc.doc_type}; scope={doc.scope}"
            + (f" ({doc.scope_customer})" if doc.scope_customer else "")
            + f"; as_of={doc.as_of_text or 'unknown'}; author={doc.author or 'unknown'}; filename={doc.filename}")
    if doc.customer_sourced or doc.doc_type in ("customer_request", "questionnaire"):
        # Customer documents create requirements (L3) AND carry customer statements (L4),
        # e.g. "the pilot will include real transcripts" settles a pending customer decision.
        pairs = [(s.ord, s.text) for s in segs]
        asks = steps.l3_customer_asks(case, pairs, run_id=run_id)
        claims, rejected = steps.l4_claims(case, meta + "; written BY THE CUSTOMER", pairs, run_id=run_id)
        return ("customer", (asks, claims, rejected))
    claims, rejected = [], 0
    batch, size = [], 0
    for s in segs:
        batch.append((s.ord, s.text))
        size += len(s.text)
        if size > 7000 or len(batch) >= 60:
            c, r = steps.l4_claims(case, meta, batch, run_id=run_id)
            claims += c
            rejected += r
            batch, size = [], 0
    if batch:
        c, r = steps.l4_claims(case, meta, batch, run_id=run_id)
        claims += c
        rejected += r
    return ("claims", (claims, rejected))


def extract_documents(db: Session, docs: list[Document], case, run_id=None, progress=None) -> dict:
    stats = Counter()
    todo = [d for d in docs if d.status == "classified"]
    seg_cache = {d.id: _segments(db, d.id) for d in todo}
    skip = [d for d in todo if d.doc_type in NO_EXTRACTION_TYPES]
    for d in skip:
        clear_derived(db, d)
        d.status = "extracted"
        d.meta = {**(d.meta or {}), "extraction": "skipped: no facts to extract for this document type"}
    work = [d for d in todo if d.doc_type not in NO_EXTRACTION_TYPES]

    results = {}
    with ThreadPoolExecutor(settings.llm_parallelism) as ex:
        fut = {ex.submit(_llm_extract, case, d, seg_cache[d.id], run_id): d for d in work}
        for f, d in fut.items():
            try:
                results[d.id] = f.result()
            except (LLMFailed, Exception) as e:
                results[d.id] = ("error", str(e))

    for d in work:
        clear_derived(db, d)
        kind, payload = results[d.id]
        segs = {s.ord: s for s in seg_cache[d.id]}
        if kind == "error":
            d.status, d.error = "needs_review", f"Extraction failed: {payload[:500]}"
            stats["errors"] += 1
            continue
        if kind == "questionnaire":
            stats["requirements"] += _write_questionnaire(db, d, payload, list(segs.values()))
        elif kind == "customer":
            asks, claims, rejected = payload
            if d.version_of:
                db.execute(delete(Requirement).where(Requirement.document_id == d.version_of))
            stats["requirements"] += _write_customer_asks(db, d, asks, segs)
            stats["claims"] += _write_claims(db, d, claims, segs)
            stats["claims_rejected_by_guard"] += rejected
        else:
            claims, rejected = payload
            if d.version_of:
                db.execute(delete(Requirement).where(Requirement.document_id == d.version_of))
            stats["claims"] += _write_claims(db, d, claims, segs)
            stats["claims_rejected_by_guard"] += rejected
        d.status = "extracted"
        d.error = ""
    if progress:
        progress(f"Extracted {stats['claims']} claims, {stats['requirements']} requirements")
    return dict(stats)


def _write_questionnaire(db: Session, doc: Document, cols, segs: list[Segment]) -> int:
    rows = doc.meta.get("rows", [])
    questions = [(r.get(cols.question_col) or "") for r in rows]
    templates = _template_rows(questions)
    seg_by_row = {s.locator.get("row"): s for s in segs}
    # New version of a questionnaire: update rows in place by id so state history and diffs survive.
    previous = {}
    if doc.version_of:
        for old in db.scalars(select(Requirement).where(Requirement.document_id == doc.version_of)).all():
            previous[old.external_id] = old
    n = 0
    seen = set()
    for i, r in enumerate(rows):
        q = (r.get(cols.question_col) or "").strip()
        if not q:
            continue
        section = (r.get(cols.section_col) or "") if cols.section_col else ""
        seg = seg_by_row.get(i + 2)
        ext = (r.get(cols.id_col) or f"R-{i+1}") if cols.id_col else f"R-{i+1}"
        fields = dict(document_id=doc.id, segment_id=seg.id if seg else None, section=section, text=q,
                      track=track_for_section(section), kind="question", is_template=i in templates,
                      tagged=i in templates, topics=[] if i in templates else None,
                      draft_answer=(r.get(cols.answer_col) or "").strip() if cols.answer_col else "")
        old = previous.get(ext)
        if old:
            for k, v in fields.items():
                if v is not None:
                    setattr(old, k, v)
            if old.is_template:
                old.topics = []
            seen.add(ext)
        else:
            fields.pop("topics")
            db.add(Requirement(case_id=doc.case_id, external_id=ext, created_at=doc.uploaded_at, **fields))
        n += 1
    for ext, old in previous.items():
        if ext not in seen:
            db.delete(old)
    doc.meta = {**doc.meta, "columns": cols.model_dump(), "template_rows": len(templates)}
    return n


def _write_customer_asks(db: Session, doc: Document, out, segs: dict[int, Segment]) -> int:
    n = 0
    for k, a in enumerate(out.asks, start=1):
        seg = segs.get(a.segment)
        db.add(Requirement(
            case_id=doc.case_id, document_id=doc.id, segment_id=seg.id if seg else None,
            external_id=f"ASK-{doc.id}-{k}", section=a.track, text=a.text, track=a.track,
            kind=a.kind, requester=a.requester or (doc.author or ""), conditional=a.conditional,
            needs_customer_decision=a.kind == "decision",
            # When the customer asked = when their message arrived, not when we (re)read it.
            created_at=doc.uploaded_at,
        ))
        n += 1
    for rv in out.reviews_requested:
        t = db.scalar(select(Track).where(Track.case_id == doc.case_id, Track.track == rv.track))
        if not t:
            db.add(Track(case_id=doc.case_id, track=rv.track, requested=rv.status))
        elif t.requested != "requested":
            t.requested = rv.status
    for ev in out.events:
        db.add(CaseEvent(case_id=doc.case_id, document_id=doc.id, kind=ev.kind, text=ev.text, date_text=ev.date_text))
    for d in out.review_decisions:
        db.add(ReviewDecision(case_id=doc.case_id, document_id=doc.id, track=d.track, decision=d.decision,
                              condition=d.condition or "", quote=d.quote, created_at=doc.uploaded_at))
    return n


def _write_claims(db: Session, doc: Document, claims, segs: dict[int, Segment]) -> int:
    source_kind = SOURCE_KIND.get(doc.doc_type or "", "other")
    n = 0
    for c in claims:
        if source_kind == "customer_statement" and c.certainty not in ("confirmed", "intended"):
            continue  # open customer questions/pending items are requirements (L3), not facts
        scope = c.applies_to
        if doc.scope == "other_customer" or doc.doc_type == "prior_customer_answer":
            scope = "other_customer"
        elif doc.doc_type in ("generic_product_doc", "evidence") and scope == "this_customer":
            scope = "generic"
        elif doc.doc_type == "customer_config_draft" and scope == "generic":
            scope = "this_customer"
        if doc.case_id is None and scope == "this_customer":
            scope = "generic"
        seg = segs.get(c.segment)
        db.add(Claim(
            case_id=doc.case_id, document_id=doc.id, segment_id=seg.id if seg else None,
            topic_key=c.topic, value_text=c.value_text, value_norm=(c.value_norm or "").strip().lower(),
            certainty=c.certainty, gap_severity=c.gap_severity if c.certainty == "gap" else None,
            valid_until=parse_date(c.valid_until), speaker=c.speaker or (doc.author if doc.is_paste else "") or "",
            scope=scope, scope_customer=doc.scope_customer or "", quote=c.quote, source_kind=source_kind,
            authority_rank=SOURCE_RANK.get(source_kind, 2), as_of=doc.as_of,
        ))
        n += 1
    return n
