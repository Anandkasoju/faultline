import json
import re
from datetime import date, timedelta

from conftest import complaint, recall

from faultline.dashboard import build, name, render, tidy
from faultline.detectors import Cluster
from faultline.ingest import load
from faultline.replay import Alert, load_outcomes

DAY = date(2023, 12, 1)
END = date(2024, 12, 31)


def test_shows_the_evidence_and_the_outcome(conn, snapshot):
    rows = [complaint(i, DAY - timedelta(days=d)) for i, d in enumerate((2, 5, 40, 400, -20))]
    rows[0][19] = "Stalled </script><script>alert(1)</script>"
    load(conn, snapshot(rows, [recall(1, date(2024, 1, 10))]))
    cluster = Cluster("ACME", "ROADSTER", "ENGINE", frozenset({2020}), 3, 1)
    late = Alert(END - timedelta(days=9), cluster)
    outcomes = load_outcomes(conn, date(2023, 1, 1), END, 365)
    data = build(conn, [Alert(DAY, cluster), late], outcomes, END, 365)

    (week,) = data["weeks"]  # the late alert has not had a full year yet
    (entry,) = week["alerts"]
    assert entry["vehicle"] == "Acme Roadster"
    assert entry["recall"]["after"] == 40
    assert [q["id"] for q in entry["quotes"]] == ["0", "1", "2"]
    assert (sum(entry["months"]), entry["months"][23], entry["months"][24]) == (5, 2, 1)

    page = render(data)
    packed = re.search(r'id="data">(.*?)</script>', page, re.DOTALL)[1]
    assert json.loads(packed) == data


def test_text_cleanup():
    assert tidy("it\u00e2\u20ac\u2122s   stuck", 50) == "it\u2019s stuck"
    assert tidy("one two three", 9) == "one two\u2026"
    assert (
        tidy("call (555) 010-0199 or a@b.com in 2022", 50) == "call [removed] or [removed] in 2022"
    )
    assert name("BMW X5 COMPETITION") == "BMW X5 Competition"
