"""LLM integration tests — providers, verifier, narrator surfaces.

No test calls a real API: provider calls are mocked or avoided entirely.
The point proven here is the wiring — selection, fallback, the mandatory
verifier gate and that citations come from retrieved evidence, never
from generated text.
"""

from __future__ import annotations

import os
import sys
import unittest
import unittest.mock
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]


class _FakeProvider:
    """Stand-in narrator — same interface, no network."""

    def __init__(self, text: str = "ok") -> None:
        self.name = "fake"
        self.model = "fake-0"
        self._text = text
        self.prompts: list[str] = []

    def complete(self, prompt: str) -> str | None:
        self.prompts.append(prompt)
        return self._text


class _RaisingProvider(_FakeProvider):
    def complete(self, prompt: str) -> str | None:
        raise RuntimeError("simulated provider failure")


def _env(**overrides: str):
    """Patch LLM env vars without touching the rest of the environment."""
    keys = ("LLM_PROVIDER", "GEMINI_API_KEY", "OPENAI_API_KEY", "OLLAMA_MODEL")
    patch = {key: "" for key in keys}
    patch.update(overrides)
    return unittest.mock.patch.dict(os.environ, patch)


class EnvConfigTest(unittest.TestCase):
    def test_env_example_exists_and_documents_llm(self) -> None:
        example = PROJECT_DIR / ".env.example"
        self.assertTrue(example.exists(), ".env.example must exist")
        text = example.read_text(encoding="utf-8")
        for key in ("LLM_PROVIDER", "GEMINI_API_KEY", "OPENAI_API_KEY",
                    "OLLAMA_MODEL", "DPR_TRACE_PROJECT"):
            self.assertIn(key, text)

    def test_env_is_gitignored(self) -> None:
        gitignore = (PROJECT_DIR / ".gitignore").read_text(encoding="utf-8")
        self.assertIn(".env", gitignore.split())
        self.assertFalse((PROJECT_DIR / ".env").is_symlink())

    def test_load_env_no_crash_without_dotenv(self) -> None:
        import dpr_trace.env as env_mod

        env_mod._loaded = False
        with unittest.mock.patch.dict(sys.modules, {"dotenv": None}):
            env_mod.load_env()  # ImportError path — must not raise
        env_mod._loaded = False
        env_mod.load_env()

    def test_llm_status_never_returns_key_material(self) -> None:
        from dpr_trace.env import llm_status

        status = llm_status()
        self.assertIsInstance(status["key_present"], bool)
        for value in status.values():
            if isinstance(value, str):
                self.assertNotRegex(
                    value, r"AIza[0-9A-Za-z_-]{10,}|sk-[0-9A-Za-z]{10,}"
                )

    def test_llm_status_deterministic_without_keys(self) -> None:
        import dpr_trace.env as env_mod
        from dpr_trace.env import llm_status

        env_mod.set_llm_error("")
        with _env():
            status = llm_status()
        self.assertEqual(status["mode"], "deterministic")
        self.assertTrue(status["error"], "reason must be shown, not hidden")


class ProviderSelectionTest(unittest.TestCase):
    def test_gemini_provider_init_with_fake_key_does_not_crash_on_init(
        self,
    ) -> None:
        from dpr_trace.llm.providers import GeminiProvider

        with _env(GEMINI_API_KEY="fake-key-for-init-only"):
            provider = GeminiProvider()  # builds a client; no API call
        self.assertEqual(provider.name, "gemini")
        self.assertTrue(provider.model)

    def test_gemini_init_raises_without_key(self) -> None:
        from dpr_trace.llm.providers import GeminiProvider

        with _env():
            with self.assertRaises(ValueError):
                GeminiProvider()

    def test_auto_selection_prefers_gemini_when_key_present(self) -> None:
        from dpr_trace.llm.providers import GeminiProvider, get_provider

        with _env(
            LLM_PROVIDER="", GEMINI_API_KEY="k1", OPENAI_API_KEY="k2"
        ):
            provider, badge = get_provider()
        self.assertIsInstance(provider, GeminiProvider)
        self.assertIn("gemini", badge)

    def test_auto_selection_falls_back_to_deterministic_when_no_key(
        self,
    ) -> None:
        from dpr_trace.llm.providers import (
            DeterministicProvider,
            get_provider,
        )

        with _env():
            provider, badge = get_provider()
        self.assertIsInstance(provider, DeterministicProvider)
        self.assertIn("Deterministic", badge)

    def test_fallback_to_deterministic_on_invalid_key(self) -> None:
        import dpr_trace.env as env_mod
        from dpr_trace.env import llm_status
        from dpr_trace.llm.providers import (
            DeterministicProvider,
            get_provider,
        )

        env_mod.set_llm_error("")
        with _env(LLM_PROVIDER="gemini", GEMINI_API_KEY="bad"):
            with unittest.mock.patch(
                "dpr_trace.llm.providers.GeminiProvider",
                side_effect=ValueError("init boom"),
            ):
                provider, badge = get_provider()
        self.assertIsInstance(provider, DeterministicProvider)
        self.assertIn("Deterministic", badge)
        self.assertTrue(llm_status()["error"], "fallback reason must surface")

    def test_get_provider_never_raises_on_unknown_choice(self) -> None:
        from dpr_trace.llm.providers import (
            DeterministicProvider,
            get_provider,
        )

        with _env(LLM_PROVIDER="nonexistent-llm"):
            provider, _ = get_provider()
        self.assertIsInstance(provider, DeterministicProvider)


class SanitizeTest(unittest.TestCase):
    """Sentence-level verifier: invented claims are stripped, verdict
    language replaced — the LLM can never inject a decision."""

    EVIDENCE = {
        "allowed_chainages": ["121+325", "136+305"],
        "allowed_finding_ids": ["F-01", "finding_ab12cd34"],
        "allowed_table_ids": ["Table 6-15", "6-9"],
        "allowed_counts": [11, 12, 133],
        "allowed_values": ["11", "12"],
    }

    def test_verifier_blocks_invented_chainage(self) -> None:
        from dpr_trace.llm.verifier import sanitize_narration

        result = sanitize_narration(
            "The worst cluster sits at 999+999. Counts look fine.",
            self.EVIDENCE,
        )
        self.assertFalse(result["passed"])
        self.assertTrue(
            any("999+999" in claim for claim in result["blocked_claims"])
        )
        self.assertNotIn("999+999", result["verified_text"])
        self.assertIn("Counts look fine.", result["verified_text"])

    def test_verifier_blocks_invented_finding_id(self) -> None:
        from dpr_trace.llm.verifier import sanitize_narration

        result = sanitize_narration(
            "See F-99 for the decisive detail.", self.EVIDENCE
        )
        self.assertFalse(result["passed"])
        self.assertNotIn("F-99", result["verified_text"])

    def test_verifier_blocks_verdict_language(self) -> None:
        from dpr_trace.llm.verifier import sanitize_narration

        result = sanitize_narration(
            "The governing is 121+325.", self.EVIDENCE
        )
        self.assertIn(
            "Officer to decide", result["verified_text"],
            "verdict sentence must be replaced by the officer sentinel",
        )
        self.assertFalse(result["passed"])

    def test_verifier_allows_valid_chainage_and_counts(self) -> None:
        from dpr_trace.llm.verifier import sanitize_narration

        result = sanitize_narration(
            "12 findings were recorded near 121+325.", self.EVIDENCE
        )
        self.assertTrue(result["passed"], result["blocked_claims"])
        self.assertIn("121+325", result["verified_text"])
        self.assertIn("Blocked claims: 0", result["verified_text"])

    def test_verifier_blocks_invented_count(self) -> None:
        from dpr_trace.llm.verifier import sanitize_narration

        result = sanitize_narration(
            "47 findings were recorded.", self.EVIDENCE
        )
        self.assertFalse(result["passed"])
        self.assertNotIn("47 findings", result["verified_text"])

    def test_verifier_footer_always_marks_gate(self) -> None:
        from dpr_trace.llm.verifier import sanitize_narration

        for text in ("12 findings recorded.", "999+999 is the site."):
            result = sanitize_narration(text, self.EVIDENCE)
            self.assertIn(
                "Verified against evidence", result["verified_text"]
            )


class NarratorTest(unittest.TestCase):
    def _analysis(self) -> dict:
        return {
            "brief": (
                "145 checks · 133 PASS · 12 findings · 0 not assessed. "
                "3 systemic pattern(s) cover 11 of 12 findings."
            ),
            "groups": [
                {
                    "key": "declared_count",
                    "label": "declared totals disagree with detail rows",
                    "count": 4,
                    "finding_ids": ["finding_ab12cd34"],
                    "fix_text": "Reconcile declared totals against detail rows",
                    "fix_preview": [],
                }
            ],
        }

    def test_narrator_never_changes_counts(self) -> None:
        from dpr_trace.llm.narrator import narrate_deviation_brief

        provider = _FakeProvider(
            "The run recorded 12 findings, of which 11 findings sit in "
            "systemic patterns."
        )
        result = narrate_deviation_brief(self._analysis(), provider=provider)
        self.assertTrue(result["used_llm"])
        self.assertIn("12", result["text"])
        self.assertIn("11", result["text"])
        self.assertEqual(result["blocked_claims"], [])

    def test_narrator_strips_fabricated_llm_claims(self) -> None:
        from dpr_trace.llm.narrator import narrate_deviation_brief

        provider = _FakeProvider(
            "There are 12 findings. Trouble starts at 999+999."
        )
        result = narrate_deviation_brief(self._analysis(), provider=provider)
        self.assertNotIn("999+999", result["text"])
        self.assertTrue(result["blocked_claims"])
        self.assertIn("12 findings", result["text"])

    def test_narrator_falls_back_on_provider_failure(self) -> None:
        from dpr_trace.llm.narrator import narrate_deviation_brief

        result = narrate_deviation_brief(
            self._analysis(), provider=_RaisingProvider()
        )
        self.assertFalse(result["used_llm"])
        self.assertEqual(result["text"], self._analysis()["brief"])
        self.assertIn("Deterministic", result["badge"])

    def test_narrator_deterministic_badge_is_honest(self) -> None:
        from dpr_trace.llm.narrator import narrate_deviation_brief
        from dpr_trace.llm.providers import DeterministicProvider

        result = narrate_deviation_brief(
            self._analysis(), provider=DeterministicProvider()
        )
        self.assertFalse(result["used_llm"])
        self.assertIn("Deterministic", result["badge"])
        self.assertIsNone(result["raw"])

    def test_copilot_returns_citations_from_evidence_not_llm(self) -> None:
        from dpr_trace.llm.narrator import answer_question

        chunks = [
            {
                "kind": "finding",
                "label": "Finding · Major · Record-Completeness",
                "text": "Declared total 11 vs 12 detail rows.",
                "finding_id": "finding_ab12cd34",
                "table_id": "table_x",
                "citations": [
                    {
                        "file": "report.pdf",
                        "page": 42,
                        "locator": "Table 6-15",
                        "value": "11",
                    }
                ],
            }
        ]
        provider = _FakeProvider(
            "The summary declares 11 while detail rows count 12."
        )
        result = answer_question(
            "What is the declared count conflict?",
            chunks,
            "deterministic fallback",
            provider=provider,
        )
        self.assertTrue(result["used_llm"])
        self.assertIn("11", result["text"])
        self.assertIn("12", result["text"])
        self.assertEqual(
            result["citations"], chunks[0]["citations"],
            "citations must come from retrieved chunks, not LLM text",
        )

    def test_copilot_empty_evidence_stays_deterministic(self) -> None:
        from dpr_trace.llm.narrator import answer_question

        result = answer_question(
            "anything",
            [],
            "Not in evidence — no cited record matches.",
            provider=_FakeProvider("Not in evidence — no cited record matches."),
        )
        self.assertIn("Not in evidence", result["text"])
        self.assertEqual(result["citations"], [])

    def test_fix_preview_never_picks_governing(self) -> None:
        from dpr_trace.llm.narrator import narrate_fix_preview

        group = {
            "key": "chainage_delta:5m",
            "label": "candidate chainage shifts of 5m",
            "count": 2,
            "finding_ids": ["finding_ab12cd34"],
            "fix_text": "Confirm the governing chainage",
            "example_summary": "121+325 vs 121+330",
            "fix_preview": [
                {
                    "Location": "row pair",
                    "Current": "121+325 vs 121+330",
                    "Proposed": "confirm governing — officer decides",
                    "After fix": "R-CH-01 PASS on re-run",
                }
            ],
        }
        provider = _FakeProvider(
            "Option A is 121+325 and option B is 121+330; the governing "
            "is 121+325."
        )
        result = narrate_fix_preview(group, provider=provider)
        self.assertIn("Officer to decide", result["text"])
        self.assertNotIn("governing is 121+325", result["text"])

    def test_narrator_cannot_touch_storage(self) -> None:
        """LLM output is never persisted — narrator imports no storage."""
        import inspect

        from dpr_trace.llm import narrator

        source = inspect.getsource(narrator)
        self.assertNotIn("storage", source)
        self.assertNotIn("save_validation", source)


if __name__ == "__main__":
    unittest.main()
