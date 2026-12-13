"""Runtime configuration. Every secret comes from the environment (see .env.example)."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]          # repository root
DATABASE_DIR = ROOT / "database"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(ROOT / ".env"), extra="ignore")

    app_env: str = "development"                    # development | production | test
    database_url: str = "postgresql://safeside:safeside_dev@localhost:5432/safeside"
    db_pool_min: int = 1
    db_pool_max: int = 10

    secret_key: str = "change-me"                   # used to pepper token hashes
    cookie_secure: bool = False                     # True behind HTTPS
    visitor_session_minutes: int = 120
    auth_session_days: int = 14
    purge_interval_seconds: int = 600

    # Evidence gating. Production must keep DEMO_MODE false.
    demo_mode: bool = False

    # AI (OpenAI-compatible endpoint: Ollama, vLLM, LM Studio, Groq, OpenRouter...)
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = "qwen2.5:14b-instruct"
    llm_timeout_seconds: float = 25.0
    agent_max_steps: int = 4

    # Web search for the agent: tavily | brave | searxng | none
    search_provider: str = "none"
    search_api_key: str = ""
    searxng_url: str = ""

    admin_email: str = ""
    admin_password: str = ""

    cors_origins: str = "http://localhost:3000"

    @property
    def ai_enabled(self) -> bool:
        return bool(self.llm_base_url)


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if s.app_env == "production":
        if s.demo_mode:
            raise RuntimeError("DEMO_MODE must be false in production: unverified evidence would be shown.")
        if s.secret_key in ("change-me", "") or len(s.secret_key) < 32:
            raise RuntimeError("SECRET_KEY must be a random value of at least 32 characters in production.")
        if not s.cookie_secure:
            raise RuntimeError("COOKIE_SECURE must be true in production (HTTPS).")
    return s
