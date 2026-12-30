import json
from datetime import date, timedelta

import httpx
import pytest
from conftest import complaint, investigation, recall

from faultline.db import as_of
from faultline.detectors import active_clusters
from faultline.ingest import load
from faultline.investigator import Claim, Evidence, investigate, render
from faultline.llm import ChatModel
from faultline.search import Hit

DAY = date(2024, 6, 1)
STORY = "My 2020 Acme Roadster stalled on the highway. Dealer mentioned campaign 24V001000."
GOOD = {"claim": "It stalls at speed", "source": "C1", "quote": "stalled on the highway"}
CASE = {
    "claims": [GOOD],
    "same_failure": ["C1", "C3", "C99", "R1"],
    "against": "Only complaint C1 and C2 agree",
    "summary": "Stalling",
    "recall_chance": 60,
    "verdict": "escalate",
}


def call(name, **arguments):
    return {"id": "1", "function": {"name": name, "arguments": json.dumps(arguments)}}


def run(conn, snapshot, *replies, later=(), **options):
    """Investigate with a model that gives `replies` in order. Returns the case and transcripts."""
    rows = [complaint(i, DAY - timedelta(days=10 * i)) for i in (1, 2, 3)]
    for row in rows:
        row[19] = STORY
    old = recall(1, date(2023, 1, 5))
    load(conn, snapshot(rows, [old, *later], [investigation("PE1", date(2023, 1, 1))]))
    sent, queue = [], list(replies)

    def respond(request):
        sent.append(json.loads(request.content))
        reply = queue.pop(0)
        message = {"content": reply} if isinstance(reply, str) else {"tool_calls": [reply]}
        usage = {"prompt_tokens": 100, "completion_tokens": 10}
        return httpx.Response(200, json={"choices": [{"message": message}], "usage": usage})

    client = httpx.Client(transport=httpx.MockTransport(respond), base_url="http://model/v1")
    with as_of(conn, DAY) as cur:
        (cluster,) = active_clusters(cur, DAY)
        case = investigate(cur, ChatModel(client), cluster, DAY, **options)
    assert not queue
    return case, sent


def test_searches_then_writes_a_cited_case(conn, snapshot):
    claim = {"claim": "An old recall", "source": "R1", "quote": "engine may stall"}
    case, sent = run(
        conn,
        snapshot,
        call("search", kind="recall", query="stalling"),
        call("finish", **{**CASE, "claims": [GOOD, claim]}),
    )
    assert case.claims == [
        Claim("It stalls at speed", "complaint", "1", "stalled on the highway"),
        Claim("An old recall", "recall", "24V001000", "engine may stall"),
    ]
    assert (case.verdict, case.chance, case.rejected) == ("escalate", 60, [])
    assert (case.searches, case.calls) == ([("recall", "stalling")], 2)
    assert (case.tokens_in, case.tokens_out) == (200, 20)
    assert case.same_failure == ["1", "3"]
    assert case.against == "Only complaint 1 and complaint 2 agree"
    text = render(case)
    assert "# ACME ROADSTER: ENGINE" in text and "recall 24V001000" in text


def test_model_never_sees_the_vehicle_dates_or_record_numbers(conn, snapshot):
    _, sent = run(
        conn, snapshot, call("search", kind="recall", query="stall"), call("finish", **CASE)
    )
    text = json.dumps(sent).lower()
    assert "stalled on the highway" in text
    for hidden in ("acme", "roadster", "2020", "2023", "2024", "24v001"):
        assert hidden not in text


def test_future_records_are_not_found(conn, snapshot):
    later = recall(2, DAY + timedelta(days=30), campaign="24V009000")
    later[19] = "A stalling engine, announced later"
    _, sent = run(
        conn,
        snapshot,
        call("search", kind="recall", query="stalling engine"),
        call("finish", **CASE),
        later=[later],
    )
    assert "announced later" not in json.dumps(sent)


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"quote": "caught fire on the highway"}, "is not in C1"),
        ({"source": "C99"}, "not a record you were shown"),
        ({"quote": "stalled"}, "shorter than"),
        ({"claim": ""}, "no text"),
        ({"claim": "Several drivers report stalling"}, "is one record"),
        ({"claim": "Complaints describe stalling"}, "is one record"),
        ({"claim": "Same as R7"}, "R7 is not a record you were shown"),
    ],
)
def test_a_bad_claim_gets_one_revision_then_is_dropped(conn, snapshot, change, problem):
    bad = call("finish", **{**CASE, "claims": [GOOD, {**GOOD, **change}]})
    case, sent = run(conn, snapshot, bad, bad)
    assert problem in sent[1]["messages"][-1]["content"]
    assert [c.record for c in case.claims] == ["1"]
    assert len(case.rejected) == 1
    fixed, _ = run(conn, snapshot, bad, call("finish", **CASE))
    assert fixed.rejected == []


@pytest.mark.parametrize(
    "change",
    [{"claims": []}, {"verdict": "maybe"}, {"recall_chance": "high"}],
)
def test_no_verdict_without_a_usable_case(conn, snapshot, change):
    bad = call("finish", **{**CASE, **change})
    case, _ = run(conn, snapshot, bad, bad)
    assert (case.verdict, case.chance) == (None, None)
    assert "did not submit" in render(case)


def test_a_made_up_reference_in_the_summary_is_removed(conn, snapshot):
    bad = call("finish", **{**CASE, "against": "R7 covers it"})
    case, sent = run(conn, snapshot, bad, bad)
    assert "R7 is not a record" in sent[1]["messages"][-1]["content"]
    assert (case.verdict, case.against) == ("escalate", "")


def test_search_budget_and_rambling_are_bounded(conn, snapshot):
    look = call("search", kind="complaint", query="stall")
    case, sent = run(conn, snapshot, look, look, "Hmm.", "Hmm.", max_searches=1)
    assert len(case.searches) == 1
    assert "No searches left" in sent[2]["messages"][-1]["content"]
    assert case.verdict is None


def test_single_prompt_has_no_search_tool(conn, snapshot):
    _, sent = run(conn, snapshot, call("finish", **CASE), max_searches=0)
    assert [t["function"]["name"] for t in sent[0]["tools"]] == ["finish"]


def test_short_model_names_are_not_hidden_as_words():
    evidence = Evidence(DAY, "LEXUS", "IS")
    shown = evidence.show([Hit("complaint", "1", DAY, "The Lexus IS is stalling. It is unsafe", 0)])
    assert shown == "C1 (0 days ago): The [vehicle] is stalling. It is unsafe"


def test_a_record_keeps_its_first_reference():
    evidence, hit = Evidence(DAY, "ACME", "ROADSTER"), Hit("recall", "24V001000", DAY, "Stalls", 0)
    assert evidence.show([hit]).startswith("R1 (0 days ago)")
    assert evidence.show([hit]) == "R1: shown above"
