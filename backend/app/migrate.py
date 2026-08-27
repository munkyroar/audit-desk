"""Tiny idempotent schema patcher.

`Base.metadata.create_all()` creates *new* tables but never ALTERs existing
ones, so when we add columns to a model that already has rows in a dev SQLite
file, those columns are missing until the DB is dropped. Rather than force a
reseed on every schema tweak, this runs cheap `ALTER TABLE ... ADD COLUMN`
statements for the new columns (SQLite ignores/we skip ones that already exist).

Safe to run on every startup: it inspects the live schema first and only adds
what's missing. New tables are handled by create_all() as usual.
"""
from sqlalchemy import inspect, text


# table -> {column: SQL type/definition} for columns added after initial release.
_ADDITIONS = {
    "objectives": {
        "scope": "VARCHAR DEFAULT 'project'",
        "start_date": "DATE",
        "due_date": "DATE",
        "progress_pct": "FLOAT DEFAULT 0",
        "flagged": "BOOLEAN DEFAULT 0",
        "flag_reason": "VARCHAR",
        "flagged_at": "DATETIME",
    },
    "proposals": {
        "proposal_objectives": "JSON",
    },
    "users": {
        "failed_login_attempts": "INTEGER DEFAULT 0",
        "locked_until": "DATETIME",
    },
}


def run_light_migrations(engine):
    insp = inspect(engine)
    existing_tables = set(insp.get_table_names())
    with engine.begin() as conn:
        for table, cols in _ADDITIONS.items():
            if table not in existing_tables:
                continue  # create_all() will build it fresh with all columns
            have = {c["name"] for c in insp.get_columns(table)}
            for col, ddl in cols.items():
                if col in have:
                    continue
                conn.execute(text(f'ALTER TABLE {table} ADD COLUMN {col} {ddl}'))
