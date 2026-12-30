import json
from datetime import date, timedelta

import httpx
import pytest
from conftest import complaint, recall

from faultline.detectors import Cluster
from faultline.ingest import load
from faultline.judge import (
    MAX_COMPLAINTS,
    Case,
    Judge,
    agreement,
    alert_case,
    judge_alerts,
    labelled_cases,
    prompt,
)
from faultline.llm import ChatModel
from faultline.replay import Alert, load_outcomes

KEY = ("ACME", "ROADSTER", "ENGINE")
RECALLED = date(2024, 1, 10)


def fake(answer, asked=None):
    """A judge whose server always gives `answer`, or calls it with the prompt."""

    def respond(request):
        text = json.loads(request.content)["messages"][0]["content"]
        if asked is not None:
            asked.append(text)
        content = answer(text) if callable(answer) else answer
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    client = httpx.Client(transport=httpx.MockTransport(respond), base_url="http://model/v1")
    return Judge(ChatModel(client))


@pytest.mark.parametrize(("answer", "verdict"), [("Yes", True), (" no.\n", False)])
def test_reads_yes_and_no(answer, verdict):
    assert fake(answer).same_defect(Case(KEY, ["Stalls"], ["It stalled"])) is verdict


def test_refuses_an_unclear_answer():
    with pytest.raises(ValueError, match="expected Yes or No"):
        fake("Not sure").same_defect(Case(KEY, ["Stalls"], ["It stalled"]))


def test_any_recall_can_match_and_no_complaints_never_do():
    judge = fake(lambda text: "Yes" if "Recall:\nStalls" in text else "No")
    assert judge.same_defect(Case(KEY, ["Leaks", "Stalls"], ["It stalled"]))
    assert not judge.same_defect(Case(KEY, ["Stalls"], []))


def test_prompt_is_bounded():
    text = prompt(Case(KEY, [], [f"{i} " + "x" * 9000 for i in range(50)]), "Stalls")
    assert text.count("\n- ") == MAX_COMPLAINTS
    assert len(text) < 3000


def test_alert_case_uses_only_complaints_the_alert_could_see(conn, snapshot):
    day = date(2023, 12, 1)
    rows = [complaint(i, day - timedelta(days=d)) for i, d in enumerate((200, 30, 5, -5))]
    load(conn, snapshot(rows, [recall(1, RECALLED)]))
    case = alert_case(conn, KEY, day, ["24V001000"])
    assert case == Case(KEY, ["Engine may stall"], ["Engine stalled"] * 2)


def test_judges_only_matched_alerts_and_asks_once(conn, snapshot):
    day = date(2023, 12, 1)
    load(conn, snapshot([complaint(1, day - timedelta(days=5))], [recall(1, RECALLED)]))
    outcomes = load_outcomes(conn, date(2023, 1, 1), date(2024, 12, 1), 365)
    hit = Alert(day, Cluster(*KEY, frozenset({2020}), 3, 0))
    miss = Alert(day, Cluster("ACME", "SEDAN", "ENGINE", frozenset({2020}), 3, 0))
    asked, cache = [], {}
    judge = fake("Yes", asked)
    assert judge_alerts(conn, judge, [hit, miss], outcomes, 365, cache) == 1
    assert judge_alerts(conn, judge, [hit], outcomes, 365, cache) == 1
    assert len(asked) == 1


@pytest.mark.parametrize(
    "text",
    [
        "alert_day,make,model,component,campaign,same_defect,complaints\n"
        "2023-12-01,ACME,ROADSTER,ENGINE,24V001000,1,1 2\n",
        "detector,alert_day,make,model,component,campaigns,same_defect\n"
        "count,2023-12-01,ACME,ROADSTER,ENGINE,24V001000,1\n",
    ],
)
def test_reads_both_label_formats(conn, snapshot, tmp_path, text):
    rows = [complaint(i, date(2023, 11, 20)) for i in (1, 2)]
    load(conn, snapshot(rows, [recall(1, RECALLED)]))
    path = tmp_path / "labels.csv"
    path.write_text(text)
    expected = Case(KEY, ["Engine may stall"], ["Engine stalled"] * 2)
    assert list(labelled_cases(conn, path)) == [(expected, True)]


def test_agreement():
    perfect = agreement([(True, True), (False, False)])
    assert perfect == {"agree": 1, "kappa": 1, "precision": 1, "recall": 1}
    assert agreement([(True, True), (True, False), (False, True), (False, False)])["kappa"] == 0
