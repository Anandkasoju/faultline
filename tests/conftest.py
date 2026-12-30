import os
import uuid
import zipfile
from datetime import date

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from faultline.db import init_schema


@pytest.fixture
def conn():
    """A throwaway database, so tests never touch loaded data."""
    server = os.environ.get("TEST_DATABASE_URL")
    if not server:
        pytest.fail("set TEST_DATABASE_URL to a Postgres server the tests may create databases on")
    name = f"faultline_test_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(server, autocommit=True) as admin:
        admin.execute(f"CREATE DATABASE {name}")
        try:
            with psycopg.connect(make_conninfo(server, dbname=name)) as c:
                init_schema(c)
                yield c
        finally:
            admin.execute(f"DROP DATABASE {name} WITH (FORCE)")


def _stamp(day):
    return day.strftime("%Y%m%d") if day else ""


def complaint(odi, received, component="ENGINE", make="ACME", model="ROADSTER", year=2020,
              added=None, kind="V"):  # fmt: skip
    f = [""] * 51
    f[0], f[1], f[3], f[4], f[5] = str(odi), str(odi), make, model, str(year)
    f[6], f[8], f[9], f[10], f[11] = "N", "Y", "1", "0", component
    f[12], f[14] = "SECRET CITY", "SECRETVIN01"
    f[15], f[16] = _stamp(added or received), _stamp(received)
    f[19], f[45], f[50] = "Engine stalled", kind, "SECRET OPERATOR"
    return f


def recall(record, received, component="ENGINE:STALL", make="ACME", model="ROADSTER", year=2020,
           campaign="24V001000"):  # fmt: skip
    f = [""] * 24
    f[0], f[1], f[2], f[3], f[4] = str(record), campaign, make, model, str(year)
    f[6], f[10], f[11] = component, "V", "1000"
    f[15], f[16], f[19] = _stamp(received), _stamp(received), "Engine may stall"
    return f


def investigation(action, opened, closed=None):
    return [action, "ACME", "ROADSTER", "2020", "ENGINE", "ACME CO", _stamp(opened),
            _stamp(closed), "24V001000" if closed else "",
            "Stalling", "It led to a recall"]  # fmt: skip


@pytest.fixture
def snapshot(tmp_path):
    def write(complaints, recalls=None, investigations=None):
        data = {
            "complaints": complaints,
            "recalls": recalls or [recall(1, date(2024, 1, 10))],
            "investigations": investigations or [investigation("PE1", date(2023, 1, 1))],
        }
        for kind, rows in data.items():
            (tmp_path / kind).mkdir(exist_ok=True)
            with zipfile.ZipFile(tmp_path / kind / "f.zip", "w") as z:
                z.writestr("f.txt", "\r\n".join("\t".join(r) for r in rows) + "\r\n")
        return tmp_path

    return write
