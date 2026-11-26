import os
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = BACKEND_DIR.parent

load_dotenv(ROOT_DIR / ".env")
load_dotenv(BACKEND_DIR / ".env")


class Settings:
    database_url: str = os.getenv(
        "DATABASE_URL", "postgresql+psycopg://procure:procure@localhost:5433/procure"
    )
    openrouter_key: str = os.getenv("OPENROUTER_API_KEY", "").strip()
    openai_key: str = os.getenv("OPENAI_API_KEY", "").strip()
    model_fast: str = os.getenv("LLM_MODEL_FAST", "anthropic/claude-haiku-5.5")
    model_strong: str = os.getenv("LLM_MODEL_STRONG", "anthropic/claude-sonnet-5.5")
    openai_model_fast: str = os.getenv("OPENAI_MODEL_FAST", "gpt-4.1-mini")
    openai_model_strong: str = os.getenv("OPENAI_MODEL_STRONG", "gpt-4.1")
    storage_dir: Path = Path(os.getenv("STORAGE_DIR", str(BACKEND_DIR / "storage")))
    cache_dir: Path = Path(os.getenv("LLM_CACHE_DIR", str(BACKEND_DIR / ".llm_cache")))
    prompts_dir: Path = BACKEND_DIR / "prompts"
    seed_dir: Path = ROOT_DIR / "seed"
    llm_parallelism: int = int(os.getenv("LLM_PARALLELISM", "6"))
    _as_of: str = os.getenv("AS_OF_DATE", "").strip()

    def today(self) -> date:
        if self._as_of:
            return date.fromisoformat(self._as_of)
        return date.today()


settings = Settings()
settings.storage_dir.mkdir(parents=True, exist_ok=True)
settings.cache_dir.mkdir(parents=True, exist_ok=True)
