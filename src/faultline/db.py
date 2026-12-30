"""Database access. `as_of` is the only way detectors reach data."""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from importlib.resources import files

import psycopg

DEFAULT_URL = "postgresql://faultline:faultline@localhost:5432/faultline"


def connect(url: str | None = None) -> psycopg.Connection:
    return psycopg.connect(url or os.environ.get("DATABASE_URL", DEFAULT_URL))


def init_schema(conn: psycopg.Connection) -> None:
    conn.execute(files("faultline").joinpath("schema.sql").read_text())
    conn.commit()


@contextmanager
def as_of(conn: psycopg.Connection, day: date) -> Iterator[psycopg.Cursor]:
    """A read-only cursor that sees the world as it was on `day`.

    It must own its transaction: SET LOCAL and READ ONLY end with it. Callers must not
    pass model-written SQL here, since SQL can change its own settings.
    """
    if conn.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
        raise RuntimeError("as_of() needs a connection with no open transaction")
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("SET TRANSACTION READ ONLY")
        cur.execute("SELECT set_config('faultline.as_of', %s, true)", (day.isoformat(),))
        cur.execute("SET LOCAL ROLE faultline_reader")
        yield cur
