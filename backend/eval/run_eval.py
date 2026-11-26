"""Evaluate the pipeline against the hand-labelled answer key.

Builds both demo deals from the original case folders in a SEPARATE database (procure_eval), so your
working data is never touched, then scores every labelled question.

    cd backend
    .venv\\Scripts\\python eval\\run_eval.py            # rebuild + score
    .venv\\Scripts\\python eval\\run_eval.py --no-build # score the existing eval DB again

Writes eval/results/latest.md and latest.json.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
QUICK = {"SUPPORTED", "SUPPORTED_UNVERIFIED"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="procure_eval")
    ap.add_argument("--no-build", action="store_true")
    a = ap.parse_args()

    base = os.getenv("DATABASE_URL", "postgresql+psycopg://procure:procure@localhost:5433/procure")
    root_url = base.rsplit("/", 1)[0]
    os.environ["DATABASE_URL"] = f"{root_url}/{a.db}"
    sys.path.insert(0, str(BACKEND))

    if not a.no_build:
        import psycopg
        with psycopg.connect(base.replace("+psycopg", ""), autocommit=True) as conn:
            conn.execute(f'DROP DATABASE IF EXISTS "{a.db}"')
            conn.execute(f'CREATE DATABASE "{a.db}"')

    import yaml
    from sqlalchemy import func, select

    from app import seed
    from app.db import SessionLocal
    from app.models import Case, LLMCall, PipelineRun, Requirement, RequirementState

    if not a.no_build:
        print("Building eval deals from the original case folders…")
        seed.reset()
        seed.seed_company_library()
        seed.create_demo_cases()

    labels = yaml.safe_load((HERE / "labels.yaml").read_text(encoding="utf-8"))
    db = SessionLocal()
    report, rows_md = {}, []
    totals = {"checked": 0, "correct": 0, "dangerous": 0, "value_checks": 0, "value_ok": 0, "trap_checks": 0, "trap_ok": 0}

    for case_name, spec in labels.items():
        case = db.scalar(select(Case).where(Case.customer_name == case_name))
        run = db.scalar(select(PipelineRun).where(PipelineRun.case_id == case.id, PipelineRun.status == "done")
                        .order_by(PipelineRun.id.desc()))
        topics = (run.summary or {}).get("topics", {})
        states = {}
        for r, s in db.execute(select(Requirement, RequirementState).join(
                RequirementState, RequirementState.requirement_id == Requirement.id).where(
                RequirementState.run_id == run.id)).all():
            states[r.external_id] = s
        res = {"questions": [], "templates": None}
        rows_md.append(f"\n### {case_name}\n\n| Q | Expected | Got | | Note |\n|---|---|---|---|---|")
        for qid, q in spec["questions"].items():
            s = states.get(qid)
            got = s.state if s else "MISSING"
            ok = got in q["state"]
            dangerous = got in QUICK and not (set(q["state"]) & QUICK)
            notes = []
            for topic, expected in (q.get("values") or {}).items():
                totals["value_checks"] += 1
                actual = (topics.get(topic) or {}).get("value_norm", "")
                if actual == str(expected):
                    totals["value_ok"] += 1
                else:
                    notes.append(f"{topic}={actual or '∅'} (want {expected})")
            for topic, needle in (q.get("must_reject") or {}).items():
                totals["trap_checks"] += 1
                rejected = (topics.get(topic) or {}).get("rejected", [])
                if any(needle.lower() in (x.get("reason") or "").lower() for x in rejected):
                    totals["trap_ok"] += 1
                else:
                    notes.append(f"{topic}: no rejection matching '{needle}'")
            totals["checked"] += 1
            totals["correct"] += ok
            totals["dangerous"] += dangerous
            mark = "✅" if ok and not notes else ("⛔" if dangerous else "❌" if not ok else "⚠️")
            res["questions"].append({"id": qid, "expected": q["state"], "got": got, "ok": ok,
                                     "dangerous": dangerous, "notes": notes, "why": q.get("why")})
            rows_md.append(f"| {qid} | {' / '.join(q['state'])} | {got} | {mark} | {'; '.join(notes) or q.get('why', '')} |")
        lo, hi = spec["templates"]["range"]
        undefined = sum(1 for k, s in states.items() if k.startswith("Q-") and lo <= int(k[2:]) <= hi
                        and s.state == "REQUIREMENT_UNDEFINED")
        res["templates"] = {"expected": spec["templates"]["expected"], "got": undefined}
        rows_md.append(f"\nPlaceholder controls detected: **{undefined}/{spec['templates']['expected']}**")
        if spec.get("skills"):
            sk = (run.summary or {}).get("overview", {}).get("skills", {})
            applied = {s["name"] for s in sk.get("applied", [])}
            heads_from = {h["skill"] for h in sk.get("heads_up", [])}
            want = spec["skills"]
            checks = ([(f"applies: {n}", n in applied) for n in want.get("applied", [])]
                      + [(f"does not apply: {n}", n not in applied) for n in want.get("not_applied", [])]
                      + [(f"heads-up from: {n}", n in heads_from) for n in want.get("heads_up_from", [])])
            totals["skill_checks"] = totals.get("skill_checks", 0) + len(checks)
            totals["skill_ok"] = totals.get("skill_ok", 0) + sum(ok for _, ok in checks)
            res["skills"] = [{"check": c, "ok": ok} for c, ok in checks]
            rows_md.append("\nPlaybooks: " + " · ".join(f"{'✅' if ok else '❌'} {c}" for c, ok in checks))
        report[case_name] = res

    run_ids = db.scalars(select(PipelineRun.id)).all()
    calls = db.execute(select(func.count(LLMCall.id), func.count(LLMCall.id).filter(LLMCall.cached.is_(True)),
                              func.coalesce(func.sum(LLMCall.tokens_in), 0), func.coalesce(func.sum(LLMCall.tokens_out), 0),
                              func.coalesce(func.sum(LLMCall.cached_tokens), 0), func.coalesce(func.sum(LLMCall.cost_usd), 0.0),
                              func.count(LLMCall.id).filter(LLMCall.status != "ok"))
                       .where(LLMCall.run_id.in_(run_ids))).first()
    by_step = db.execute(select(LLMCall.step, func.count(LLMCall.id)).where(
        LLMCall.run_id.in_(run_ids), LLMCall.cached.is_(False), LLMCall.status == "ok").group_by(LLMCall.step)).all()
    llm = {"calls": calls[0], "cache_hits": calls[1], "tokens_in": calls[2], "tokens_out": calls[3],
           "prompt_cached_tokens": calls[4], "cost_usd": round(calls[5], 4), "non_ok_attempts": calls[6],
           "live_calls_by_step": dict(by_step)}

    acc = totals["correct"] / max(1, totals["checked"])
    summary = (f"**State accuracy: {totals['correct']}/{totals['checked']} ({acc:.0%})** · "
               f"**Dangerous false-supported: {totals['dangerous']}** · "
               f"Trap values: {totals['value_ok']}/{totals['value_checks']} · "
               f"Trap rejections: {totals['trap_ok']}/{totals['trap_checks']} · "
               f"Playbook checks: {totals.get('skill_ok', 0)}/{totals.get('skill_checks', 0)}")
    llm_line = (f"LLM: {llm['calls']} calls ({llm['cache_hits']} disk-cache hits), {llm['tokens_in']:,} in / "
                f"{llm['tokens_out']:,} out tokens, {llm['prompt_cached_tokens']:,} prompt-cached tokens, "
                f"${llm['cost_usd']:.4f}, {llm['non_ok_attempts']} retried/failed attempts. "
                f"Live calls by step: {llm['live_calls_by_step']}")

    out_dir = HERE / "results"
    out_dir.mkdir(exist_ok=True)
    md = (f"# Evaluation — {datetime.now():%Y-%m-%d %H:%M}\n\n{summary}\n\n{llm_line}\n\n"
          "Legend: ✅ correct · ❌ wrong but safe (too cautious) · ⛔ dangerous (answerable claimed when it isn't) · "
          "⚠️ state right, value/trap check failed\n" + "\n".join(rows_md) + "\n")
    (out_dir / "latest.md").write_text(md, encoding="utf-8")
    (out_dir / "latest.json").write_text(json.dumps({"totals": totals, "llm": llm, "cases": report}, indent=2),
                                         encoding="utf-8")
    print("\n" + summary + "\n" + llm_line)
    for case_name, res in report.items():
        misses = [q for q in res["questions"] if not q["ok"] or q["notes"]]
        print(f"\n{case_name}: {sum(q['ok'] for q in res['questions'])}/{len(res['questions'])} · placeholders "
              f"{res['templates']['got']}/{res['templates']['expected']}")
        for q in misses:
            tag = "DANGEROUS" if q["dangerous"] else "miss"
            print(f"  {tag:9} {q['id']}: expected {q['expected']}, got {q['got']} {'; '.join(q['notes'])}")
        for s in res.get("skills", []):
            if not s["ok"]:
                print(f"  playbook  FAILED {s['check']}")
    print(f"\nFull report: {out_dir / 'latest.md'}")


if __name__ == "__main__":
    main()
