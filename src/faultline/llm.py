"""One client for any OpenAI-compatible chat server, with a call log, a budget and retries.

The default is a local Ollama, which is free. Any other server needs a budget before it is used.
"""

import json
import os
import time
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from statistics import median, quantiles
from threading import Lock

import httpx

URL = "http://localhost:11434/v1"
MODEL = "huggingface.co/unsloth/gemma-4-E4B-it-GGUF:Q4_K_M"
ATTEMPTS = 3
LONGEST_WAIT = 30  # seconds
CHARS_PER_TOKEN = 3  # low on purpose, so that estimates come out high


class BudgetExceeded(RuntimeError):
    """The next call could go over the limit, so it was not made."""


class BudgetMissing(ValueError):
    """A server that may charge money was set up without a limit."""


class Budget:
    """Tokens and dollars for one run. Prices are dollars per million tokens."""

    def __init__(
        self,
        max_tokens: int | None = None,
        max_usd: float | None = None,
        price_in: float | None = None,
        price_out: float | None = None,
    ) -> None:
        if max_usd is not None and (price_in is None or price_out is None):
            raise BudgetMissing("a dollar budget needs LLM_PRICE_IN and LLM_PRICE_OUT")
        self.max_tokens, self.max_usd = max_tokens, max_usd
        self.price_in, self.price_out = price_in, price_out
        self.tokens, self.usd = 0, 0.0
        self._lock = Lock()

    @classmethod
    def from_env(cls) -> "Budget":
        def number(name: str) -> float | None:
            return float(os.environ[name]) if os.environ.get(name) else None

        return cls(
            number("LLM_BUDGET_TOKENS"),
            number("LLM_BUDGET_USD"),
            number("LLM_PRICE_IN"),
            number("LLM_PRICE_OUT"),
        )

    @property
    def limited(self) -> bool:
        return self.max_tokens is not None or self.max_usd is not None

    def cost(self, tokens_in: int, tokens_out: int) -> float | None:
        if self.price_in is None or self.price_out is None:
            return None
        return (tokens_in * self.price_in + tokens_out * self.price_out) / 1e6

    def reserve(self, tokens_in: int, tokens_out: int) -> None:
        """Set aside a call's largest likely use, so parallel calls cannot overshoot together."""
        with self._lock:
            tokens = self.tokens + tokens_in + tokens_out
            usd = self.usd + (self.cost(tokens_in, tokens_out) or 0)
            if self.max_tokens is not None and tokens > self.max_tokens:
                raise BudgetExceeded(f"token budget of {self.max_tokens:,.0f} reached")
            if self.max_usd is not None and usd > self.max_usd:
                raise BudgetExceeded(f"budget of ${self.max_usd:.2f} reached")
            self.tokens, self.usd = tokens, usd

    def settle(self, reserved: tuple[int, int], used: tuple[int, int]) -> None:
        """Replace a reservation with what the call really used."""
        with self._lock:
            self.tokens += sum(used) - sum(reserved)
            self.usd += (self.cost(*used) or 0) - (self.cost(*reserved) or 0)


class ChatModel:
    def __init__(
        self,
        client: httpx.Client | None = None,
        purpose: str = "",
        budget: Budget | None = None,
        log: Path | None = None,
    ) -> None:
        key = os.environ.get("LLM_API_KEY")
        self.client = client or httpx.Client(
            base_url=os.environ.get("LLM_URL") or URL,
            headers={"Authorization": f"Bearer {key}"} if key else {},
            timeout=300,
        )
        self.name = os.environ.get("LLM_MODEL") or MODEL
        self.purpose = purpose
        self.budget = budget or Budget.from_env()
        self.log = log or (Path(p) if (p := os.environ.get("LLM_LOG")) else None)
        self._lock = Lock()
        local = self.client.base_url.host in ("localhost", "127.0.0.1", "::1")
        if client is None and not local and not self.budget.limited:
            raise BudgetMissing(
                "this server may charge you. Set LLM_BUDGET_TOKENS, "
                "or LLM_BUDGET_USD with LLM_PRICE_IN and LLM_PRICE_OUT"
            )

    def chat(self, messages: list[dict], max_tokens: int, tools: list[dict] | None = None) -> dict:
        """Send a conversation and return the raw response. Retries when the server is busy."""
        body = {
            "model": self.name,
            "messages": messages,
            "temperature": 0,
            "max_tokens": max_tokens,
            "reasoning_effort": "none",
        }
        if tools:
            body["tools"] = tools
        for attempt in range(1, ATTEMPTS + 1):
            try:
                return self._send(body, attempt)
            except httpx.HTTPStatusError as error:
                status = error.response.status_code
                if attempt == ATTEMPTS or (status != 429 and status < 500):
                    raise
                time.sleep(_wait(error.response, attempt))
            except httpx.TransportError:
                if attempt == ATTEMPTS:
                    raise
                time.sleep(2 ** (attempt - 1))
        raise AssertionError("unreachable")

    def _send(self, body: dict, attempt: int) -> dict:
        text = json.dumps([body["messages"], body.get("tools")])
        reserved = (len(text) // CHARS_PER_TOKEN + 1, body["max_tokens"])
        self.budget.reserve(*reserved)
        used = reserved  # a dropped connection may still be billed, so it counts in full
        error, start = None, time.monotonic()
        try:
            response = self.client.post("chat/completions", json=body)
            if response.is_error:
                used = (0, 0)
            response.raise_for_status()
            answer = response.json()
            if usage := answer.get("usage"):
                used = (usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0))
            return answer
        except httpx.HTTPStatusError as e:
            error = f"HTTP {e.response.status_code}"
            raise
        except Exception as e:
            error = type(e).__name__
            raise
        finally:
            self.budget.settle(reserved, used)
            self._record(attempt, time.monotonic() - start, used, error)

    def _record(self, attempt: int, seconds: float, used: tuple[int, int], error: str | None):
        """One line per attempt. Prompts and answers are left out: complaints can hold names."""
        if self.log is None:
            return
        row = {
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
            "purpose": self.purpose,
            "model": self.name,
            "attempt": attempt,
            "seconds": round(seconds, 2),
            "tokens_in": used[0],
            "tokens_out": used[1],
            "usd": self.budget.cost(*used),
            "error": error,
        }
        with self._lock:
            self.log.parent.mkdir(parents=True, exist_ok=True)
            with self.log.open("a") as f:
                f.write(json.dumps(row) + "\n")


def _wait(response: httpx.Response, attempt: int) -> float:
    asked = response.headers.get("retry-after", "")
    return min(float(asked) if asked.isdigit() else 2 ** (attempt - 1), LONGEST_WAIT)


def usage(lines: Iterable[str]) -> str:
    """Summarize a call log as a table, one row for each purpose and model."""
    groups: dict[tuple[str, str], list[dict]] = {}
    for line in lines:
        row = json.loads(line)
        groups.setdefault((row["purpose"], row["model"]), []).append(row)
    table = [
        "| Purpose | Model | Calls | Failed | Tokens read | Written | Median s | 95% in | Cost |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for (purpose, model), rows in sorted(groups.items()):
        times = [r["seconds"] for r in rows if not r["error"]] or [0.0]
        slow = quantiles(times, n=20)[-1] if len(times) > 1 else times[0]
        costs = [r["usd"] for r in rows if r["usd"] is not None]
        cells = (
            purpose or "other",
            model,
            f"{len(rows):,}",
            f"{sum(r['error'] is not None for r in rows):,}",
            f"{sum(r['tokens_in'] for r in rows):,}",
            f"{sum(r['tokens_out'] for r in rows):,}",
            f"{median(times):.1f}",
            f"{slow:.1f}",
            f"${sum(costs):.4f}" if costs else "not set",
        )
        table.append(f"| {' | '.join(cells)} |")
    return "\n".join(table)
