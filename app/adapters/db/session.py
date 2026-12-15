"""Database connection setup: the engine (connection pool) and the session factory."""

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker


def create_db_engine(database_url: str) -> Engine:
    """One engine per process. It keeps a pool of open connections and reuses them.

    pool_pre_ping: check a pooled connection before using it, so a database restart
    doesn't make the next request fail with "connection closed".
    connect_timeout: give up connecting after 3 s (PostgreSQL's own setting, passed to the
    driver). Without it, an unreachable database host can make a request (or the readiness
    check) hang for a long time instead of failing quickly.
    Creating the engine does not connect yet; the first query does.
    """
    return create_engine(
        database_url, pool_pre_ping=True, connect_args={"connect_timeout": 3}
    )


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """A factory for short-lived sessions (one per repository call / unit of work)."""
    return sessionmaker(bind=engine, expire_on_commit=False)
