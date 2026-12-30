from datetime import date, timedelta

import psycopg
import pytest
from conftest import complaint, investigation, recall

from faultline.db import as_of
from faultline.ingest import load

DAY = date(2023, 6, 1)


def test_no_later_record_is_visible(conn, snapshot):
    days = [DAY + timedelta(days=d) for d in (-1, 0, 1, 400)]
    load(conn, snapshot(
        [complaint(i, d - timedelta(days=1)) for i, d in enumerate(days)],  # public next day
        [recall(i, d) for i, d in enumerate(days)],
        [investigation(f"PE{i}", d) for i, d in enumerate(days)],
    ))  # fmt: skip
    with as_of(conn, DAY) as cur:
        for table in ("complaints", "recalls", "investigations"):
            assert cur.execute(f"SELECT count(*) FROM asof.{table}").fetchone() == (2,)


def test_late_publication_counts_from_the_day_it_was_added(conn, snapshot):
    load(conn, snapshot([complaint(1, DAY, added=DAY + timedelta(days=30))]))
    with as_of(conn, DAY + timedelta(days=30)) as cur:
        assert cur.execute("SELECT count(*) FROM asof.complaints").fetchone() == (0,)
    with as_of(conn, DAY + timedelta(days=31)) as cur:
        assert cur.execute("SELECT count(*) FROM asof.complaints").fetchone() == (1,)


def test_investigation_result_is_hidden_until_it_closes(conn, snapshot):
    closed = DAY + timedelta(days=100)
    load(conn, snapshot([complaint(1, DAY)], None, [investigation("PE1", DAY, closed)]))
    query = "SELECT closed_date, campaign, subject, summary FROM asof.investigations"
    with as_of(conn, closed - timedelta(days=1)) as cur:
        assert cur.execute(query).fetchone() == (None, None, None, None)
    with as_of(conn, closed) as cur:
        assert cur.execute(query).fetchone()[1] == "24V001000"


def test_open_case_does_not_reveal_how_many_recalls_follow(conn, snapshot):
    closed = DAY + timedelta(days=100)
    rows = [investigation("PE1", DAY, closed) for _ in range(2)]
    rows[1][8] = "24V002000"
    load(conn, snapshot([complaint(1, DAY)], None, rows))
    query = "SELECT count(*) FROM asof.investigations"
    with as_of(conn, DAY) as cur:
        assert cur.execute(query).fetchone() == (1,)
    with as_of(conn, closed) as cur:
        assert cur.execute(query).fetchone() == (2,)


def test_reader_cannot_reach_raw_tables(conn):
    with pytest.raises(psycopg.errors.InsufficientPrivilege), as_of(conn, DAY) as cur:
        cur.execute("SELECT * FROM raw.recalls")


def test_forgetting_the_date_is_an_error(conn):
    with pytest.raises(psycopg.errors.UndefinedObject):
        conn.execute("SELECT * FROM asof.complaints")


def test_the_date_does_not_outlive_the_block(conn):
    with as_of(conn, DAY) as cur:
        cur.execute("SELECT 1")
    assert conn.execute("SELECT current_user = session_user").fetchone() == (True,)
    # Postgres leaves the setting empty after use, so the view still refuses to answer.
    with pytest.raises(psycopg.Error):
        conn.execute("SELECT * FROM asof.complaints").fetchall()
