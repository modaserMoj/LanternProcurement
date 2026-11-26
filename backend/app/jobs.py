"""Tiny in-process job runner backed by the pipeline_runs table. One worker thread → runs
are serialized, so two uploads never race on the same case. (Production: a real queue.)"""
from __future__ import annotations

import queue
import threading
import traceback
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select

from .db import SessionLocal
from .models import Case, Document, PipelineRun
from .pipeline import case_run, ingest

_q: "queue.Queue[tuple[int, str, dict]]" = queue.Queue()
_started = False
_lock = threading.Lock()


def start_worker():
    global _started
    with _lock:
        if _started:
            return
        _started = True
        threading.Thread(target=_loop, daemon=True, name="pipeline-worker").start()
        # recover runs interrupted by a restart
        db = SessionLocal()
        for r in db.scalars(select(PipelineRun).where(PipelineRun.status.in_(["queued", "running"]))).all():
            r.status, r.error = "failed", "Interrupted by server restart"
        db.commit()
        db.close()


def enqueue(case_id: Optional[int], kind: str, trigger: str, user_id: Optional[int] = None, **payload) -> int:
    db = SessionLocal()
    run = PipelineRun(case_id=case_id, trigger=trigger, status="queued", triggered_by=user_id,
                      summary={"kind": kind})
    db.add(run)
    db.commit()
    rid = run.id
    db.close()
    _q.put((rid, kind, payload))
    return rid


def run_sync(case_id: Optional[int], kind: str, trigger: str, user_id: Optional[int] = None, **payload) -> int:
    """For scripts (seed/eval): run immediately in this thread."""
    db = SessionLocal()
    run = PipelineRun(case_id=case_id, trigger=trigger, status="queued", triggered_by=user_id, summary={"kind": kind})
    db.add(run)
    db.commit()
    rid = run.id
    db.close()
    _execute(rid, kind, payload)
    return rid


def _loop():
    while True:
        rid, kind, payload = _q.get()
        try:
            _execute(rid, kind, payload)
        finally:
            _q.task_done()


def _execute(rid: int, kind: str, payload: dict):
    db = SessionLocal()
    run = db.get(PipelineRun, rid)
    run.status = "running"
    db.commit()
    log: list[str] = []

    def progress(msg: str):
        log.append(msg)
        run.progress = "\n".join(log)
        db.commit()

    try:
        summary = {"kind": kind}
        if kind in ("ingest", "retag"):
            case = db.get(Case, run.case_id) if run.case_id else None
            docs = db.scalars(select(Document).where(Document.id.in_(payload["document_ids"]))).all()
            if kind == "retag":
                for d in docs:
                    d.status = "classified"
            else:
                progress(f"Classifying {len(docs)} document(s)")
                ingest.classify_documents(db, docs, case, rid, progress)
            db.flush()
            summary["extraction"] = ingest.extract_documents(db, docs, case, rid, progress)
            db.commit()
        if run.case_id:
            summary.update(case_run.run_case(db, run.case_id, rid, progress))
        else:
            # company library changed → recompute every deal
            db.commit()
            cases = db.scalars(select(Case.id)).all()
            summary["recomputed_cases"] = cases
            for cid in cases:
                (enqueue if _started else run_sync)(cid, "recompute", f"Company library updated ({run.trigger})",
                                                    run.triggered_by)
        run.summary = summary
        run.status = "done"
        run.finished_at = datetime.now(timezone.utc)
        progress("Done")
        db.commit()
    except Exception as e:
        db.rollback()
        run = db.get(PipelineRun, rid)
        run.status, run.error = "failed", f"{e}\n{traceback.format_exc()[-3000:]}"
        run.finished_at = datetime.now(timezone.utc)
        db.commit()
    finally:
        db.close()
