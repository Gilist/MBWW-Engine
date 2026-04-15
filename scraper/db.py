"""
Database connection pool for the MBWW scraper.
Uses a ThreadedConnectionPool so the pool can be safely shared across threads
(Vercel cron workers, background tasks, etc.).

Required env var:
  DATABASE_URL  — PostgreSQL DSN, e.g.
                  postgresql://user:password@host:5432/dbname
"""

import logging
import os
from contextlib import contextmanager
from typing import Generator

import psycopg2
from psycopg2 import pool

logger = logging.getLogger(__name__)

_pool: pool.ThreadedConnectionPool | None = None


def _create_pool() -> pool.ThreadedConnectionPool:
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        raise EnvironmentError(
            "DATABASE_URL environment variable is not set. "
            "Set it to your Supabase connection string."
        )
    max_conn = int(os.getenv("DB_POOL_MAX", "5"))
    logger.debug("Creating DB pool (max_conn=%d)", max_conn)
    return pool.ThreadedConnectionPool(minconn=1, maxconn=max_conn, dsn=dsn)


def get_pool() -> pool.ThreadedConnectionPool:
    global _pool
    if _pool is None or _pool.closed:
        _pool = _create_pool()
    return _pool


@contextmanager
def get_db() -> Generator[psycopg2.extensions.connection, None, None]:
    """
    Context manager that checks out a connection from the pool,
    commits on clean exit, rolls back on exception, and always
    returns the connection to the pool.

    Usage:
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute(...)
    """
    conn = None
    p = get_pool()
    try:
        conn = p.getconn()
        yield conn
        conn.commit()
    except Exception:
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass
        raise
    finally:
        if conn:
            p.putconn(conn)
