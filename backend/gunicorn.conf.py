"""gunicorn config -- only exists to fix one specific interaction between
--preload and SQLAlchemy.

--preload imports app/main.py ONCE in the gunicorn master process before
forking workers, so schema setup (Base.metadata.create_all + the light
migration in app/main.py) happens exactly once instead of racing across
workers on first boot (see the comment in ../Dockerfile). That's correct and
worth keeping.

The catch: app/database.py creates the SQLAlchemy `engine` (and its
connection pool) at import time too -- which now happens in the master,
before the fork. Every forked worker inherits a copy of the master's
already-open Postgres connection(s). psycopg2/libpq connections are NOT
fork-safe: once two OS processes read/write the same inherited socket, the
wire protocol gets corrupted and queries start failing with garbled errors
like "PGRES_TUPLES_OK and no message from the libpq" -- randomly, on
whichever request happens to land on a worker holding a corrupted
connection.

post_fork runs in each worker immediately after it forks, before it serves
any request. Disposing the (inherited) pool here throws away the copied
connections without touching the DB; the next query in that worker opens a
brand new, worker-owned connection instead of reusing the master's.
"""


def post_fork(server, worker):
    from app.database import engine
    engine.dispose()
