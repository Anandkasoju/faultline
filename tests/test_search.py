from datetime import date

import pytest
from conftest import complaint, investigation, recall

from faultline.db import as_of
from faultline.ingest import load
from faultline.search import search
from faultline.search_check import Case, cases, cited_campaign, rank, summary, symptoms

DAY = date(2024, 6, 1)


def recall_about(record, text, known, campaign, **kwargs):
    row = recall(record, known, campaign=campaign, **kwargs)
    row[19] = text
    return row


RECALLS = [
    recall_about(1, "The steering wheel may lock", date(2024, 1, 5), "24V001000"),
    recall_about(2, "The engine may stall while driving", date(2024, 1, 4), "24V002000"),
    recall_about(3, "Stalling on hills. Stalling at speed", date(2024, 9, 1), "24V003000"),
    recall_about(4, "The engine may stall", date(2024, 1, 3), "24V004000", model="SEDAN"),
    recall_about(5, "The engine may stall", date(2024, 1, 2), "24V005000", year=2015),
]


def find(conn, query, kind="recall", day=DAY, year=2020):
    with as_of(conn, day) as cur:
        return [h.id for h in search(cur, kind, query, "acme", "roadster", year)]


def test_matches_word_stems_for_the_right_vehicle_year_and_day(conn, snapshot):
    load(conn, snapshot([complaint(1, date(2024, 1, 1))], RECALLS))
    assert find(conn, "it stalled") == ["24V002000"]
    assert find(conn, "it stalled", year=None) == ["24V005000", "24V002000"]
    assert set(find(conn, "it stalled", day=date(2024, 12, 1))) == {"24V002000", "24V003000"}
    assert find(conn, "zebra") == find(conn, "the") == find(conn, "") == []


def test_later_records_do_not_change_an_earlier_ranking(conn, snapshot):
    def scores():
        with as_of(conn, DAY) as cur:
            return search(cur, "recall", "engine stall steering", "ACME", "ROADSTER", 2020)

    later = [
        recall_about(10 + i, "engine stall", date(2024, 9, 1), f"24V1{i:02}000") for i in range(9)
    ]
    load(conn, snapshot([complaint(1, date(2024, 1, 1))], RECALLS))
    before = scores()
    load(conn, snapshot([complaint(1, date(2024, 1, 1))], RECALLS + later))
    assert scores() == before != []


def test_open_investigation_hides_its_summary(conn, snapshot):
    case = investigation("PE1", date(2024, 1, 1), date(2024, 9, 1))
    load(conn, snapshot([complaint(1, date(2024, 1, 1))], RECALLS, [case]))
    assert find(conn, "engine", "investigation") == ["PE1"]
    assert find(conn, "led to a recall", "investigation") == []
    assert find(conn, "led to a recall", "investigation", date(2024, 10, 1)) == ["PE1"]


def test_complaints_are_searchable(conn, snapshot):
    load(conn, snapshot([complaint(i, date(2024, 1, i)) for i in (1, 2)], RECALLS))
    assert find(conn, "stalling", "complaint") == ["2", "1"]


@pytest.mark.parametrize(
    ("text", "campaign"),
    [
        ("NHTSA Campaign Number: 24V002000 (Engine)", "24V002000"),
        ("recall 24v-002 again, 24V002000", "24V002000"),
        ("24V002000 and 24V001000", None),
        ("no number", None),
    ],
)
def test_cited_campaign(text, campaign):
    assert cited_campaign(text) == campaign


def test_cases_hide_the_answer(conn, snapshot):
    row = complaint(1, DAY)
    symptom = (
        "The engine stalled at speed on the highway and the car would not start again for an hour."
    )
    row[19] = f"Received a recall notice, campaign number 24V002000. {symptom}"
    load(conn, snapshot([row], RECALLS))
    (case,) = cases(conn, date(2024, 1, 1), date(2025, 1, 1))
    assert (
        (case.symptoms, case.campaign)
        == (symptom, "24V002000")
        == (symptoms(row[19]), case.campaign)
    )
    assert rank(conn, case) == 1
    assert rank(conn, Case(**{**case.__dict__, "symptoms": "zebra"})) is None


def test_summary():
    assert summary([1, 2, None, 10]) == {"first": 0.25, "top 5": 0.5, "mrr": 0.4}
