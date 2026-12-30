"""One small client for any OpenAI-compatible chat server. The default is a local Ollama."""

import os

import httpx

URL = "http://localhost:11434/v1"
MODEL = "huggingface.co/unsloth/gemma-4-E4B-it-GGUF:Q4_K_M"


class ChatModel:
    def __init__(self, client: httpx.Client | None = None) -> None:
        key = os.environ.get("LLM_API_KEY")
        self.client = client or httpx.Client(
            base_url=os.environ.get("LLM_URL", URL),
            headers={"Authorization": f"Bearer {key}"} if key else {},
            timeout=300,
        )
        self.name = os.environ.get("LLM_MODEL", MODEL)

    def chat(self, messages: list[dict], max_tokens: int, tools: list[dict] | None = None) -> dict:
        """Send a conversation and return the raw response."""
        body = {
            "model": self.name,
            "messages": messages,
            "temperature": 0,
            "max_tokens": max_tokens,
            "reasoning_effort": "none",
        }
        if tools:
            body["tools"] = tools
        response = self.client.post("chat/completions", json=body)
        response.raise_for_status()
        return response.json()
