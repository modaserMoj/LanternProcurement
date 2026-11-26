"""Print a compact text report of each deal's latest analysis (for debugging and eval).

    python -m app.report
"""
from collections import Counter

from sqlalchemy import func, select

from .db import SessionLocal
from .models import Case, Document, LLMCall, PipelineRun, Requirement, RequirementState


def main():
    db = SessionLocal()
    calls = db.execute(select(LLMCall.step, LLMCall.status, func.count()).group_by(LLMCall.step, LLMCall.status)).all()
    print("LLM calls:", ", ".join(f"{s}/{st}={n}" for s, st, n in calls))
    for c in db.scalars(select(Case).order_by(Case.id)).all():
        run = db.scalar(select(PipelineRun).where(PipelineRun.case_id == c.id, PipelineRun.status == "done")
                        .order_by(PipelineRun.id.desc()))
        print(f"\n=== {c.customer_name} (run {run.id if run else '-'}) ===")
        for d in db.scalars(select(Document).where(Document.case_id == c.id).order_by(Document.id)).all():
            print(f"  doc {d.filename:70} {d.doc_type or '-':22} {d.scope or '-':15} {d.status}")
        if not run:
            continue
        states = {s.requirement_id: s for s in db.scalars(select(RequirementState).where(RequirementState.run_id == run.id))}
        cnt = Counter()
        for r in db.scalars(select(Requirement).where(Requirement.case_id == c.id).order_by(Requirement.id)).all():
            s = states.get(r.id)
            if r.covered_by:
                continue
            cnt[s.state if s else "-"] += 1
            if r.is_template:
                continue
            topics = (s.detail or {}).get("topics", []) if s else []
            why = (s.detail or {}).get("reason") if s else ""
            tv = "; ".join(f"{t['key']}={t['state'][:4]}:{(t.get('value_norm') or '')[:20]}"
                           + (f" [{(t.get('blocker') or '')[:50]}]" if t.get("blocker") else "") for t in topics)
            ext = r.external_id if not r.external_id.startswith("ASK-") else "ASK"
            print(f"  {ext:6} {s.state if s else '-':22} {r.text[:60]:60} | {tv} {why or ''}")
        print("  counts:", dict(cnt))
        ov = (run.summary or {}).get("overview", {})
        print("  blockers:", [(b["label"], b["kind"], b["impact_count"]) for b in ov.get("blocking", []) if b["kind"] != "dependency"])
        print("  critical path:", [(r["label"], r["unblocks"]) for r in ov.get("critical_path", [])])
        print("  next:", [a["label"] for a in ov.get("next", [])])
        print("  deadline:", ov.get("deadline"))
    db.close()


if __name__ == "__main__":
    main()
