"""Database nibl_der (SQLAlchemy, sync - same style as the portal backend)."""
from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.settings import settings

engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True, pool_size=5, max_overflow=5)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def now() -> datetime:
    return datetime.now(timezone.utc)


def upgrade_schema() -> None:
    """Columns added after the first release. Idempotent, never drops or changes data."""
    from sqlalchemy import text
    with engine.begin() as c:
        c.execute(text("ALTER TABLE IF EXISTS approvals ADD COLUMN IF NOT EXISTS reason TEXT NOT NULL DEFAULT ''"))
