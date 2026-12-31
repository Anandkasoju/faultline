import json
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from faultline import llm
from faultline.llm import Budget, BudgetExceeded, ChatModel, usage

ASK = [{"role": "user", "content": "Is it broken?"}]
OK = {"choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": 10}}


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    waits = []
    monkeypatch.setattr(llm.time, "sleep", waits.append)
    return waits


def model(*replies, **kwargs):
    """A model whose server gives each reply once, then repeats the last."""
    queue = list(replies)

    def respond(request):
        reply = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(reply, Exception):
            raise reply
        return reply

    client = httpx.Client(transport=httpx.MockTransport(respond), base_url="http://model/v1")
    return ChatModel(client, **kwargs)


def ok():
    return httpx.Response(200, json=OK)


def test_retries_a_busy_server_and_logs_every_attempt(tmp_path, no_waiting):
    log = tmp_path / "logs" / "llm.jsonl"
    busy = httpx.Response(429, headers={"retry-after": "7"})
    chat = model(busy, httpx.ConnectError("down"), ok(), purpose="judge", log=log)
    assert chat.chat(ASK, 5) == OK
    assert no_waiting == [7, 2]
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    assert [r["error"] for r in rows] == ["HTTP 429", "ConnectError", None]
    assert (rows[-1]["tokens_in"], rows[-1]["tokens_out"]) == (100, 10)
    assert "broken" not in log.read_text()  # prompts stay out of the log


def test_gives_up_after_three_tries_but_not_on_a_bad_request(no_waiting):
    with pytest.raises(httpx.HTTPStatusError):
        model(httpx.Response(503)).chat(ASK, 5)
    assert len(no_waiting) == 2
    with pytest.raises(httpx.HTTPStatusError):
        model(httpx.Response(400)).chat(ASK, 5)
    assert len(no_waiting) == 2


def test_stops_before_a_call_that_could_pass_the_limit():
    chat = model(ok(), budget=Budget(max_tokens=300))
    chat.chat(ASK, 100)
    assert chat.budget.tokens == 110  # what was used, not what was set aside
    with pytest.raises(BudgetExceeded):
        chat.chat(ASK, 200)
    assert chat.budget.tokens == 110


def test_parallel_calls_cannot_pass_the_limit_together():
    budget = Budget(max_tokens=1000)

    def reserve(_):
        try:
            budget.reserve(100, 50)
            return 1
        except BudgetExceeded:
            return 0

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(reserve, range(50))) == 6


def test_dollar_budget():
    with pytest.raises(ValueError, match="LLM_PRICE_IN"):
        Budget(max_usd=1)
    budget = Budget(max_usd=1, price_in=2, price_out=10)
    assert budget.cost(100_000, 50_000) == pytest.approx(0.7)
    budget.reserve(100_000, 50_000)
    with pytest.raises(BudgetExceeded, match=r"\$1.00"):
        budget.reserve(100_000, 50_000)


def test_a_paid_server_needs_a_budget(monkeypatch):
    monkeypatch.setenv("LLM_URL", "https://api.example.com/v1")
    with pytest.raises(ValueError, match="may charge you"):
        ChatModel()
    monkeypatch.setenv("LLM_BUDGET_TOKENS", "1000")
    assert ChatModel().budget.max_tokens == 1000
    monkeypatch.delenv("LLM_BUDGET_TOKENS")
    monkeypatch.setenv("LLM_URL", "http://localhost:11434/v1")
    assert not ChatModel().budget.limited


def test_usage_table():
    row = {"purpose": "judge", "model": "m", "tokens_in": 1000, "tokens_out": 5, "error": None}
    lines = [json.dumps(row | {"seconds": s, "usd": 0.5}) for s in (1, 2, 3)]
    lines.append(json.dumps(row | {"seconds": 60, "usd": 0.0, "error": "HTTP 500"}))
    assert usage(lines).splitlines()[-1].startswith("| judge | m | 4 | 1 | 4,000 | 20 | 2.0 |")
    assert usage(lines).endswith("| $1.5000 |")
