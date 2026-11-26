"""Generic procurement domain knowledge. Nothing here is customer-specific.

The topic list is the join key between claims (what sources say) and requirements (what customers ask).
See ARCHITECTURE.md §6.
"""

TRACKS = [
    "Supplier", "Security", "Privacy", "AI Governance", "Resilience",
    "Legal", "Records Management", "Governance",
]

# Questionnaire section names vary by customer; map common ones onto tracks.
SECTION_TO_TRACK = {
    "supplier": "Supplier", "procurement": "Supplier", "vendor": "Supplier", "commercial": "Supplier",
    "security": "Security", "infosec": "Security", "information security": "Security",
    "privacy": "Privacy", "data protection": "Privacy",
    "ai risk": "AI Governance", "ai governance": "AI Governance", "ai": "AI Governance",
    "resilience": "Resilience", "technology resilience": "Resilience", "bcp": "Resilience",
    "legal": "Legal", "contract": "Legal",
    "records": "Records Management", "records management": "Records Management",
    "governance": "Governance",
}


def track_for_section(section: str) -> str:
    s = (section or "").strip().lower()
    if s in SECTION_TO_TRACK:
        return SECTION_TO_TRACK[s]
    for k, v in SECTION_TO_TRACK.items():
        if k in s:
            return v
    return "Supplier"


# (key, track, label, scope_level, comparable, depends_on, profile_fields, scope_defining, owner_area, description)
_T = [
    ("supplier.service_description", "Supplier", "Service description & intended use", "deployment", False, [], ["service"], False, "commercial",
     "What the service is and how this customer will use it."),
    ("supplier.company_profile", "Supplier", "Company profile", "platform", False, [], [], False, "commercial",
     "Legal entity, size, ownership, financial standing."),
    ("supplier.insurance", "Supplier", "Insurance coverage & certificate", "platform", True, [], [], False, "finance",
     "Cyber / Tech E&O insurance coverage amounts, certificate validity and expiry."),
    ("privacy.data_categories", "Privacy", "Personal information categories", "deployment", True, [], ["data_in_scope"], True, "ai_eng",
     "Whether personal information is processed and which categories (customer data, employee data, synthetic only)."),
    ("privacy.storage_region", "Privacy", "Data storage location", "deployment", True, [], ["storage_region"], False, "infra",
     "Where customer data is persisted/stored (cloud provider, region, country)."),
    ("privacy.inference_region", "Privacy", "Processing / inference location", "deployment", True, ["ai.model_providers"], ["inference_region"], False, "infra",
     "Where model inference / processing happens geographically. Distinct from storage."),
    ("privacy.cross_border", "Privacy", "Cross-border transfers", "deployment", True,
     ["privacy.storage_region", "privacy.inference_region", "privacy.subprocessors"], [], False, "legal",
     "Whether customer content leaves the customer's jurisdiction during storage or processing."),
    ("privacy.subprocessors", "Privacy", "Subprocessors with content access", "deployment", True, ["ai.model_providers"], [], False, "legal",
     "Third parties (cloud, model providers, tools) that may access customer content; approved subprocessor list."),
    ("privacy.deletion", "Privacy", "Deletion & return of data", "deployment", False, [], [], False, "infra",
     "How and when customer data is deleted or returned."),
    ("retention.source_files", "Privacy", "Retention: source files", "deployment", True, [], ["retention_source_files"], False, "infra",
     "How long uploaded/ingested source documents are retained."),
    ("retention.prompts_responses", "Privacy", "Retention: prompts & responses", "deployment", True, [], [], False, "infra",
     "How long prompts and model responses are retained."),
    ("retention.app_logs", "Privacy", "Retention: application logs", "deployment", True, [], ["retention_logs"], False, "infra",
     "How long application logs are retained."),
    ("retention.traces", "Privacy", "Retention: observability traces", "deployment", True, [], [], False, "infra",
     "Observability/tracing configuration: retention and whether payloads are captured or redacted."),
    ("security.assurance_report", "Security", "SOC 2 / assurance report", "platform", True, [], [], False, "infra",
     "SOC 2 or equivalent independent assurance: type, period, final or not, bridge letters."),
    ("security.pen_test", "Security", "Penetration test & remediation", "platform", True, [], [], False, "infra",
     "Latest external penetration test, findings and remediation evidence."),
    ("security.encryption", "Security", "Encryption", "platform", False, [], [], False, "infra",
     "Encryption in transit and at rest."),
    ("security.iam", "Security", "Identity & access management", "platform", False, [], [], False, "infra",
     "Authentication, SSO, RBAC, customer user access controls."),
    ("security.privileged_access", "Security", "Privileged production access", "platform", False, [], [], False, "infra",
     "How supplier staff access production; approvals, logging, least privilege."),
    ("security.incident_response", "Security", "Incident response & notification", "platform", False, [], [], False, "infra",
     "Incident response process and customer notification commitments."),
    ("security.vulnerability_mgmt", "Security", "Vulnerability management", "platform", False, [], [], False, "infra",
     "Patching, scanning, remediation SLAs."),
    ("ai.use_case", "AI Governance", "AI use case & users", "deployment", False, [], ["service"], False, "ai_eng",
     "What the AI does for this customer, who uses it, risk level."),
    ("ai.model_providers", "AI Governance", "Model providers (this configuration)", "deployment", True, [], ["model_providers"], True, "ai_eng",
     "Which model providers are used for this customer's configuration (primary)."),
    ("ai.model_fallback", "AI Governance", "Model routing / fallback", "deployment", True, ["ai.model_providers"], ["model_fallback"], True, "ai_eng",
     "Secondary/fallback model provider and routing for this customer: enabled or disabled."),
    ("ai.provider_data_use", "AI Governance", "Provider retention / training on content", "deployment", True, ["ai.model_providers"], [], False, "legal",
     "Whether model providers can retain or train on customer content."),
    ("ai.tool_access", "AI Governance", "Tool / API access & authorization", "deployment", True, [], ["tool_access"], True, "ai_eng",
     "Whether the AI can call tools/APIs/connectors; read-only vs read/write; allowlisting; authorization."),
    ("ai.external_actions", "AI Governance", "External actions", "deployment", True, ["ai.tool_access"], ["external_actions"], True, "ai_eng",
     "Whether the AI can take actions in external systems (enabled/disabled)."),
    ("ai.human_oversight", "AI Governance", "Human oversight & approval boundaries", "deployment", False, ["ai.tool_access"], ["human_approval"], False, "ai_eng",
     "Where humans must approve or confirm AI outputs/actions."),
    ("ai.prompt_injection", "AI Governance", "Prompt injection & untrusted content controls", "platform", False, [], [], False, "ai_eng",
     "Controls against prompt injection and untrusted documents."),
    ("ai.evaluation", "AI Governance", "Evaluation methodology", "platform", False, [], [], False, "ai_eng",
     "How quality/safety is evaluated."),
    ("ai.limitations", "AI Governance", "Known limitations", "platform", False, [], [], False, "ai_eng",
     "Known limitations and failure modes."),
    ("ai.provenance_uncertainty", "AI Governance", "Provenance, citations & uncertainty", "platform", False, [], [], False, "ai_eng",
     "Citations, source provenance, uncertainty handling in outputs."),
    ("ai.monitoring", "AI Governance", "AI monitoring & incidents", "platform", False, [], [], False, "ai_eng",
     "Monitoring of AI behaviour in production and AI incident handling."),
    ("ai.management_cert", "AI Governance", "AI management certification (ISO 42001)", "platform", True, [], [], False, "ai_eng",
     "ISO/IEC 42001 or similar AI management system certification: scope, validity."),
    ("resilience.rto_rpo", "Resilience", "RTO / RPO", "deployment", True, [], [], False, "infra",
     "Approved recovery time and recovery point objectives and supporting evidence."),
    ("resilience.bcp_dr", "Resilience", "Business continuity & DR", "platform", False, [], [], False, "infra",
     "BCP/DR plans, testing, backups."),
    ("legal.dpa", "Legal", "Data processing agreement (DPA)", "deployment", False,
     ["privacy.subprocessors", "privacy.cross_border"], [], False, "legal",
     "DPA status and the technical facts needed to complete it."),
    ("legal.external_claims", "Legal", "Externally approved claims", "platform", False, [], [], False, "legal",
     "Which statements are approved for external use."),
    ("records.retention_schedule", "Records Management", "Records management / retention schedule", "deployment", False,
     ["retention.source_files"], [], False, "records",
     "Whether customer records-management requirements apply and retention schedule alignment."),
    ("governance.approval_boundaries", "Governance", "Internal approval of external responses", "platform", False, [], [], False, "commercial",
     "Supplier's internal approval process for answers before submission."),
    ("meta.delay_risks", "Governance", "Information likely to delay approval", "deployment", False, [], [], False, "commercial",
     "Answered from the system's own computed blockers."),
    ("meta.human_approval_required", "Governance", "Responses requiring human approval", "deployment", False, [], [], False, "commercial",
     "Answered from the system's approval policy and unverified items."),
]

# Expertise areas: topics are owned by an area; people in the directory have areas.
AREAS = {
    "commercial": "Commercial / deal",
    "ai_eng": "AI engineering",
    "infra": "Infrastructure & security",
    "legal": "Legal & privacy",
    "finance": "Finance & insurance",
    "records": "Records management",
}

TOPICS = [
    dict(key=k, track=tr, label=lb, scope_level=sl, comparable=cmp, depends_on=dep, profile_fields=pf,
         scope_defining=sd, owner_area=oa, description=desc, is_meta=k.startswith("meta."))
    for (k, tr, lb, sl, cmp, dep, pf, sd, oa, desc) in _T
]
TOPIC_KEYS = {t["key"] for t in TOPICS}

# Case deployment profile (New Case form, part B). Each field: value | unknown | pending_customer.
PROFILE_FIELDS = [
    ("data_in_scope", "Data in scope", "e.g. synthetic only / employee data / customer personal information"),
    ("storage_region", "Storage region", "Where data is persisted, e.g. AWS Canada"),
    ("inference_region", "Inference region", "Where model processing happens. Keep separate from storage."),
    ("model_providers", "Model providers", "Primary model provider(s) for this deployment"),
    ("model_fallback", "Fallback provider", "Secondary provider: enabled / disabled / pending approval"),
    ("tool_access", "Tool access", "None / read-only allowlisted / read-write"),
    ("external_actions", "External actions", "Can the AI act in external systems?"),
    ("human_approval", "Human approval points", "Where humans confirm outputs or actions"),
    ("retention_source_files", "Source file retention", "How long uploaded documents are kept"),
    ("retention_logs", "Log retention", "Application log retention"),
]
PROFILE_FIELD_KEYS = [f[0] for f in PROFILE_FIELDS]

DOC_TYPES = [
    "customer_request", "questionnaire", "internal_message", "customer_config_draft",
    "generic_product_doc", "prior_customer_answer", "evidence", "reference_guidance",
    "people_directory", "other",
]

# Authority rank by source kind (higher wins). See ARCHITECTURE.md §7.3.
SOURCE_RANK = {
    "evidence": 6,
    "internal_confirmed": 5,
    "customer_config_draft": 4,
    "internal_message": 3,
    "generic_product_doc": 2,
    "other": 2,
    # Customer statements settle the customer's own decisions/scope, but never override supplier facts.
    "customer_statement": 2,
    "questionnaire_draft": 1,
    "prior_customer_answer": 0,
}

STATES = [
    "SUPPORTED", "SUPPORTED_UNVERIFIED", "CONFLICTING", "UNKNOWN",
    "BLOCKED", "WAITING_ON_CUSTOMER", "REQUIREMENT_UNDEFINED",
]
# Worst first — a requirement takes the worst state of its topics.
STATE_PRIORITY = [
    "REQUIREMENT_UNDEFINED", "BLOCKED", "CONFLICTING", "UNKNOWN",
    "WAITING_ON_CUSTOMER", "SUPPORTED_UNVERIFIED", "SUPPORTED",
]
UNKNOWN_KIND = {
    "SUPPORTED": "quick", "SUPPORTED_UNVERIFIED": "quick",
    "CONFLICTING": "research", "UNKNOWN": "research", "BLOCKED": "research",
    "WAITING_ON_CUSTOMER": "customer", "REQUIREMENT_UNDEFINED": "customer",
}

MANUAL_STAGES = [
    "approved_internally", "submitted", "customer_follow_up",
    "approved", "approved_with_conditions", "rejected",
]
