"""LLM narration providers for the Deviation Intelligence layer.

The deterministic checker decides every result; providers only rephrase
what was computed. ``get_provider`` picks from environment configuration
and always falls back to the deterministic narrator, which cannot
hallucinate because it emits the computed text unchanged.
"""

from __future__ import annotations

import json
import os
from typing import Any, Protocol


class LLMProvider(Protocol):
    name: str
    model: str

    def narrate(self, task: str, context: dict[str, Any]) -> str | None:
        """Return narration text, or None on failure (caller falls back)."""
        ...


class DeterministicProvider:
    """Template narrator — always available, emits computed text verbatim."""

    name = "deterministic"
    model = "templates"

    def narrate(self, task: str, context: dict[str, Any]) -> str | None:
        return context.get("deterministic_text")


class OpenAIProvider:
    """OpenAI chat narrator. Key comes from the environment, never code."""

    name = "openai"

    def __init__(self) -> None:
        import openai  # noqa: PLC0415

        self._client = openai.OpenAI()
        self.model = os.environ.get("LLM_MODEL", "gpt-4o-mini")

    def narrate(self, task: str, context: dict[str, Any]) -> str | None:
        try:
            completion = self._client.chat.completions.create(
                model=self.model,
                temperature=0.0,
                max_tokens=800,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You narrate already-computed validation results for a "
                            "DPR appraisal officer. Rephrase the deterministic draft "
                            "into concise officer prose. You must keep every number, "
                            "chainage, table reference and finding ID identical — "
                            "the verifier rejects any claim not in the evidence."
                        ),
                    },
                    {
                        "role": "user",
                        "content": json.dumps(
                            {"task": task, "context": context}, default=str
                        ),
                    },
                ],
            )
            return completion.choices[0].message.content
        except Exception:
            return None


class OllamaProvider:
    """Local Ollama narrator — same interface, optional."""

    name = "ollama"

    def __init__(self) -> None:
        self.host = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
        self.model = os.environ.get("OLLAMA_MODEL", "llama3.1")

    def narrate(self, task: str, context: dict[str, Any]) -> str | None:
        try:
            import requests  # noqa: PLC0415

            response = requests.post(
                f"{self.host}/api/generate",
                json={
                    "model": self.model,
                    "prompt": (
                        "Narrate these DPR validation results for an officer. Keep "
                        "every number, chainage, table reference and finding ID "
                        "identical.\n\n"
                        + json.dumps({"task": task, "context": context}, default=str)
                    ),
                    "stream": False,
                },
                timeout=30,
            )
            response.raise_for_status()
            return response.json().get("response")
        except Exception:
            return None


def get_provider() -> tuple[LLMProvider, str]:
    """Pick the narration provider from env; always have a working fallback.

    Returns (provider, badge). The badge is shown in the UI so the officer
    knows who wrote the narration and that it was verified.
    """
    choice = os.environ.get("LLM_PROVIDER", "deterministic").casefold()
    if choice == "openai" and os.environ.get("OPENAI_API_KEY"):
        try:
            provider = OpenAIProvider()
            return provider, f"LLM narration, verified against evidence · {provider.name} {provider.model}"
        except Exception:
            return (
                DeterministicProvider(),
                "Deterministic narration — OpenAI provider failed to initialise",
            )
    if choice == "ollama":
        try:
            provider = OllamaProvider()
            return provider, f"LLM narration, verified against evidence · {provider.name} {provider.model}"
        except Exception:
            pass
    provider = DeterministicProvider()
    if choice != "deterministic":
        return provider, (
            "Deterministic narration — requested provider unavailable; "
            "drafts blocked rather than guessed"
        )
    return provider, (
        "Deterministic narration — no LLM key configured. "
        "Set LLM_PROVIDER=openai + OPENAI_API_KEY to enable LLM narration."
    )
