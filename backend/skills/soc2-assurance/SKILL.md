---
name: soc2-assurance
description: How security reviewers assess SOC 2 / independent assurance — report periods, bridge letters, exceptions, and what counts as current evidence.
applies_when:
  topics_any: [security.assurance_report]
guidance_topics: [security.assurance_report]
checks:
  - type: claim_matches
    topic: security.assurance_report
    pattern: "not (yet )?final|in progress|pending|not been issued"
    title: Prepare a SOC 2 bridge letter
    message: >-
      The latest SOC 2 report covers a past period and the next one isn't final. Security reviewers usually ask
      for a bridge (gap) letter covering the time since the report period ended. Prepare it now rather than
      waiting for the follow-up.
    suppress_if_asked: "bridge letter|gap letter"
    resolved_if: "bridge letter|gap letter"
  - type: topic_state
    topic: security.assurance_report
    states: [UNKNOWN, BLOCKED]
    title: No current assurance report
    message: >-
      There is no current SOC 2 or equivalent report. Expect this to block the Security review; ask the owner for
      the latest report, or for a readiness letter and audit timeline.
anticipated:
  - text: Provide a bridge letter covering the period from the end of the last SOC 2 report to today.
    track: Security
    topics: [security.assurance_report]
  - text: List any exceptions noted in the SOC 2 report and how each was remediated.
    track: Security
    topics: [security.assurance_report]
  - text: Confirm which complementary user entity controls (CUECs) the customer is responsible for.
    track: Security
    topics: [security.assurance_report]
---
# SOC 2 assurance playbook

## What reviewers look for
- **Type II, not Type I.** Type II tests controls operating over a period; Type I is a point-in-time design review.
- **Recency.** A report whose period ended more than ~12 months ago is usually considered stale.
- **Coverage gap.** For the months between the end of the report period and today, reviewers ask for a **bridge (gap) letter**: a management assertion that no material control changes occurred.
- **Scope.** The report must cover the systems that deliver this service (the product, hosting and supporting processes).
- **Exceptions.** Reviewers read the auditor's exceptions and expect a remediation status for each.
- **CUECs.** Complementary user entity controls describe what the customer must do themselves (e.g., manage their own user access).

## Drafting guidance
- State the report **type, period start and end, and whether it is final**. Never imply a report is current if its period has ended without saying so.
- If a newer audit is in progress, say so and offer a bridge letter. Don't promise an issue date unless one is cited.
- Mention exceptions only if a source states them; never claim "no exceptions" without a source.
- Offer the report under NDA; don't paste report contents into questionnaire answers.

## Common follow-ups
1. "Please provide a bridge letter to today."
2. "Were there exceptions, and how were they remediated?"
3. "Which subservice organizations are carved out?"
