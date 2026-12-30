from datetime import date

import pytest
from conftest import complaint

from faultline.components import normalize
from faultline.ingest import CITES_RECALL, load


def test_load_drops_personal_fields_and_non_vehicles(conn, snapshot):
    rows = [complaint(1, date(2023, 1, 1)), complaint(2, date(2023, 1, 1), kind="T")]
    report = load(conn, snapshot(rows))
    assert report["complaints"]["loaded"] == 1
    stored = str(conn.execute("SELECT c::text FROM raw.complaints c").fetchall())
    assert "SECRET" not in stored


def test_loading_twice_does_not_duplicate(conn, snapshot):
    folder = snapshot([complaint(1, date(2023, 1, 1))])
    load(conn, folder)
    load(conn, folder)
    assert conn.execute("SELECT count(*) FROM raw.complaints").fetchone() == (1,)


def test_make_filter(conn, snapshot):
    rows = [complaint(1, date(2023, 1, 1)), complaint(2, date(2023, 1, 1), make="OTHER")]
    load(conn, snapshot(rows), ["acme"])
    assert conn.execute("SELECT make FROM raw.complaints").fetchall() == [("ACME",)]


def test_changed_layout_fails_and_keeps_old_data(conn, snapshot):
    load(conn, snapshot([complaint(1, date(2023, 1, 1))]))
    with pytest.raises(ValueError, match="layout"):
        load(conn, snapshot([["only", "three", "fields"]]))
    assert conn.execute("SELECT count(*) FROM raw.complaints").fetchone() == (1,)


@pytest.mark.parametrize(
    ("published", "system"),
    [
        ("SERVICE BRAKES, HYDRAULIC:FOUNDATION COMPONENTS", "SERVICE BRAKES"),
        ("Service Brakes", "SERVICE BRAKES"),
        ("FUEL/PROPULSION SYSTEM", "FUEL SYSTEM"),
        ("FUEL SYSTEM, GASOLINE:DELIVERY", "FUEL SYSTEM"),
    ],
)
def test_vocabularies_meet(published, system):
    assert normalize(published) == system


@pytest.mark.parametrize(
    ("narrative", "cites"),
    [
        ("TAKATA RECALL. STILL WAITING FOR PARTS", True),
        ("RECEIVED NOTIFICATION OF NHTSA CAMPAIGN NUMBER: 16V384000", True),
        ("BRAKES FAILED. THIS SHOULD BE A RECALL", False),
    ],
)
def test_complaints_about_known_recalls_are_marked(narrative, cites):
    assert bool(CITES_RECALL.search(narrative)) is cites
