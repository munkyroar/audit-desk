"""Database setup. SQLite by default (zero-config); set DATABASE_URL for PostgreSQL."""
import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_ROOT = os.path.join(os.path.dirname(BASE_DIR), "data")
DEFAULT_URL = f"sqlite:///{os.path.join(BASE_DIR, 'audit.db')}"
DATABASE_URL = os.environ.get("DATABASE_URL", DEFAULT_URL)

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
# pool_pre_ping: issue a cheap SELECT 1 before handing out a pooled connection
# and transparently reconnect if it's gone stale (e.g. Postgres or the Docker
# network dropped it while idle) instead of surfacing a confusing DB error on
# the next real query.
engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
