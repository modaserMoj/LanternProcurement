"""Unit tests for the deterministic resolver rules (no DB, no LLM)."""
from datetime import date

from app.pipeline.resolver import (
    ClaimView, RequirementView, TopicMeta, propagate_dependencies, resolve_requirement, resolve_topic,
)

TODAY = date(2026, 11, 26)


def topic(key="retention.app_logs", scope="deployment", comparable=True, deps=None, owner="Anthony", meta=False):
    return TopicMeta(key=key, label=key, track="Privacy", scope_level=scope, comparable=comparable,
                     depends_on=deps or [], owner_area="infra", owner_name=owner, is_meta=meta)


_id = iter(range(1, 10_000))


def claim(**kw):
    base = dict(id=next(_id), topic_key="retention.app_logs", value_text="x", value_norm="", certainty="confirmed",
                scope="this_customer", source_kind="customer_config_draft")
    base.update(kw)
    return ClaimView(**base)


def test_other_customer_is_rejected_not_used():
    t = topic()
    bp = claim(value_norm="30d", scope="other_customer", source_kind="prior_customer_answer", scope_customer="BluePeak")
    r = resolve_topic(t, [bp], TODAY)
    assert r.state == "UNKNOWN"
    assert r.rejected and "BluePeak" in r.rejected[0]["reason"]


def test_generic_doc_rejected_for_deployment_topic_but_customer_draft_used():
    t = topic()
    generic = claim(value_norm="30d", scope="generic", source_kind="generic_product_doc")
    draft = claim(value_norm="14d", certainty="intended")
    r = resolve_topic(t, [generic, draft], TODAY)
    assert r.state == "SUPPORTED_UNVERIFIED"
    assert r.value_norm == "14d"
    assert any("Generic platform capability" in x["reason"] for x in r.rejected)


def test_generic_gap_still_blocks_deployment_topic():
    t = topic(key="privacy.subprocessors")
    gap = claim(topic_key="privacy.subprocessors", value_text="old list not approved for external use",
                certainty="gap", gap_severity="blocking", scope="generic", source_kind="internal_message")
    assert resolve_topic(t, [gap], TODAY).state == "BLOCKED"


def test_generic_doc_admissible_for_platform_topic():
    t = topic(key="security.encryption", scope="platform", comparable=False)
    g = claim(topic_key="security.encryption", value_norm="tls12_aes256", scope="generic", source_kind="generic_product_doc")
    r = resolve_topic(t, [g], TODAY)
    assert r.state == "SUPPORTED_UNVERIFIED" and r.used == [g.id]


def test_questionnaire_draft_never_supports_and_mismatch_is_flagged():
    t = topic()
    qd = claim(value_norm="30d", certainty="hedged", source_kind="questionnaire_draft")
    draft = claim(value_norm="14d", certainty="intended")
    r = resolve_topic(t, [qd, draft], TODAY)
    assert r.value_norm == "14d"
    assert r.draft_mismatch and r.draft_mismatch[0]["draft"] == "30d"


def test_same_tier_disagreement_is_conflict():
    t = topic()
    a = claim(value_norm="14d", source_kind="internal_message", speaker="Dev", document_id=1)
    b = claim(value_norm="30d", source_kind="internal_message", speaker="Ops", document_id=2)
    r = resolve_topic(t, [a, b], TODAY)
    assert r.state == "CONFLICTING" and set(r.conflict) == {a.id, b.id}


def test_facets_of_one_document_do_not_conflict():
    t = topic(key="ai.management_cert", scope="platform")
    a = claim(topic_key="ai.management_cert", value_norm="certified", source_kind="evidence", scope="generic", document_id=7)
    b = claim(topic_key="ai.management_cert", value_norm="scope_platform", source_kind="evidence", scope="generic", document_id=7)
    assert resolve_topic(t, [a, b], TODAY).state == "SUPPORTED"


def test_two_copies_of_the_same_file_do_not_conflict():
    t = topic(key="supplier.insurance", scope="platform")
    lib = claim(topic_key="supplier.insurance", value_norm="cad5m_valid_until_2027-10-01", source_kind="evidence",
                scope="generic", document_id=1, content_hash="abc")
    deal = claim(topic_key="supplier.insurance", value_norm="cad5m_expires_2027-10-01", source_kind="evidence",
                 scope="generic", document_id=2, content_hash="abc")
    assert resolve_topic(t, [lib, deal], TODAY).state == "SUPPORTED"


def test_unspecified_value_is_not_support():
    t = topic(key="privacy.inference_region")
    c = claim(topic_key="privacy.inference_region", value_norm="unspecified", source_kind="internal_message", speaker="Anthony")
    r = resolve_topic(t, [c], TODAY)
    assert r.state == "UNKNOWN" and any("not established" in n for n in r.notes)


def test_higher_authority_overrides_instead_of_conflict():
    t = topic()
    chat = claim(value_norm="30d", certainty="hedged", source_kind="internal_message", speaker="Dev")
    cfg = claim(value_norm="14d", certainty="intended")
    r = resolve_topic(t, [chat, cfg], TODAY)
    assert r.state == "SUPPORTED_UNVERIFIED" and r.value_norm == "14d"
    assert r.overrides and r.overrides[0]["loser"] == chat.id


def test_owner_confirmation_is_verified():
    t = topic(key="privacy.storage_region")
    c = claim(topic_key="privacy.storage_region", value_norm="canada", source_kind="internal_message", speaker="Anthony")
    r = resolve_topic(t, [c], TODAY)
    assert r.state == "SUPPORTED" and r.verified


def test_non_owner_confirmation_is_not_verified():
    t = topic(key="privacy.storage_region")
    c = claim(topic_key="privacy.storage_region", value_norm="canada", source_kind="internal_message", speaker="Jai")
    assert resolve_topic(t, [c], TODAY).state == "SUPPORTED_UNVERIFIED"


def test_blocking_gap_blocks_until_cleared_by_newer_evidence():
    t = topic(key="security.pen_test", scope="platform")
    finding = claim(topic_key="security.pen_test", value_norm="2_medium_open", source_kind="evidence", scope="generic",
                    as_of=date(2026, 2, 1))
    gap = claim(topic_key="security.pen_test", value_text="no remediation evidence", certainty="gap",
                gap_severity="blocking", source_kind="evidence", scope="generic", as_of=date(2026, 2, 1))
    r = resolve_topic(t, [finding, gap], TODAY)
    assert r.state == "BLOCKED" and r.blocker_kind == "gap"
    retest = claim(topic_key="security.pen_test", value_norm="remediated", source_kind="evidence", scope="generic",
                   as_of=date(2026, 11, 18))
    r2 = resolve_topic(t, [finding, gap, retest], TODAY)
    assert r2.state == "SUPPORTED"


def test_caveat_gap_does_not_block():
    t = topic(key="security.assurance_report", scope="platform")
    ok = claim(topic_key="security.assurance_report", value_norm="type2_2025_final", source_kind="evidence", scope="generic")
    cav = claim(topic_key="security.assurance_report", value_text="2026 audit not final", certainty="gap",
                gap_severity="caveat", source_kind="evidence", scope="generic")
    r = resolve_topic(t, [ok, cav], TODAY)
    assert r.state == "SUPPORTED" and any("Caveat" in n for n in r.notes)


def test_expired_evidence_blocks_and_renewal_clears():
    t = topic(key="supplier.insurance", scope="platform")
    old = claim(topic_key="supplier.insurance", value_norm="cad5m", source_kind="evidence", scope="generic",
                valid_until=date(2026, 10, 1))
    r = resolve_topic(t, [old], TODAY)
    assert r.state == "BLOCKED" and r.blocker_kind == "expiry"
    new = claim(topic_key="supplier.insurance", value_norm="cad5m", source_kind="evidence", scope="generic",
                valid_until=date(2027, 10, 1), as_of=date(2026, 11, 20))
    assert resolve_topic(t, [old, new], TODAY).state == "SUPPORTED"


def test_evidence_expiring_before_target_date_blocks():
    t = topic(key="supplier.insurance", scope="platform")
    c = claim(topic_key="supplier.insurance", value_norm="cad5m", source_kind="evidence", scope="generic",
              valid_until=date(2026, 12, 1))
    assert resolve_topic(t, [c], TODAY, target_date=date(2027, 1, 15)).state == "BLOCKED"


def test_pending_customer_decision_waits():
    t = topic(key="privacy.data_categories")
    assert resolve_topic(t, [], TODAY, profile_pending=True).state == "WAITING_ON_CUSTOMER"


def test_customer_statement_settles_pending_decision():
    t = topic(key="privacy.data_categories")
    c = claim(topic_key="privacy.data_categories", value_norm="real_transcripts", source_kind="customer_statement")
    r = resolve_topic(t, [c], TODAY, profile_pending=True)
    assert r.state == "SUPPORTED_UNVERIFIED" and r.customer_decided
    out = resolve_requirement(RequirementView(1, ["privacy.data_categories"], kind="decision"), {"privacy.data_categories": r})
    assert out["state"] != "WAITING_ON_CUSTOMER"


def test_customer_statement_does_not_override_supplier_config():
    t = topic(key="ai.tool_access")
    cust = claim(topic_key="ai.tool_access", value_norm="read_write", source_kind="customer_statement", document_id=1)
    cfg = claim(topic_key="ai.tool_access", value_norm="read_only", certainty="intended", document_id=2)
    r = resolve_topic(t, [cust, cfg], TODAY)
    assert r.value_norm == "read_only" and r.state != "CONFLICTING"


def test_dependency_propagation_blocks_unknown_dependents():
    metas = {"a": topic(key="a"), "b": topic(key="b", deps=["a"]), "c": topic(key="c", deps=["b"])}
    results = {k: resolve_topic(m, [], TODAY) for k, m in metas.items()}
    propagate_dependencies(results, metas)
    assert results["a"].state == "UNKNOWN"
    assert results["b"].state == "BLOCKED" and results["b"].blocked_by == ["a"]
    assert results["c"].state == "BLOCKED"


def test_template_requirement_is_undefined():
    out = resolve_requirement(RequirementView(1, [], is_template=True), {})
    assert out["state"] == "REQUIREMENT_UNDEFINED" and out["unknown_kind"] == "customer"


def test_requirement_takes_worst_topic_state():
    metas = {"x": topic(key="x"), "y": topic(key="y")}
    rx = resolve_topic(metas["x"], [claim(topic_key="x", value_norm="1", source_kind="internal_message", speaker="Anthony")], TODAY)
    ry = resolve_topic(metas["y"], [], TODAY)
    out = resolve_requirement(RequirementView(1, ["x", "y"]), {"x": rx, "y": ry})
    assert out["state"] == "UNKNOWN" and out["worst_topic"] == "y"


def test_conditional_requirement_waits_on_customer():
    metas = {"x": topic(key="x")}
    rx = resolve_topic(metas["x"], [], TODAY)
    out = resolve_requirement(RequirementView(1, ["x"], conditional=True), {"x": rx})
    assert out["state"] == "WAITING_ON_CUSTOMER"
