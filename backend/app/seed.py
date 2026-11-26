"""Seeding and demo reset.

    python -m app.seed --reset            # wipe DB, seed directory + topics + company library (LLM calls)
    python -m app.seed --reset --cases    # ...and create both demo deals from the case folders
"""
from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

from sqlalchemy import select

from .config import ROOT_DIR, settings
from .db import Base, SessionLocal, engine
from .domain import PROFILE_FIELD_KEYS, TOPICS
from .models import AnswerLibrary, Case, ProfileField, Topic, User

# Employee directory (company level). Mirrors the people in the case folders' ownership.csv.
USERS = [
    dict(name="Jai", email="jai@lantern.example", title="Commercial lead", role="admin", expertise_areas=["commercial"],
         knowledge="customer process / manual procurement / deal context", typical_response="fast for blockers",
         response_days=0.5),
    dict(name="Parsa", email="parsa@lantern.example", title="AI Engineering", role="member", expertise_areas=["ai_eng"],
         knowledge="AI architecture / questionnaire first pass", typical_response="active", response_days=1),
    dict(name="Anthony", email="anthony@lantern.example", title="Engineering", role="member", expertise_areas=["infra"],
         knowledge="security / infrastructure / deployment", typical_response="slow during focus hours", response_days=2),
    dict(name="Mina", email="mina@lantern.example", title="Legal", role="member", expertise_areas=["legal"],
         knowledge="DPA / subprocessors / externally safe claims", typical_response="prefers consolidated questions",
         response_days=2),
    dict(name="Sam", email="sam@lantern.example", title="Finance", role="member", expertise_areas=["finance"],
         knowledge="insurance / tax / financial docs", typical_response="same-day usually", response_days=1),
]

# Prior approved answers (demo seed, derived from the prior-customer summaries in the case folders).
PRIOR_ANSWERS = [
    dict(source_label="BluePeak Insurance (Jan 2026) · demo seed", industry="Insurance",
         topics=["retention.app_logs"], requirement_text="State retention for application logs.",
         answer_text="Application logs are retained for 30 days and then deleted automatically.",
         config_snapshot={"retention.app_logs": "30d"}),
    dict(source_label="BluePeak Insurance (Jan 2026) · demo seed", industry="Insurance",
         topics=["ai.tool_access", "ai.external_actions"], requirement_text="Can AI call tools/APIs and take external actions?",
         answer_text="The assistant uses a write-enabled CRM connector; actions execute after policy checks.",
         config_snapshot={"ai.tool_access": "read_write", "ai.external_actions": "enabled"}),
    dict(source_label="BluePeak Insurance (Jan 2026) · demo seed", industry="Insurance",
         topics=["resilience.rto_rpo"], requirement_text="State approved RTO/RPO.",
         answer_text="Contractual RTO 24h / RPO 24h as agreed in the BluePeak services agreement.",
         config_snapshot={"resilience.rto_rpo": "rto:24h,rpo:24h"}),
    dict(source_label="Meridian Retail (Dec 2025) · demo seed", industry="Retail",
         topics=["privacy.storage_region", "privacy.inference_region"],
         requirement_text="Describe storage and processing locations.",
         answer_text="Data is hosted in Canada.",
         config_snapshot={"privacy.storage_region": "canada"}),
]


def seed_reference_data():
    """Idempotent: directory + topics (no LLM)."""
    db = SessionLocal()
    try:
        if not db.scalar(select(User.id).limit(1)):
            for u in USERS:
                db.add(User(**u))
        existing = {t.key for t in db.scalars(select(Topic)).all()}
        for t in TOPICS:
            if t["key"] not in existing:
                db.add(Topic(**t))
            else:
                row = db.get(Topic, t["key"])
                for k, v in t.items():
                    setattr(row, k, v)
        if not db.scalar(select(AnswerLibrary.id).limit(1)):
            for a in PRIOR_ANSWERS:
                db.add(AnswerLibrary(**a))
        db.commit()
    finally:
        db.close()


def reset():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    for f in settings.cache_dir.glob("*.json"):
        pass  # keep the LLM cache: reruns stay free and identical
    seed_reference_data()


def ingest_folder(case_id, folder: Path, user_id: int):
    from . import jobs
    from .pipeline.ingest import store_document
    db = SessionLocal()
    created = []
    for p in sorted(folder.rglob("*")):
        if p.is_file():
            doc, outcome = store_document(db, case_id, str(p.relative_to(folder)).replace("\\", "/"), p.read_bytes(), user_id)
            if outcome in ("new", "new_version"):
                created.append(doc.id)
            print(f"  {outcome:18} {p.relative_to(folder)}")
    db.commit()
    db.close()
    if created:
        rid = jobs.run_sync(case_id, "ingest", f"Folder import: {folder.name}", user_id, document_ids=created)
        print(f"  run {rid} finished")


DEMO_CASES = [
    dict(folder="CASE_2_Northstar_Telecom", lead="Jai",
         case=dict(customer_name="Northstar Telecom", aliases=["Northstar"], industry="Telecommunications",
                   jurisdiction="Canada", service="AI operations assistant for internal network-support teams",
                   engagement_type="pilot", target_date=date(2026, 11, 16),
                   customer_contacts=[{"name": "Priya", "role": "Strategic Sourcing"}]),
         profile={"data_in_scope": ("Internal network-support documents; employee data scope to be clarified", "unknown")}),
    dict(folder="CASE_1_Acme_Bank", lead="Parsa",
         case=dict(customer_name="Acme National Bank", aliases=["Acme"], industry="Banking", jurisdiction="Canada",
                   service="AI operations assistant for customer-service workflows", engagement_type="pilot",
                   target_date=date(2026, 10, 15),
                   customer_contacts=[{"name": "Marcus", "role": "Procurement"}]),
         profile={"data_in_scope": ("Synthetic-only vs real customer-support transcripts: customer deciding", "pending_customer")}),
]


def create_demo_cases():
    db = SessionLocal()
    admin = db.scalar(select(User).where(User.role == "admin"))
    made = []
    for spec in DEMO_CASES:
        lead = db.scalar(select(User).where(User.name == spec["lead"]))
        c = Case(**spec["case"], lead_user_id=lead.id, created_by=admin.id)
        db.add(c)
        db.flush()
        for key in PROFILE_FIELD_KEYS:
            val, status = spec["profile"].get(key, ("", "unknown"))
            db.add(ProfileField(case_id=c.id, field=key, value=val, status=status, source="form"))
        made.append((c.id, spec["folder"], admin.id))
    db.commit()
    db.close()
    for cid, folder, uid in made:
        print(f"Case {cid}: importing {folder}")
        ingest_folder(cid, ROOT_DIR / folder, uid)


def seed_company_library():
    from . import jobs
    from .pipeline.ingest import store_document
    db = SessionLocal()
    admin = db.scalar(select(User).where(User.role == "admin"))
    created = []
    for p in sorted((settings.seed_dir / "company_library").glob("*")):
        doc, outcome = store_document(db, None, p.name, p.read_bytes(), admin.id)
        if outcome in ("new", "new_version"):
            created.append(doc.id)
        print(f"  library {outcome:10} {p.name}")
    db.commit()
    db.close()
    if created:
        jobs.run_sync(None, "ingest", "Company library seed", admin.id, document_ids=created)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--cases", action="store_true")
    a = ap.parse_args()
    if a.reset:
        print("Resetting database…")
        reset()
    else:
        from .main import migrate
        migrate()
        seed_reference_data()
    print("Seeding company library…")
    seed_company_library()
    if a.cases:
        create_demo_cases()
    print("Done.")
