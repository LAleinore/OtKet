"""Application configuration loaded from environment variables (.env supported)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent
DEFAULT_SQLITE_URL = f"sqlite:///{(BACKEND_DIR / 'fireguard360.db').as_posix()}"
DEV_SECRET_KEY = "dev-only-change-me-please-0123456789abcdef"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(PROJECT_ROOT / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "FireGuard 360"
    environment: str = "development"

    # Database: PostgreSQL in production, SQLite fallback for local development.
    database_url: str = DEFAULT_SQLITE_URL

    # Security (the default key is for local development only)
    secret_key: str = Field(default=DEV_SECRET_KEY)
    access_token_expire_minutes: int = 720
    # When true, read-only monitoring endpoints are available without login
    # (useful for public hackathon demos). Write actions always require a role.
    public_read: bool = True
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Seed accounts (only used when the users table is empty).
    seed_admin_password: str = "FireGuard!2026"
    seed_operator_password: str = "Operator!2026"
    seed_viewer_password: str = "Viewer!2026"

    # Simulation
    simulation_enabled: bool = True
    simulation_tick_seconds: float = 2.0

    # ML
    model_dir: str = str(PROJECT_ROOT / "ml" / "models")
    dataset_dir: str = str(PROJECT_ROOT / "ml" / "datasets")

    # Frontend static build served by FastAPI (single-origin deployment)
    frontend_dist: str = str(PROJECT_ROOT / "frontend" / "dist")

    # Blueprint uploads (stored on disk, never served publicly)
    upload_dir: str = str(PROJECT_ROOT / "data" / "uploads")
    max_upload_mb: int = 25

    # Emergency communication. NOTIFICATIONS_DEMO_MODE=true forces every channel into the
    # clearly-labelled simulator, whatever providers are configured.
    notifications_demo_mode: bool = True
    notification_worker_enabled: bool = True   # background delivery worker (tests disable it)
    sms_provider: str = ""          # "" / "simulation" | "http"
    sms_api_key: str = ""
    sms_sender_id: str = ""
    sms_api_url: str = ""
    sms_webhook_token: str = ""     # protects the delivery-receipt webhook
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    vapid_public_key: str = ""      # Web Push (prepared; requires pywebpush)
    vapid_private_key: str = ""

    # Geolocation / privacy
    location_max_age_minutes: int = 10      # older locations are treated as unknown
    location_max_accuracy_m: float = 150.0  # less accurate fixes are treated as unknown
    location_retention_hours: int = 24      # derived location results are purged after this

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if not s.database_url.strip():  # empty DATABASE_URL in .env -> SQLite fallback
        s.database_url = DEFAULT_SQLITE_URL
    if s.environment.lower() == "production" and s.secret_key == DEV_SECRET_KEY:
        raise RuntimeError("SECRET_KEY must be set to a strong random value in production.")
    # Render/Heroku style URLs use postgres:// which SQLAlchemy 2 rejects.
    if s.database_url.startswith("postgres://"):
        s.database_url = s.database_url.replace("postgres://", "postgresql+psycopg2://", 1)
    return s
