---
name: dpa-subprocessors
description: What privacy and legal reviewers need before a DPA can be signed — subprocessor disclosures, data location, cross-border transfers, and change notification.
applies_when:
  topics_any: [privacy.subprocessors, legal.dpa, privacy.cross_border]
guidance_topics: [privacy.subprocessors, legal.dpa, privacy.cross_border, ai.provider_data_use]
checks:
  - type: topic_state
    topic: privacy.subprocessors
    states: [UNKNOWN, BLOCKED, CONFLICTING]
    title: DPA will stall on subprocessors
    message: >-
      The subprocessor list isn't confirmed for external use. In practice the DPA, cross-border answers and
      privacy sign-off all wait on it. Get Legal to approve a deal-specific list (entity, purpose, data accessed,
      location) as the first priority.
  - type: topic_state
    topic: privacy.inference_region
    states: [UNKNOWN, BLOCKED]
    title: Processing location is unknown
    message: >-
      Storage location alone doesn't answer residency questions. Reviewers ask where content is processed,
      including model inference. Confirm it with the infrastructure owner.
anticipated:
  - text: For each subprocessor, state the entity, purpose, categories of data accessed, and processing location.
    track: Privacy
    topics: [privacy.subprocessors]
  - text: Describe how the customer is notified before a new subprocessor is added, and their right to object.
    track: Legal
    topics: [privacy.subprocessors, legal.dpa]
  - text: Describe the safeguards used for any transfer of personal information outside the customer's jurisdiction.
    track: Privacy
    topics: [privacy.cross_border]
---
# DPA & subprocessor playbook

## What reviewers look for
- **A complete subprocessor list for *this* deployment**: entity, purpose, categories of data accessed, and processing location. A generic company-wide list is often not approved for external use.
- **Storage vs processing location, stated separately.** "Hosted in Canada" isn't enough if model inference happens elsewhere.
- **Change notification**: advance notice before adding a subprocessor, and the customer's right to object.
- **Model providers count as subprocessors** if they process customer content. State whether they retain data or train on it.
- **Cross-border transfers**: where data leaves the jurisdiction, which safeguards apply. Some Canadian provinces (e.g., Québec) expect a privacy impact assessment before personal information leaves the province.

## Drafting guidance
- List subprocessors with **location for each**. Only list entities a cited source confirms; never reuse another customer's list.
- Keep **storage** and **processing/inference** locations as separate statements.
- If a model provider is involved, include the **data-use terms** (retention, training) only when a source states them.
- If the list isn't approved for external use, say it is under legal review. Don't send a draft list.

## Common follow-ups
1. "Which subprocessors can access content in plain text?"
2. "Where is inference performed, and is there failover to another region?"
3. "What is your notice period for subprocessor changes?"
