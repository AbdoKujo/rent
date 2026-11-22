"""App configuration (operator level). Everything personal (keys, mailbox, preferences)
is stored per user in the database and edited in the app, never here.

    RENT_MODE=hosted  multi-user: login/register, Postgres, secure cookies (default)
    RENT_MODE=local   one person on their own computer: no login, SQLite is fine
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent

# A real desktop browser UA. Some sites (Lokaviz/Anubis) reject "HeadlessChrome".
DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36"
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", env_prefix="RENT_", extra="ignore")

    mode: Literal["hosted", "local"] = "hosted"

    # --- storage ---
    data_dir: Path = BACKEND_DIR / "data"
    database_url: str = Field(default="", validation_alias=AliasChoices("DATABASE_URL", "RENT_DATABASE_URL"))
    db_pool_size: int = 10
    secret_key: str = Field(default="", validation_alias=AliasChoices("SECRET_KEY", "RENT_SECRET_KEY"))

    # --- web ---
    app_url: str = "http://localhost:5173"  # public URL of the dashboard (CORS, cookies, links in e-mails)
    extra_cors_origins: list[str] = []
    host: str = "127.0.0.1"
    port: int = 8000
    run_worker: bool = True  # False in production: run `rent worker` as its own process
    allow_registration: bool = True
    session_days: int = 30
    cookie_secure: bool | None = None  # None = automatic (True when app_url is https)
    max_upload_mb: int = 15
    trust_proxy: bool = False  # behind a reverse proxy (Caddy, nginx): take the client IP from X-Forwarded-For

    # --- scraping (shared by everyone: crawl once, match for all users) ---
    user_agent: str = DEFAULT_UA
    http_timeout: float = 20.0
    browser_headless: bool = True
    snapshot_days: int = 7

    # --- AI: app-level providers (users can add their own keys in the app) ---
    ai_enabled: bool = True
    ai_extract_model: str = "claude-opus-5-5"  # default Claude models (Claude provider only)
    ai_draft_model: str = "claude-opus-5-5"
    anthropic_api_key: str = Field(default="", validation_alias=AliasChoices("ANTHROPIC_API_KEY", "RENT_ANTHROPIC_API_KEY"))
    xai_api_key: str = Field(default="", validation_alias=AliasChoices("XAI_API_KEY", "GROK_API_KEY"))
    groq_api_key: str = Field(default="", validation_alias=AliasChoices("GROQ_API_KEY"))
    gemini_api_key: str = Field(default="", validation_alias=AliasChoices("GEMINI_API_KEY", "GOOGLE_API_KEY"))
    openrouter_api_key: str = Field(default="", validation_alias=AliasChoices("OPENROUTER_API_KEY"))
    cerebras_api_key: str = Field(default="", validation_alias=AliasChoices("CEREBRAS_API_KEY"))
    mistral_api_key: str = Field(default="", validation_alias=AliasChoices("MISTRAL_API_KEY"))
    ollama: bool = False

    # --- commute: optional app-level PRIM key (users can add their own) ---
    prim_api_key: str = Field(default="", validation_alias=AliasChoices("PRIM_API_KEY", "RENT_PRIM_API_KEY"))

    # --- outgoing e-mail for the app itself (password reset); optional ---
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""

    @property
    def local(self) -> bool:
        return self.mode == "local"

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            url = self.database_url
            if url.startswith("postgres://"):  # Heroku/Render style
                url = "postgresql+psycopg://" + url[len("postgres://"):]
            elif url.startswith("postgresql://"):
                url = "postgresql+psycopg://" + url[len("postgresql://"):]
            return url
        return f"sqlite:///{(self.data_dir / 'rent.db').as_posix()}"

    @property
    def secure_cookies(self) -> bool:
        return self.cookie_secure if self.cookie_secure is not None else self.app_url.startswith("https://")

    @property
    def cors_origins(self) -> list[str]:
        origins = {self.app_url.rstrip("/"), *self.extra_cors_origins}
        if self.local or "localhost" in self.app_url or "127.0.0.1" in self.app_url:
            origins |= {"http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:8000", "http://127.0.0.1:8000"}
        return sorted(origins)

    @property
    def snapshots_dir(self) -> Path:
        return self.data_dir / "snapshots"

    @property
    def documents_dir(self) -> Path:
        return self.data_dir / "documents"

    @property
    def screenshots_dir(self) -> Path:
        return self.data_dir / "screenshots"

    def check(self) -> list[str]:
        """Problems that make a hosted deployment unsafe."""
        problems = []
        if self.mode == "hosted":
            if not self.secret_key or len(self.secret_key) < 32:
                problems.append("SECRET_KEY must be set (32+ random characters) in hosted mode")
            if self.resolved_database_url.startswith("sqlite"):
                problems.append("DATABASE_URL should point to PostgreSQL in hosted mode (SQLite = one writer at a time)")
        return problems


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    for d in (s.data_dir, s.snapshots_dir, s.documents_dir, s.screenshots_dir):
        d.mkdir(parents=True, exist_ok=True)
    return s
