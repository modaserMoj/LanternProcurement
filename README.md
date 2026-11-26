# Procurement Navigator

A vendor-side prototype that helps Lantern AI move enterprise procurement reviews forward. For each deal it shows **what is required, what is known, what is unresolved, what is blocking, and what to do next**, and it keeps that current as new information arrives.

Design: [ARCHITECTURE.md](ARCHITECTURE.md).

## Layout
```
backend/    FastAPI + SQLAlchemy + Postgres; pipeline, resolver, LLM gateway, agent
frontend/   React + Vite + TypeScript + Tailwind
seed/       company_library/ (shared evidence, incl. a labelled DEMO ISO 42001 cert), demo_updates/ (live-demo inputs)
CASE_1_Acme_Bank/, CASE_2_Northstar_Telecom/   input folders (untouched)
```

## Run it
Prerequisites: Docker Desktop running, Python 3.12, Node 20+.

```bash
# 1. config
cp .env.example .env            # add OPENROUTER_API_KEY (or OPENAI_API_KEY)

# 2. database
docker compose up -d            # Postgres 16 on localhost:5433

# 3. backend
cd backend
py -3.12 -m venv .venv && .venv\Scripts\pip install -r requirements.txt   # (Windows)
.venv\Scripts\python -m app.seed --reset --cases   # seed directory, company library, and both demo deals
.venv\Scripts\python -m uvicorn app.main:app --port 8000

# 4. frontend (new terminal)
cd frontend
npm install
npm run dev                     # http://localhost:5173
```

`--cases` imports both case folders as deals (Northstar led by Jai, Acme led by Parsa). Leave it out to create deals yourself from the UI as an admin.

## Useful commands
| Command (in `backend/`) | What it does |
|---|---|
| `python -m pytest -q tests` | Unit tests for the deterministic resolver rules |
| `python -m app.report` | Text report of every deal's computed states, blockers and next actions |
| `python eval\run_eval.py` | **Evaluation**: rebuilds both deals from the original folders in a separate `procure_eval` database and scores them against the hand-labelled key in `eval/labels.yaml`. It reports state accuracy, *dangerous* false-supported errors, trap values and rejections, plus LLM calls, tokens and cost. The report is written to `eval/results/latest.md` |
| `python -m app.seed --reset` | Wipe and reseed. The LLM cache in `backend/.llm_cache` is kept, so reruns are free and identical |

## Demo inputs
See [seed/demo_updates/README.md](seed/demo_updates/README.md): a renewed insurance certificate, a pen-test retest letter, Anthony's confirmation, a contradicting message from Dev, and Acme's data decision. All synthetic inputs are labelled DEMO.

## Notes
- Prototype login: use the "Viewing as" switcher in the header. Permissions are enforced by the backend.
- Nothing is ever sent to a customer automatically. The Outbox drafts messages, and a person approves, sends and marks them sent.
- Set `AS_OF_DATE` in `.env` to freeze "today" for reproducible expiry and deadline checks.
