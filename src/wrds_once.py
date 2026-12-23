"""
Log in to WRDS once, and never a second time in the same run.

Every login attempt sends a two-factor (Duo) request, and a few in a row can lock
the account. `wrds.Connection` tries again by itself when a login fails, and
SQLAlchemy logs in again when a connection is lost. Here both raise an error
instead. If the login fails, find out why before running the pull again.

Use `db = connection(WRDS_USERNAME)` wherever data are needed. Every call returns the
same connection, which closes when Python exits. Do not call `db.close()`.

Set WRDS_OFFLINE=1 to forbid logins, for example to rebuild from data already pulled:
`WRDS_OFFLINE=1 doit`.
"""

import atexit
import os

import psycopg2
import sqlalchemy as sa
import wrds
from wrds import sql as wrds_sql

_attempts = []
_connections = []


def _login(username):
    """Open the connection. Any second call in the same run fails."""
    if _attempts:
        raise RuntimeError(
            "The WRDS login failed or the connection was lost. Not logging in again, "
            "because each attempt sends a Duo request."
        )
    _attempts.append(1)
    print("Logging in to WRDS once. Approve the Duo request.", flush=True)
    # The password comes from ~/.pgpass. No connect_timeout: after a timeout, libpq may
    # try another address of the same host. No Kerberos: it would be one more attempt.
    return psycopg2.connect(
        host=wrds_sql.WRDS_POSTGRES_HOST,
        port=wrds_sql.WRDS_POSTGRES_PORT,
        dbname=wrds_sql.WRDS_POSTGRES_DB,
        user=username,
        gssencmode="disable",
        keepalives_idle=30,
        **wrds_sql.WRDS_CONNECT_ARGS,
    )


def connection(username):
    """The one WRDS connection of this run, as a `wrds.Connection`."""
    if _connections:
        return _connections[0]
    if os.environ.get("WRDS_OFFLINE", "").lower() in ("1", "true", "yes"):
        raise RuntimeError("WRDS_OFFLINE is set, so this pull will not log in to WRDS.")
    if not username:
        raise ValueError("Set WRDS_USERNAME in .env")
    db = wrds.Connection(autoconnect=False, wrds_username=username)
    db.engine = sa.create_engine(
        "postgresql://",
        creator=lambda: _login(username),
        isolation_level="AUTOCOMMIT",
        poolclass=sa.pool.StaticPool,
    )
    db.connection = db.engine.connect()
    db.load_library_list()
    _connections.append(db)
    atexit.register(db.close)
    return db
