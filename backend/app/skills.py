"""Skills: packaged procurement playbooks (see backend/skills/README.md).

Progressive disclosure, like Claude Agent Skills:
- name + description are always visible (agent tool list, UI)
- the "## Drafting guidance" section is injected into L6 only for matching topics
- the full body is loaded on demand by the agent (load_skill tool)

Applicability, heads-ups and anticipated asks are evaluated by CODE — deterministic and explainable.
Adding an industry or framework = adding a folder; no code changes.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import yaml

from .config import BACKEND_DIR

SKILLS_DIR = BACKEND_DIR / "skills"
QUICK = ("SUPPORTED", "SUPPORTED_UNVERIFIED")


@dataclass
class Skill:
    name: str
    description: str
    body: str
    applies_when: dict = field(default_factory=dict)
    guidance_topics: list[str] = field(default_factory=list)
    checks: list[dict] = field(default_factory=list)
    anticipated: list[dict] = field(default_factory=list)
    path: str = ""

    def section(self, title: str) -> str:
        m = re.search(rf"^##\s+{re.escape(title)}\s*$(.*?)(?=^##\s|\Z)", self.body, re.M | re.S | re.I)
        return m.group(1).strip() if m else ""

    def summary(self) -> dict:
        return {"name": self.name, "description": self.description, "applies_when": self.applies_when,
                "guidance_topics": self.guidance_topics, "checks": len(self.checks),
                "anticipated": len(self.anticipated), "path": self.path}


_cache: dict[str, tuple[float, Skill]] = {}


def load_skills() -> list[Skill]:
    """Reads skills/<name>/SKILL.md; re-reads a file only when it changes on disk."""
    out = []
    for p in sorted(SKILLS_DIR.glob("*/SKILL.md")):
        mtime = p.stat().st_mtime
        hit = _cache.get(str(p))
        if hit and hit[0] == mtime:
            out.append(hit[1])
            continue
        text = p.read_text(encoding="utf-8")
        m = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", text, re.S)
        if not m:
            continue
        meta = yaml.safe_load(m.group(1)) or {}
        s = Skill(name=meta.get("name") or p.parent.name, description=meta.get("description", ""), body=m.group(2),
                  applies_when=meta.get("applies_when") or {}, guidance_topics=meta.get("guidance_topics") or [],
                  checks=meta.get("checks") or [], anticipated=meta.get("anticipated") or [],
                  path=str(p.relative_to(BACKEND_DIR)).replace("\\", "/"))
        _cache[str(p)] = (mtime, s)
        out.append(s)
    return out


def get_skill(name: str) -> Optional[Skill]:
    return next((s for s in load_skills() if s.name == name), None)


def _match_any(value: str, needles: list[str]) -> bool:
    v = (value or "").lower()
    return any(n.lower() in v for n in needles)


def applies(skill: Skill, case, requirement_topics: set[str]) -> tuple[bool, str]:
    """Returns (applies, reason). All declared conditions must hold."""
    w = skill.applies_when
    reasons = []
    if w.get("industry_any"):
        if not _match_any(case.industry, w["industry_any"]):
            return False, f"industry '{case.industry}' not in {w['industry_any']}"
        reasons.append(f"industry: {case.industry}")
    if w.get("jurisdiction_any"):
        if not _match_any(case.jurisdiction, w["jurisdiction_any"]):
            return False, f"jurisdiction '{case.jurisdiction}' not in {w['jurisdiction_any']}"
        reasons.append(f"jurisdiction: {case.jurisdiction}")
    if w.get("topics_any"):
        hit = [t for t in w["topics_any"] if t in requirement_topics]
        if not hit:
            return False, "no requirement on its topics"
        reasons.append("customer asks about " + ", ".join(hit))
    return True, "; ".join(reasons) or "always"


def applicable_skills(case, requirement_topics: set[str]) -> list[Skill]:
    return [s for s in load_skills() if applies(s, case, requirement_topics)[0]]


def drafting_guidance(skills: list[Skill], topics: list[str]) -> str:
    parts = []
    for s in skills:
        if set(s.guidance_topics) & set(topics):
            g = s.section("Drafting guidance")
            if g:
                parts.append(f"PLAYBOOK GUIDANCE ({s.name}):\n{g}")
    return "\n\n".join(parts)


def evaluate(case, active_reqs, results: dict, views: dict, metas: dict, owners: dict, ext: dict) -> dict:
    """Deterministic heads-ups and anticipated asks for the overview/outbox."""
    req_topics = {t for r in active_reqs for t in (r.topics or [])}
    applied, skipped, heads_up, anticipated = [], [], [], []
    for s in load_skills():
        ok, why = applies(s, case, req_topics)
        if not ok:
            skipped.append({"name": s.name, "reason": why})
            continue
        applied.append({"name": s.name, "description": s.description, "why": why})
        for c in s.checks:
            topic = c.get("topic")
            r = results.get(topic)
            fired, evidence = False, ""
            if c.get("type") == "claim_matches" and r is not None:
                rx = re.compile(c.get("pattern", "$^"), re.I)
                for v in views.values():
                    if v.topic_key == topic and v.scope != "other_customer" and (rx.search(v.value_text) or rx.search(v.quote or "")):
                        fired, evidence = True, f"\"{v.value_text}\" ({Path(v.document).name})"
                        break
            elif c.get("type") == "topic_state" and r is not None:
                topic_in_play = topic in req_topics or any(topic in (metas[t].depends_on if t in metas else []) for t in req_topics)
                fired = r.state in (c.get("states") or []) and topic_in_play
                evidence = f"{metas[topic].label if topic in metas else topic} is {r.state.lower()}"
            if fired and c.get("resolved_if"):
                # e.g. a bridge letter now exists in the sources → the heads-up has been dealt with
                rx_done = re.compile(c["resolved_if"], re.I)
                if any(v.topic_key == topic and v.scope != "other_customer" and v.certainty in ("confirmed", "intended")
                       and (rx_done.search(v.value_text) or rx_done.search(v.quote or "")) for v in views.values()):
                    fired = False
            if not fired:
                continue
            suppressed = False
            if c.get("suppress_if_asked"):
                rx = re.compile(c["suppress_if_asked"], re.I)
                suppressed = any(rx.search(q.text) for q in active_reqs)
            owner = owners.get(topic)
            heads_up.append({"skill": s.name, "title": c.get("title", ""), "message": c.get("message", "").strip(),
                             "topic": topic, "evidence": evidence, "owner": owner.name if owner else "Unassigned (lead)",
                             "owner_user_id": owner.id if owner else None,
                             "already_requested": suppressed})
        for a in s.anticipated:
            topics = a.get("topics") or []
            covering = sorted({ext[r.id] for r in active_reqs if set(topics) & set(r.topics or [])}) if topics else []
            anticipated.append({"skill": s.name, "text": a.get("text", ""), "track": a.get("track", ""),
                                "topics": topics, "partly_covered_by": covering[:6]})
    return {"applied": applied, "skipped": skipped, "heads_up": heads_up, "anticipated": anticipated}
