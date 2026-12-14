"""Configuration layer: reads every setting from environment / .env.

Fail-fast rule: if a REQUIRED variable is missing, the app refuses to start
here — with a clear message — instead of misbehaving later at request time.

Optional values have guarded defaults; their milestones validate them when
they start using them.
"""

import secrets

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Every knob of the application in one place (see .env.example)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- Database (required — the backend cannot start without it) ---
    POSTGRES_USER: str
    POSTGRES_PASSWORD: str
    POSTGRES_DB: str
    DATABASE_URL: str

    # --- Redis (required — broker + health check) ---
    REDIS_URL: str

    # --- OpenRouter: all AI goes through this account (used from M3) ---
    OPENROUTER_API_KEY: str = ""
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"
    CHAT_MODEL: str = ""            # chat + vision (answers, figure captions)
    EMBEDDING_MODEL: str = ""       # embeddings for meaning search
    RERANK_MODEL: str = ""          # re-ranks retrieval candidates
    EMBED_DIM: int = 2048           # must match the embedding model's output AND vector(2048) (V4)

    # --- TEMPORARY test chat provider (Z.ai GLM) — remove when the OpenRouter
    # --- budget resets; revert = delete the ZAI_* config + set CHAT_PROVIDER
    # --- back to "openrouter". Chat only; embeddings stay on OpenRouter/nemotron.
    ZAI_API_KEY: str = ""
    ZAI_BASE_URL: str = "https://api.z.ai/api/paas/v4"
    ZAI_CHAT_MODEL: str = ""
    CHAT_PROVIDER: str = "openrouter"   # openrouter | zai (explicit selection, no auto-detect)

    # --- Auth (M1A) ---
    # JWT_SECRET: a RANDOM default is generated per process so a forgotten
    # .env never ships a static secret — but tokens then die on every
    # restart, so SET THIS IN .ENV for stable sessions (noted in .env.example).
    JWT_SECRET: str = secrets.token_urlsafe(48)
    JWT_EXPIRE_MINUTES: int = 30       # access-token lifetime (M1A decision)
    REFRESH_EXPIRE_DAYS: int = 14      # refresh-token lifetime (M1A decision)

    # --- Limits & thresholds (free-tier friendliness, spec NFR1) ---
    RATE_LIMIT_RPM: int = 15        # max OpenRouter requests per minute
    MAX_UPLOAD_MB: int = 100
    # Statement timeout for LLM-generated SQL (M3-F2). WHY: generated SQL is
    # untrusted input — a validator-clean pg_sleep()/cartesian JOIN must not
    # hang a worker thread; the role (V6) stops exfiltration, this stops hangs.
    # WHY ge=1: Postgres reads statement_timeout=0 as UNLIMITED — a 0 here
    # would silently reopen the pg_sleep DoS hole the timeout exists to close.
    QA_SQL_TIMEOUT_SECONDS: int = Field(default=5, ge=1)


# One shared instance — imported everywhere (app.core.config.settings)
settings = Settings()
