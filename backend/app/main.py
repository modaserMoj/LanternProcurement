from fastapi import FastAPI
from sqlalchemy import text
from fastapi.middleware.cors import CORSMiddleware

from . import jobs
from .api import router
from .db import Base, engine
from .seed import seed_reference_data

app = FastAPI(title="Procurement Navigator", version="0.1")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])
app.include_router(router)


MIGRATIONS = [  # tiny additive migrations for existing databases (prototype; production would use Alembic)
    "ALTER TABLE llm_calls ADD COLUMN IF NOT EXISTS cached_tokens integer DEFAULT 0",
    "ALTER TABLE llm_calls ADD COLUMN IF NOT EXISTS cost_usd double precision DEFAULT 0",
]


def migrate():
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        for sql in MIGRATIONS:
            conn.execute(text(sql))


@app.on_event("startup")
def startup():
    migrate()
    seed_reference_data()
    jobs.start_worker()
