"""LLM narration providers for the Deviation Intelligence layer.

The deterministic checker decides every result; providers only rephrase
what was computed. ``get_provider`` picks from environment configuration
and always falls back to the deterministic narrator, which cannot
hallucinate because it emits the computed text unchanged. Selection or
runtime failures are recorded via ``env.set_llm_error`` so the UI can
show why narration is deterministic — never a silent swap.
"""

from __future__ import annotations

import json
import os
from typing import Any, Protocol

from dpr_trace.env import load_env, set_llm_error

_NARRATION_SYSTEM_PROMPT = (
    "You narrate already-computed validation results for a "
    "DPR appraisal officer. Rephrase the deterministic draft "
    "into concise officer prose. Rules: (1) keep every number, "
    "chainage, table reference and finding ID identical to the "
    "draft — never drop, alter or re-aggregate them; (2) if you "
    "mention a subset of findings, always keep the total "
    "alongside it; (3) never invent a number the draft does not "
    "contain — the verifier rejects any claim not in the evidence."
)


def _chat(
    client: Any, model: str, messages: list[dict[str, str]]
) -> str | None:
    try:
        completion = client.chat.completions.create(
            model=model,
            temperature=0.0,
            max_tokens=800,
            timeout=45,
            messages=messages,
        )
        return completion.choices[0].message.content
    except Exception:
        return None


def _openai_compatible_narrate(
    client: Any, model: str, task: str, context: dict[str, Any]
) -> str | None:
    return _chat(
        client,
        model,
        [
            {"role": "system", "content": _NARRATION_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    "Authoritative draft (preserve every figure "
                    "verbatim):\n"
                    + str(context.get("deterministic_text"))
                    + "\n\nContext JSON:\n"
                    + json.dumps(
                        {"task": task, "context": context}, default=str
                    )
                ),
            },
        ],
    )


class LLMProvider(Protocol):
    name: str
    model: str

    def narrate(self, task: str, context: dict[str, Any]) -> str | None:
        """Return narration text, or None on failure (caller falls back)."""
        ...

    def complete(self, prompt: str) -> str | None:
        """Answer one grounded prompt, or None on failure.

        Used by ``llm.narrator`` surfaces that build their own prompt;
        output still goes through the evidence verifier before display.
        """
        ...


class DeterministicProvider:
    """Template narrator — always available, emits computed text verbatim."""

    name = "deterministic"
    model = "templates"

    def narrate(self, task: str, context: dict[str, Any]) -> str | None:
        return context.get("deterministic_text")

    def complete(self, prompt: str) -> str | None:
        return None  # no generative capability — callers use templates


class OpenAIProvider:
    """OpenAI chat narrator. Key comes from the environment, never code."""

    name = "openai"

    def __init__(self) -> None:
        import openai  # noqa: PLC0415

        key = os.environ.get("OPENAI_API_KEY")
        if not key:
            raise ValueError("OPENAI_API_KEY missing")
        self._client = openai.OpenAI(api_key=key, max_retries=0)
        self.model = os.environ.get("LLM_MODEL", "gpt-4o-mini")

    def narrate(self, task: str, context: dict[str, Any]) -> str | None:
        return _openai_compatible_narrate(self._client, self.model, task, context)

    def complete(self, prompt: str) -> str | None:
        return _chat(
            self._client,
            self.model,
            [
                {"role": "system", "content": _NARRATION_SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
        )


class GeminiProvider:
    """Gemini narrator via Google's OpenAI-compatible endpoint.

    Key comes from ``GEMINI_API_KEY`` in the environment, never code.
    """

    name = "gemini"
    DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"

    def __init__(self) -> None:
        import openai  # noqa: PLC0415

        key = os.environ.get("GEMINI_API_KEY")
        if not key:
            raise ValueError("GEMINI_API_KEY missing")
        self._client = openai.OpenAI(
            api_key=key,
            base_url=os.environ.get("GEMINI_BASE_URL", self.DEFAULT_BASE_URL),
            max_retries=0,
        )
        self.model = os.environ.get(
            "LLM_MODEL",
            os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        )

    def narrate(self, task: str, context: dict[str, Any]) -> str | None:
        return _openai_compatible_narrate(self._client, self.model, task, context)

    def complete(self, prompt: str) -> str | None:
        return _chat(
            self._client,
            self.model,
            [
                {"role": "system", "content": _NARRATION_SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
        )


class OllamaProvider:
    """Local Ollama narrator — same interface, optional."""

    name = "ollama"

    def __init__(self) -> None:
        self.host = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
        self.model = os.environ.get("OLLAMA_MODEL", "llama3.1")

    def _generate(self, prompt: str) -> str | None:
        try:
            import requests  # noqa: PLC0415

            response = requests.post(
                f"{self.host}/api/generate",
                json={
                    "model": self.model,
                    "prompt": prompt,
                    "stream": False,
                    "options": {"temperature": 0.0},
                },
                timeout=30,
            )
            response.raise_for_status()
            return response.json().get("response")
        except Exception:
            return None

    def narrate(self, task: str, context: dict[str, Any]) -> str | None:
        return self._generate(
            "Narrate these DPR validation results for an officer. Keep "
            "every number, chainage, table reference and finding ID "
            "identical.\n\n"
            + json.dumps({"task": task, "context": context}, default=str)
        )

    def complete(self, prompt: str) -> str | None:
        return self._generate(_NARRATION_SYSTEM_PROMPT + "\n\n" + prompt)


def _fallback(reason: str) -> tuple[LLMProvider, str]:
    provider = DeterministicProvider()
    set_llm_error(reason)
    return provider, f"Deterministic narration — {reason}"


def get_provider() -> tuple[LLMProvider, str]:
    """Pick the narration provider from env; always have a working fallback.

    Returns (provider, badge). The badge is shown in the UI so the officer
    knows who wrote the narration and that it was verified. This function
    never raises: any init failure falls back to the deterministic narrator
    and records the reason via ``env.set_llm_error``.
    """
    load_env()
    set_llm_error("")
    choice = os.environ.get("LLM_PROVIDER", "").casefold()
    if not choice or choice == "auto":
        # Auto-select when a key is present; deterministic otherwise.
        if os.environ.get("GEMINI_API_KEY"):
            choice = "gemini"
        elif os.environ.get("OPENAI_API_KEY"):
            choice = "openai"
        else:
            choice = "deterministic"
    if choice == "openai":
        if not os.environ.get("OPENAI_API_KEY"):
            return _fallback("OPENAI_API_KEY missing")
        try:
            provider = OpenAIProvider()
            return provider, f"LLM narration, verified against evidence · {provider.name} {provider.model}"
        except Exception as exc:
            return _fallback(f"OpenAI provider failed to initialise ({exc})")
    if choice == "gemini":
        if not os.environ.get("GEMINI_API_KEY"):
            return _fallback("GEMINI_API_KEY missing")
        try:
            provider = GeminiProvider()
            return provider, f"LLM narration, verified against evidence · {provider.name} {provider.model}"
        except Exception as exc:
            return _fallback(f"Gemini provider failed to initialise ({exc})")
    if choice == "ollama":
        try:
            provider = OllamaProvider()
            return provider, f"LLM narration, verified against evidence · {provider.name} {provider.model}"
        except Exception as exc:
            return _fallback(f"Ollama provider failed to initialise ({exc})")
    provider = DeterministicProvider()
    if choice != "deterministic":
        return _fallback("requested provider unavailable; drafts blocked rather than guessed")
    return provider, (
        "Deterministic narration — no LLM key configured. "
        "Set LLM_PROVIDER=gemini + GEMINI_API_KEY, or LLM_PROVIDER=openai + "
        "OPENAI_API_KEY, to enable LLM narration."
    )
