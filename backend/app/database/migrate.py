"""Apply Alembic migrations programmatically at startup."""
from __future__ import annotations

import logging

from alembic import command
from alembic.config import Config

from app.core.config import BACKEND_DIR, get_settings

log = logging.getLogger(__name__)


def alembic_config(url: str | None = None) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", (url or get_settings().database_url).replace("%", "%%"))
    return cfg


def run_migrations(url: str | None = None) -> None:
    command.upgrade(alembic_config(url), "head")
    log.info("Database migrations applied")
