"""Database tables. See ARCHITECTURE.md §4."""
from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    Boolean, Date, DateTime, ForeignKey, Integer, String, Text, func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


def _now():
    return mapped_column(DateTime(timezone=True), server_default=func.now())


# ---------------------------------------------------------------- company level
class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    email: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(String(120), default="")
    role: Mapped[str] = mapped_column(String(20), default="member")  # admin | member
    expertise_areas: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    knowledge: Mapped[str] = mapped_column(Text, default="")
    typical_response: Mapped[str] = mapped_column(String(200), default="")
    response_days: Mapped[float] = mapped_column(default=1.0)


class Topic(Base):
    __tablename__ = "topics"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    track: Mapped[str] = mapped_column(String(40))
    label: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text, default="")
    scope_level: Mapped[str] = mapped_column(String(20))  # platform | deployment
    comparable: Mapped[bool] = mapped_column(Boolean, default=False)
    depends_on: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    profile_fields: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    scope_defining: Mapped[bool] = mapped_column(Boolean, default=False)
    owner_area: Mapped[str] = mapped_column(String(40))
    is_meta: Mapped[bool] = mapped_column(Boolean, default=False)
    approved: Mapped[bool] = mapped_column(Boolean, default=True)


class AnswerLibrary(Base):
    __tablename__ = "answer_library"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_case_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cases.id", ondelete="SET NULL"))
    source_label: Mapped[str] = mapped_column(String(200))
    industry: Mapped[str] = mapped_column(String(80), default="")
    topics: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    requirement_text: Mapped[str] = mapped_column(Text)
    answer_text: Mapped[str] = mapped_column(Text)
    config_snapshot: Mapped[dict] = mapped_column(JSONB, default=dict)
    approved_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime] = _now()


# ---------------------------------------------------------------- deal level
class Case(Base):
    __tablename__ = "cases"
    id: Mapped[int] = mapped_column(primary_key=True)
    customer_name: Mapped[str] = mapped_column(String(200))
    aliases: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    industry: Mapped[str] = mapped_column(String(80))
    jurisdiction: Mapped[str] = mapped_column(String(80))
    service: Mapped[str] = mapped_column(Text)
    engagement_type: Mapped[str] = mapped_column(String(40))  # pilot | production | renewal
    target_date: Mapped[Optional[date]] = mapped_column(Date)
    lead_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    deal_status: Mapped[str] = mapped_column(String(20), default="active")
    lifecycle: Mapped[str] = mapped_column(String(20), default="in_progress")
    lifecycle_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    customer_contacts: Mapped[list[dict]] = mapped_column(JSONB, default=list)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = _now()


class ProfileField(Base):
    __tablename__ = "case_profile_fields"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    field: Mapped[str] = mapped_column(String(60))
    value: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="unknown")  # value | unknown | pending_customer
    source: Mapped[str] = mapped_column(String(20), default="form")
    confirmed_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))


class TopicOwner(Base):
    """Per-deal owner assignment for a topic (overrides the directory's expertise mapping)."""
    __tablename__ = "topic_owners"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    topic_key: Mapped[str] = mapped_column(String(80))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    set_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))
    set_at: Mapped[datetime] = _now()


class Track(Base):
    __tablename__ = "tracks"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    track: Mapped[str] = mapped_column(String(40))
    requested: Mapped[str] = mapped_column(String(20), default="inferred")  # requested | possible | inferred
    manual_stage: Mapped[Optional[str]] = mapped_column(String(40))
    manual_stage_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    updated_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))


class CaseEvent(Base):
    __tablename__ = "case_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[Optional[int]] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(20))  # deadline | cadence | milestone | decision
    text: Mapped[str] = mapped_column(Text)
    date_text: Mapped[str] = mapped_column(String(60), default="")


class ReviewDecision(Base):
    """A customer's review decision extracted from their message (e.g. 'Security is approved').
    Applied to the track by code only when the track was submitted and has nothing open."""
    __tablename__ = "review_decisions"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    track: Mapped[str] = mapped_column(String(40))  # a track name, or ALL
    decision: Mapped[str] = mapped_column(String(30))  # approved | approved_with_conditions | rejected
    condition: Mapped[str] = mapped_column(Text, default="")
    quote: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | applied
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _now()


class Obligation(Base):
    __tablename__ = "obligations"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(Text)
    due: Mapped[Optional[date]] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(20), default="open")
    created_at: Mapped[datetime] = _now()


# ---------------------------------------------------------------- sources
class Document(Base):
    __tablename__ = "documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(400))
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    storage_path: Mapped[str] = mapped_column(String(600))
    mime: Mapped[str] = mapped_column(String(100), default="")
    size: Mapped[int] = mapped_column(Integer, default=0)
    is_paste: Mapped[bool] = mapped_column(Boolean, default=False)
    uploaded_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))
    uploaded_at: Mapped[datetime] = _now()
    version_of: Mapped[Optional[int]] = mapped_column(ForeignKey("documents.id"))
    meta: Mapped[dict] = mapped_column(JSONB, default=dict)
    # classification (LLM-suggested, human-overridable)
    doc_type: Mapped[Optional[str]] = mapped_column(String(40))
    scope: Mapped[Optional[str]] = mapped_column(String(20))
    scope_customer: Mapped[Optional[str]] = mapped_column(String(200))
    as_of: Mapped[Optional[date]] = mapped_column(Date)
    as_of_text: Mapped[str] = mapped_column(String(60), default="")
    author: Mapped[str] = mapped_column(String(200), default="")
    customer_sourced: Mapped[bool] = mapped_column(Boolean, default=False)
    tags_source: Mapped[str] = mapped_column(String(10), default="llm")  # llm | human
    rationale: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="parsed")
    error: Mapped[str] = mapped_column(Text, default="")


class Segment(Base):
    __tablename__ = "segments"
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    ord: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    locator: Mapped[dict] = mapped_column(JSONB, default=dict)


# ---------------------------------------------------------------- knowledge
class Claim(Base):
    __tablename__ = "claims"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    segment_id: Mapped[Optional[int]] = mapped_column(ForeignKey("segments.id", ondelete="CASCADE"))
    requirement_id: Mapped[Optional[int]] = mapped_column(ForeignKey("requirements.id", ondelete="CASCADE"))
    topic_key: Mapped[str] = mapped_column(String(80), index=True)
    value_text: Mapped[str] = mapped_column(Text)
    value_norm: Mapped[str] = mapped_column(String(200), default="")
    certainty: Mapped[str] = mapped_column(String(20))  # confirmed | intended | hedged | question | gap
    gap_severity: Mapped[Optional[str]] = mapped_column(String(20))  # blocking | caveat
    valid_until: Mapped[Optional[date]] = mapped_column(Date)
    speaker: Mapped[str] = mapped_column(String(200), default="")
    scope: Mapped[str] = mapped_column(String(20))
    scope_customer: Mapped[str] = mapped_column(String(200), default="")
    quote: Mapped[str] = mapped_column(Text)
    source_kind: Mapped[str] = mapped_column(String(40))
    authority_rank: Mapped[int] = mapped_column(Integer)
    as_of: Mapped[Optional[date]] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="active")
    created_at: Mapped[datetime] = _now()


class Requirement(Base):
    __tablename__ = "requirements"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    segment_id: Mapped[Optional[int]] = mapped_column(ForeignKey("segments.id", ondelete="CASCADE"))
    external_id: Mapped[str] = mapped_column(String(60), default="")
    section: Mapped[str] = mapped_column(String(80), default="")
    text: Mapped[str] = mapped_column(Text)
    track: Mapped[str] = mapped_column(String(40), default="")
    kind: Mapped[str] = mapped_column(String(20), default="question")  # question | ask | decision
    is_template: Mapped[bool] = mapped_column(Boolean, default=False)
    topics: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    tagged: Mapped[bool] = mapped_column(Boolean, default=False)
    requester: Mapped[str] = mapped_column(String(200), default="")
    conditional: Mapped[bool] = mapped_column(Boolean, default=False)
    needs_customer_decision: Mapped[bool] = mapped_column(Boolean, default=False)
    covered_by: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list)
    draft_answer: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _now()


class PipelineRun(Base):
    __tablename__ = "pipeline_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    trigger: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued | running | done | failed
    progress: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime] = _now()
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    summary: Mapped[dict] = mapped_column(JSONB, default=dict)
    error: Mapped[str] = mapped_column(Text, default="")
    triggered_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))


class RequirementState(Base):
    __tablename__ = "requirement_states"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("pipeline_runs.id", ondelete="CASCADE"), index=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    requirement_id: Mapped[int] = mapped_column(ForeignKey("requirements.id", ondelete="CASCADE"), index=True)
    state: Mapped[str] = mapped_column(String(30))
    unknown_kind: Mapped[str] = mapped_column(String(20))  # quick | research | customer
    owner_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)


class Answer(Base):
    __tablename__ = "answers"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    requirement_id: Mapped[int] = mapped_column(ForeignKey("requirements.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    text: Mapped[str] = mapped_column(Text)
    citations: Mapped[list] = mapped_column(JSONB, default=list)
    assumptions: Mapped[list] = mapped_column(JSONB, default=list)
    verify: Mapped[list] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft | approved | stale | submitted
    input_hash: Mapped[str] = mapped_column(String(64))
    approved_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now()


class OutboxItem(Base):
    __tablename__ = "outbox_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30))  # answer_package | acknowledgement | customer_question | internal_ask
    recipient: Mapped[str] = mapped_column(String(200))
    recipient_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))
    subject: Mapped[str] = mapped_column(String(300), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    items: Mapped[list] = mapped_column(JSONB, default=list)
    requirement_ids: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list)
    topic_keys: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft | approved | sent | answered | superseded
    approved_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    expected_reply_by: Mapped[Optional[date]] = mapped_column(Date)
    answered_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now()


class LLMCall(Base):
    __tablename__ = "llm_calls"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[Optional[int]] = mapped_column(Integer, index=True)
    step: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(120))
    prompt_version: Mapped[str] = mapped_column(String(60))
    input_hash: Mapped[str] = mapped_column(String(64))
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cached_tokens: Mapped[int] = mapped_column(Integer, default=0)  # prompt tokens served from provider cache
    cost_usd: Mapped[float] = mapped_column(default=0.0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    cached: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="ok")
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _now()


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(60))
    entity: Mapped[str] = mapped_column(String(40), default="")
    entity_id: Mapped[Optional[int]] = mapped_column(Integer)
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    at: Mapped[datetime] = _now()
