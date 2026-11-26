---
name: banking-canada
description: What Canadian federally regulated banks typically expect from technology and AI vendors — third-party risk, technology/cyber risk, model risk, residency and exit planning.
applies_when:
  industry_any: [bank, banking, financial, credit union]
  jurisdiction_any: [canada]
guidance_topics: [privacy.storage_region, privacy.inference_region, privacy.cross_border, security.incident_response, resilience.bcp_dr, resilience.rto_rpo, ai.evaluation, ai.monitoring, ai.human_oversight]
checks:
  - type: topic_state
    topic: resilience.rto_rpo
    states: [UNKNOWN, BLOCKED, CONFLICTING]
    title: Banks will need approved RTO/RPO with test evidence
    message: >-
      Bank technology-risk reviews expect approved recovery objectives backed by a recent DR test. A draft or
      another customer's figure won't pass. Get approved values and test evidence from the infrastructure owner.
  - type: topic_state
    topic: ai.evaluation
    states: [UNKNOWN, BLOCKED]
    title: Model-risk documentation will be requested
    message: >-
      Bank model-risk reviews of AI systems typically ask for validation/evaluation results, monitoring and known
      limitations. Prepare an evaluation summary before the AI governance review.
anticipated:
  - text: Confirm the customer's right to audit and access information about the service, including through regulators.
    track: Legal
    topics: []
  - text: Disclose material subcontractors (fourth parties) and how their risks are managed.
    track: Supplier
    topics: [privacy.subprocessors]
  - text: Describe incident notification timelines to the bank for incidents affecting its data or service.
    track: Security
    topics: [security.incident_response]
  - text: Provide business continuity and disaster recovery test results from the last 12 months.
    track: Resilience
    topics: [resilience.bcp_dr, resilience.rto_rpo]
  - text: Describe the exit plan — data return, deletion and transition assistance at termination.
    track: Legal
    topics: [privacy.deletion]
  - text: Provide model risk documentation for AI components — validation, ongoing monitoring, limitations and human oversight.
    track: AI Governance
    topics: [ai.evaluation, ai.monitoring, ai.limitations, ai.human_oversight]
---
# Canadian banking playbook

Federally regulated banks in Canada manage vendors under OSFI guidance, notably third-party risk management (Guideline B-10), technology and cyber risk (Guideline B-13), and model risk management (Guideline E-23) for models including AI/ML. Expect their questionnaires to reflect these. Exact obligations depend on the bank's own policies.

## What reviewers look for
- **Third-party risk:** due diligence, material subcontractors, right to audit, incident notification, data location, exit planning.
- **Technology and cyber risk:** security controls with evidence, tested BCP/DR, approved RTO/RPO.
- **Model risk (AI):** intended use, validation and evaluation results, monitoring, limitations, and human oversight of outputs.
- **Data residency:** many banks prefer Canadian storage *and* processing and will ask about failover regions.
- **Real customer data raises the bar.** Moving a pilot from synthetic to real customer data typically triggers fuller privacy and model-risk reviews.

## Drafting guidance
- Be explicit about **data location for storage, processing and backups**, and about any failover region.
- For incident response, state **notification timelines** only when a source gives them.
- For AI questions, separate **what the model does** from **what humans approve**; banks look for clear human-oversight boundaries.
- Recovery objectives must be **approved values backed by test evidence**, never another customer's contractual figures.
- Use precise, conservative wording. Avoid claims like "fully compliant with OSFI" unless Legal has approved that exact statement.

## Common follow-ups
1. "Is any data processed outside Canada, including failover?"
2. "When was DR last tested, and what were the results?"
3. "How is model performance monitored, and who can override the model?"
