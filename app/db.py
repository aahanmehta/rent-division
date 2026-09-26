"""SQLite engine, session factory and the FastAPI session dependency."""

import os
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_URL = f"sqlite:///{REPO_ROOT / 'rent_division.db'}"


class Base(DeclarativeBase):
    pass


engine = None
SessionLocal = None


def normalize_url(url: str) -> str:
    """Point Postgres URLs at psycopg 3, the driver we actually install.

    Hosted Postgres hands out `postgres://` or `postgresql://`, both of which
    SQLAlchemy resolves to psycopg2. Rewrite them rather than making whoever
    pastes the connection string remember the `+psycopg` suffix.
    """
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def configure(url: str | None = None) -> None:
    """(Re)build the engine and session factory.

    Called once at import time with RENT_DIVISION_DB or the default file next
    to the repo, and again by the test-suite to point at a scratch database.
    """
    global engine, SessionLocal
    url = normalize_url(url or os.environ.get("RENT_DIVISION_DB", DEFAULT_URL))
    is_sqlite = url.startswith("sqlite")
    engine = create_engine(
        url,
        connect_args={"check_same_thread": False} if is_sqlite else {},
        # Serverless Postgres drops idle connections when it scales to zero;
        # check a pooled connection is alive before handing it to a request.
        **({} if is_sqlite else {"pool_pre_ping": True, "pool_recycle": 300}),
    )
    if is_sqlite:
        @event.listens_for(engine, "connect")
        def _enable_foreign_keys(dbapi_conn, _record):
            dbapi_conn.execute("PRAGMA foreign_keys=ON")

    SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db() -> None:
    from app import models  # noqa: F401  registers the tables on Base

    Base.metadata.create_all(engine)


def get_db():
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()


configure()
