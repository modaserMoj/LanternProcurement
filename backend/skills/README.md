# Skills: procurement playbooks

A skill packages domain know-how for one review type or industry. To add a new industry or framework, add a folder here; no code changes are needed.

```
skills/<name>/SKILL.md
---
name: ...                # unique id
description: ...         # one line, always visible to the agent (progressive disclosure)
applies_when:            # all keys must match (AND); values within a key are OR
  topics_any: [...]      # deal has a requirement on one of these topics
  industry_any: [...]    # substring of the deal's industry (case-insensitive)
  jurisdiction_any: [...]
guidance_topics: [...]   # requirements on these topics get the "## Drafting guidance" section in L6
checks:                  # deterministic heads-ups, evaluated by code (no LLM)
  - type: claim_matches | topic_state
    ...
anticipated:             # likely customer asks for this industry/framework; shown as ANTICIPATED, never as requirements
  - {text: ..., track: ..., topics: [...]}
---
Markdown body. "## Drafting guidance" is injected into answer drafting; the full body is loadable by the agent.
```

Content here is general practice for demo purposes. It is not legal or regulatory advice.
