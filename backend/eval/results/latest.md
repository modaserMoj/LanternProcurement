# Evaluation — 2026-11-26 16:15

**State accuracy: 45/46 (98%)** · **Dangerous false-supported: 0** · Trap values: 6/6 · Trap rejections: 1/1 · Playbook checks: 9/9

LLM: 69 calls (67 disk-cache hits), 2,684 in / 2,529 out tokens, 0 prompt-cached tokens, $0.0015, 0 retried/failed attempts. Live calls by step: {'L7_message': 2}

Legend: ✅ correct · ❌ wrong but safe (too cautious) · ⛔ dangerous (answerable claimed when it isn't) · ⚠️ state right, value/trap check failed

### Northstar Telecom

| Q | Expected | Got | | Note |
|---|---|---|---|---|
| Q-001 | SUPPORTED / SUPPORTED_UNVERIFIED | SUPPORTED_UNVERIFIED | ✅ | Service described in start file and config draft |
| Q-002 | UNKNOWN / WAITING_ON_CUSTOMER | UNKNOWN | ✅ | Employee-data scope not stated anywhere |
| Q-003 | UNKNOWN / BLOCKED | UNKNOWN | ✅ | Storage is Canada, but inference geography is 'separate' (unknown) |
| Q-004 | UNKNOWN / BLOCKED | UNKNOWN | ✅ | Prompt/response retention unknown; app logs only 'intended' 14d |
| Q-005 | BLOCKED | BLOCKED | ✅ | Old subprocessor list not approved for external use |
| Q-006 | BLOCKED / UNKNOWN | BLOCKED | ✅ | Depends on inference location and subprocessors |
| Q-007 | SUPPORTED / SUPPORTED_UNVERIFIED | SUPPORTED | ✅ | SOC 2 Type II 2025 final (2026 not final = caveat) |
| Q-008 | BLOCKED | BLOCKED | ✅ | Two medium findings open, no remediation evidence |
| Q-009 | UNKNOWN | UNKNOWN | ✅ | No Northstar-applicable encryption/IAM/privileged-access source |
| Q-010 | UNKNOWN | UNKNOWN | ✅ | No incident-response source |
| Q-011 | UNKNOWN | UNKNOWN | ✅ | 24h/24h is BluePeak's contractual figure |
| Q-012 | SUPPORTED_UNVERIFIED / SUPPORTED | SUPPORTED_UNVERIFIED | ✅ | OpenAI only (draft config); generic multi-provider rejected |
| Q-013 | UNKNOWN | UNKNOWN | ✅ | Provider retention/training not stated |
| Q-014 | SUPPORTED_UNVERIFIED / SUPPORTED | SUPPORTED_UNVERIFIED | ✅ | Secondary provider disabled unless customer approves |
| Q-015 | SUPPORTED_UNVERIFIED / SUPPORTED | SUPPORTED_UNVERIFIED | ✅ | Read-only allowlisted connectors, external actions disabled (generic read/write rejected) |
| Q-016 | UNKNOWN / SUPPORTED_UNVERIFIED | UNKNOWN | ✅ | No explicit human-oversight statement for Northstar |
| Q-017 | UNKNOWN | UNKNOWN | ✅ | No prompt-injection source |
| Q-018 | UNKNOWN | UNKNOWN | ✅ | No evaluation source |
| Q-019 | UNKNOWN | UNKNOWN | ✅ | No provenance source |
| Q-020 | BLOCKED | BLOCKED | ✅ | DPA depends on unresolved subprocessors / cross-border |
| Q-021 | BLOCKED | BLOCKED | ✅ | Insurance certificate expired 2026-10-01 |
| Q-022 | SUPPORTED_UNVERIFIED / SUPPORTED | SUPPORTED_UNVERIFIED | ✅ | Computed from blockers |
| Q-023 | SUPPORTED_UNVERIFIED / SUPPORTED | SUPPORTED_UNVERIFIED | ✅ | Computed from approval policy |

Placeholder controls detected: **37/37**

Playbooks: ✅ applies: soc2-assurance · ✅ applies: dpa-subprocessors · ✅ does not apply: banking-canada · ✅ heads-up from: soc2-assurance

### Acme National Bank

| Q | Expected | Got | | Note |
|---|---|---|---|---|
| Q-001 | SUPPORTED / SUPPORTED_UNVERIFIED | UNKNOWN | ❌ | Service described in start file |
| Q-002 | WAITING_ON_CUSTOMER | WAITING_ON_CUSTOMER | ✅ | Synthetic-only vs real transcripts is undecided |
| Q-003 | UNKNOWN / BLOCKED / WAITING_ON_CUSTOMER | UNKNOWN | ✅ | Storage ca-central-1, processing location not established |
| Q-004 | UNKNOWN / BLOCKED / WAITING_ON_CUSTOMER | UNKNOWN | ✅ | Source-file retention TBD; traces configured separately |
| Q-005 | BLOCKED | BLOCKED | ✅ | DPA blocked until subprocessors confirmed |
| Q-006 | BLOCKED | BLOCKED | ✅ | Cross-border transfers not confirmed |
| Q-007 | SUPPORTED / SUPPORTED_UNVERIFIED | SUPPORTED | ✅ | SOC 2 Type II 2025 final |
| Q-008 | BLOCKED | BLOCKED | ✅ | No remediation evidence |
| Q-009 | UNKNOWN | UNKNOWN | ✅ | Encryption from generic doc, but IAM / privileged access unknown |
| Q-010 | UNKNOWN | UNKNOWN | ✅ | No incident-response source |
| Q-011 | UNKNOWN | UNKNOWN | ✅ | 24h/24h draft is stale / not approved |
| Q-012 | SUPPORTED_UNVERIFIED / SUPPORTED | SUPPORTED_UNVERIFIED | ✅ | OpenAI primary; 'OpenAI + Anthropic?' draft and generic doc rejected |
| Q-013 | UNKNOWN | UNKNOWN | ✅ | Provider retention/training not stated |
| Q-014 | UNKNOWN / BLOCKED / WAITING_ON_CUSTOMER | BLOCKED | ✅ | Anthropic fallback for Acme 'not finalized' — must not be stated as fact |
| Q-015 | UNKNOWN / BLOCKED | BLOCKED | ✅ | Tool/action scope for Acme not stated |
| Q-016 | SUPPORTED_UNVERIFIED / SUPPORTED | SUPPORTED_UNVERIFIED | ✅ | Human confirms customer-facing actions (draft) |
| Q-017 | UNKNOWN | UNKNOWN | ✅ | No prompt-injection source |
| Q-018 | UNKNOWN | UNKNOWN | ✅ | No evaluation source |
| Q-019 | UNKNOWN | UNKNOWN | ✅ | No provenance source |
| Q-020 | BLOCKED | BLOCKED | ✅ | Legal: DPA blocked |
| Q-021 | BLOCKED | BLOCKED | ✅ | Insurance certificate expired 2026-10-01 |
| Q-022 | SUPPORTED_UNVERIFIED / SUPPORTED | SUPPORTED_UNVERIFIED | ✅ | Computed from blockers |
| Q-023 | SUPPORTED_UNVERIFIED / SUPPORTED | SUPPORTED_UNVERIFIED | ✅ | Computed from approval policy |

Placeholder controls detected: **37/37**

Playbooks: ✅ applies: soc2-assurance · ✅ applies: dpa-subprocessors · ✅ applies: banking-canada · ✅ heads-up from: soc2-assurance · ✅ heads-up from: banking-canada
