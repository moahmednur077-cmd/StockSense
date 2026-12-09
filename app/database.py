"""SQLite engine/session setup.

Concurrency model
-----------------
SQLite allows a single writer at a time. Every state-changing request calls
``begin_write(db)`` first, which issues ``BEGIN IMMEDIATE``. That takes the
database write lock up front, so concurrent write requests run one after
another (waiting up to ``busy_timeout``) instead of racing between a "check
available stock" read and the following update. Reads run without the lock
(WAL mode lets them proceed while a write is in progress).

To get this behaviour we switch the sqlite3 driver to autocommit mode
(``isolation_level = None``) so it never opens transactions on its own, and
we open them explicitly.
"""
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import DATABASE_URL


def make_engine(url: str = DATABASE_URL):
    engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})

    @event.listens_for(engine, "connect")
    def _on_connect(dbapi_conn, _record):
        dbapi_conn.isolation_level = None  # we manage BEGIN/COMMIT ourselves
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA busy_timeout=30000")
        cur.close()

    return engine


engine = make_engine()
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def begin_write(db: Session) -> None:
    """Start a write transaction holding SQLite's write lock."""
    db.execute(text("BEGIN IMMEDIATE"))


def get_db():
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
