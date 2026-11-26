"""A1 — "Ask the case": the one real agent. Tool-calling loop over resolved, validated data.
All tools are read-only. See ARCHITECTURE.md §9."""
from __future__ import annotations

import json

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from .llm import chat_with_tools, load_prompt
from .skills import get_skill, load_skills
from .models import Claim, Document, PipelineRun, Requirement, RequirementState, Segment

TOOLS = [
    {"type": "function", "function": {
        "name": "list_requirements", "description": "List requirements with their computed state. Optional filters.",
        "parameters": {"type": "object", "properties": {
            "state": {"type": "string", "description": "e.g. BLOCKED, CONFLICTING, UNKNOWN, SUPPORTED"},
            "track": {"type": "string"}}}}},
    {"type": "function", "function": {
        "name": "get_requirement", "description": "Full detail of one requirement by external id (e.g. Q-012): state, topics, used and rejected claims with reasons.",
        "parameters": {"type": "object", "properties": {"external_id": {"type": "string"}}, "required": ["external_id"]}}},
    {"type": "function", "function": {
        "name": "claims_for_topic", "description": "All claims for a topic key (e.g. retention.app_logs) with source and certainty.",
        "parameters": {"type": "object", "properties": {"topic": {"type": "string"}}, "required": ["topic"]}}},
    {"type": "function", "function": {
        "name": "list_blockers", "description": "Current blockers, conflicts and the critical path.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "search_sources", "description": "Full-text search over all source document segments of this case.",
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "load_skill",
        "description": "Load the full text of a procurement playbook (skill) by name — what reviewers look for, "
                       "drafting guidance and common follow-ups. Use it for questions about how a review type works "
                       "or what a customer will likely ask next.",
        "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}}},
]


def _latest_run(db: Session, case_id: int):
    return db.scalar(select(PipelineRun).where(PipelineRun.case_id == case_id, PipelineRun.status == "done")
                     .order_by(PipelineRun.id.desc()))


def _tool(db: Session, case_id: int, name: str, args: dict):
    if name == "load_skill":
        s = get_skill(args.get("name", ""))
        return {"name": s.name, "content": s.body} if s else {"error": "unknown skill",
                                                              "available": [x.name for x in load_skills()]}
    run = _latest_run(db, case_id)
    if not run:
        return {"error": "No completed analysis yet"}
    if name == "list_requirements":
        q = (select(Requirement, RequirementState).join(RequirementState, RequirementState.requirement_id == Requirement.id)
             .where(RequirementState.run_id == run.id))
        rows = db.execute(q).all()
        out = []
        for r, s in rows:
            if args.get("state") and s.state != args["state"].upper():
                continue
            if args.get("track") and args["track"].lower() not in (r.track or "").lower():
                continue
            out.append({"id": r.external_id, "text": r.text[:160], "state": s.state, "track": r.track})
        return out[:80]
    if name == "get_requirement":
        r = db.scalar(select(Requirement).where(Requirement.case_id == case_id,
                                                Requirement.external_id == args.get("external_id")))
        if not r:
            return {"error": "not found"}
        s = db.scalar(select(RequirementState).where(RequirementState.run_id == run.id,
                                                     RequirementState.requirement_id == r.id))
        return {"id": r.external_id, "text": r.text, "draft_answer_in_questionnaire": r.draft_answer,
                "state": s.state if s else None, "detail": s.detail if s else None}
    if name == "claims_for_topic":
        rows = db.execute(select(Claim, Document.filename).join(Document, Document.id == Claim.document_id).where(
            Claim.topic_key == args.get("topic"), (Claim.case_id == case_id) | (Claim.case_id.is_(None)))).all()
        return [{"claim": f"c{c.id}", "value": c.value_text, "certainty": c.certainty, "scope": c.scope,
                 "source": fn, "speaker": c.speaker, "quote": c.quote} for c, fn in rows]
    if name == "list_blockers":
        ov = (run.summary or {}).get("overview", {})
        return {"blocking": ov.get("blocking", []), "critical_path": ov.get("critical_path", []),
                "deadline": ov.get("deadline")}
    if name == "search_sources":
        q = args.get("query", "")
        rows = db.execute(
            select(Segment, Document.filename).join(Document, Document.id == Segment.document_id)
            .where(Document.case_id == case_id,
                   func.to_tsvector("english", Segment.text).op("@@")(func.plainto_tsquery("english", q)))
            .limit(15)).all()
        if not rows:
            rows = db.execute(select(Segment, Document.filename).join(Document, Document.id == Segment.document_id)
                              .where(Document.case_id == case_id, Segment.text.ilike(f"%{q}%")).limit(15)).all()
        return [{"segment": f"s{s.id}", "document": fn, "text": s.text[:400]} for s, fn in rows]
    return {"error": f"unknown tool {name}"}


def _skills_index(db: Session, case_id: int) -> str:
    """Progressive disclosure: names + descriptions only; the agent loads full text with load_skill."""
    run = _latest_run(db, case_id)
    applied = {s["name"] for s in ((run.summary or {}).get("overview", {}).get("skills", {}).get("applied", []))} if run else set()
    lines = [f"- {s.name}{' (applies to this deal)' if s.name in applied else ''}: {s.description}" for s in load_skills()]
    return "AVAILABLE PLAYBOOKS (load with load_skill):\n" + "\n".join(lines) if lines else ""


def ask(db: Session, case_id: int, question: str, history: list[dict] | None = None) -> dict:
    _, system = load_prompt("a1_agent")
    system = system + "\n\n" + _skills_index(db, case_id)
    messages = (history or [])[-6:] + [{"role": "user", "content": question}]
    trace = []
    for _ in range(6):
        resp = chat_with_tools(system, messages, TOOLS)
        msg = resp.choices[0].message
        if not msg.tool_calls:
            return {"answer": msg.content or "", "trace": trace}
        messages.append({"role": "assistant", "content": msg.content or "",
                         "tool_calls": [tc.model_dump() for tc in msg.tool_calls]})
        for tc in msg.tool_calls:
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}
            result = _tool(db, case_id, tc.function.name, args)
            trace.append({"tool": tc.function.name, "args": args})
            messages.append({"role": "tool", "tool_call_id": tc.id,
                             "content": json.dumps(result, default=str)[:12000]})
    return {"answer": "I couldn't finish within the tool-call budget. Try a narrower question.", "trace": trace}
