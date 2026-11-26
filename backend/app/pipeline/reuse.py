"""Reuse of prior deals' approved answers with a deterministic applicability check.
See ARCHITECTURE.md §11."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import AnswerLibrary, Case, Topic


def suggestions(db: Session, case: Case, requirement_topics: list[str], current_values: dict[str, str],
                limit: int = 3) -> list[dict]:
    if not requirement_topics:
        return []
    topics = {t.key: t for t in db.scalars(select(Topic)).all()}
    rows = db.scalars(select(AnswerLibrary).where(AnswerLibrary.topics.overlap(requirement_topics))).all()
    out = []
    for a in rows:
        if a.source_case_id == case.id:
            continue
        overlap = [t for t in requirement_topics if t in a.topics]
        verdict, reasons = "as_is", []
        for t in overlap:
            meta = topics.get(t)
            if not meta or meta.scope_level == "platform":
                continue
            old, new = (a.config_snapshot or {}).get(t), current_values.get(t)
            if old and new and old != new:
                if meta.scope_defining:
                    verdict = "not_applicable"
                    reasons.append(f"{meta.label}: was '{old}', this deal is '{new}' (scope-defining)")
                else:
                    if verdict == "as_is":
                        verdict = "reword"
                    reasons.append(f"{meta.label}: was '{old}', this deal is '{new}', so reuse wording, update values")
            elif old and not new:
                if verdict == "as_is":
                    verdict = "reword"
                reasons.append(f"{meta.label}: unknown for this deal (was '{old}')")
        score = (len(overlap) * 10 + (5 if a.industry and a.industry.lower() == (case.industry or "").lower() else 0)
                 + {"as_is": 3, "reword": 1, "not_applicable": -20}[verdict])
        out.append({"id": a.id, "source": a.source_label, "industry": a.industry, "verdict": verdict,
                    "reasons": reasons or ["Same platform-level facts"], "answer_text": a.answer_text,
                    "requirement_text": a.requirement_text, "score": score})
    out.sort(key=lambda x: x["score"], reverse=True)
    return out[:limit]
