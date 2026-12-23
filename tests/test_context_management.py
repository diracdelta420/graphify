"""Model-aware context management for local OpenAI-compatible backends.

Context window, completion ceiling, safety margin and the system prompt are one
budget: packing, request admission and the output cap all derive from it. The
target configuration is a 16384-context GPT-OSS-20B with an 8192-token
generation ceiling (reasoning and answer share it).
"""
from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

from graphify import llm


def _doc(tmp_path: Path, name: str = "doc.md", text: str = "# Doc\n\nSome `code` here.\n") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def _install_openai(monkeypatch, captured: dict, content: str | None = None):
    class FakeOpenAI:
        def __init__(self, *_, **__):
            self.chat = self
            self.completions = self

        def create(self, **kwargs):
            captured.update(kwargs)
            message = types.SimpleNamespace(
                content=content
                or '{"nodes":[{"id":"n","label":"N","source_file":"doc.md"}],'
                   '"edges":[],"hyperedges":[]}'
            )
            choice = types.SimpleNamespace(message=message, finish_reason="stop")
            usage = types.SimpleNamespace(prompt_tokens=10, completion_tokens=5)
            return types.SimpleNamespace(choices=[choice], usage=usage)

        def post(self, *_, **__):
            raise AssertionError("ollama native path not expected")

    module = types.ModuleType("openai")
    module.OpenAI = FakeOpenAI
    module.APIStatusError = Exception
    monkeypatch.setitem(sys.modules, "openai", module)


# ── context and completion budgets ──────────────────────────────────────────

def test_context_window_resolution(monkeypatch):
    monkeypatch.delenv("GRAPHIFY_CONTEXT_WINDOW", raising=False)
    assert llm._resolve_context_window("openai") is None
    monkeypatch.setenv("GRAPHIFY_CONTEXT_WINDOW", "16384")
    assert llm._resolve_context_window("openai") == 16384
    monkeypatch.setenv("GRAPHIFY_CONTEXT_WINDOW", "nope")
    assert llm._resolve_context_window("openai") is None


def test_backend_config_can_declare_the_context_window(monkeypatch):
    monkeypatch.delenv("GRAPHIFY_CONTEXT_WINDOW", raising=False)
    monkeypatch.setitem(
        llm.BACKENDS, "openai", {**llm.BACKENDS["openai"], "context_window": 32768},
    )
    assert llm._resolve_context_window("openai") == 32768


def test_gpt_oss_20b_16k_context_with_8k_generation(monkeypatch):
    monkeypatch.setenv("GRAPHIFY_CONTEXT_WINDOW", "16384")
    monkeypatch.setenv("GRAPHIFY_MAX_OUTPUT_TOKENS", "8192")
    monkeypatch.setenv("GRAPHIFY_CONTEXT_SAFETY_MARGIN", "2000")

    budget = llm._request_input_budget("openai", "gpt-oss-20b-MXFP4-c16k")

    system = llm._estimate_prompt_tokens(llm._extraction_system())
    assert budget == 16384 - 8192 - 2000 - system
    assert 0 < budget < 16384


def test_impossible_context_configuration_is_refused(monkeypatch):
    monkeypatch.setenv("GRAPHIFY_CONTEXT_WINDOW", "2000")
    monkeypatch.setenv("GRAPHIFY_MAX_OUTPUT_TOKENS", "8192")
    with pytest.raises(ValueError, match="cannot hold"):
        llm._request_input_budget("openai")


def test_packing_respects_the_context_derived_budget(tmp_path, monkeypatch):
    monkeypatch.setenv("GRAPHIFY_CONTEXT_WINDOW", "16384")
    monkeypatch.setenv("GRAPHIFY_MAX_OUTPUT_TOKENS", "8192")
    monkeypatch.setattr(llm, "_estimate_file_tokens", lambda _unit: 1000)
    monkeypatch.setattr(llm, "_estimate_output_tokens", lambda _unit: 1)
    files = [_doc(tmp_path, f"f{i}.md") for i in range(10)]
    packed: list[int] = []

    def fake_extract(chunk, *_, **__):
        packed.append(len(chunk))
        return {"nodes": [], "edges": [], "hyperedges": [],
                "input_tokens": 0, "output_tokens": 0, "model": "m",
                "finish_reason": "stop"}

    monkeypatch.setattr(llm, "extract_files_direct", fake_extract)
    llm.extract_corpus_parallel(
        files, backend="openai", root=tmp_path, token_budget=60_000,
        max_concurrency=1,
    )

    budget = llm._request_input_budget("openai")
    expected = budget // 1000
    assert packed == [expected] * (10 // expected) + ([10 % expected] if 10 % expected else [])


# ── reasoning effort and concurrency ────────────────────────────────────────

def test_reasoning_effort_precedence(monkeypatch):
    monkeypatch.delenv("GRAPHIFY_REASONING_EFFORT", raising=False)
    monkeypatch.delenv("GRAPHIFY_REASONING_EFFORT_OPENAI", raising=False)
    assert llm._resolve_reasoning_effort("openai", "m", "low") == "low"
    monkeypatch.setenv("GRAPHIFY_REASONING_EFFORT", "high")
    assert llm._resolve_reasoning_effort("openai", "m", "low") == "high"
    monkeypatch.setenv("GRAPHIFY_REASONING_EFFORT_OPENAI", "minimal")
    assert llm._resolve_reasoning_effort("openai", "m", "low") == "minimal"
    monkeypatch.setenv("GRAPHIFY_REASONING_EFFORT_OPENAI", "bogus")
    # An invalid per-backend value is ignored; the global value still applies.
    assert llm._resolve_reasoning_effort("openai", "m", "low") == "high"
    monkeypatch.setenv("GRAPHIFY_REASONING_EFFORT", "none")
    assert llm._resolve_reasoning_effort("openai", "m", "low") is None


def test_semantic_concurrency_is_configurable_with_safe_defaults(monkeypatch):
    monkeypatch.delenv("GRAPHIFY_SEMANTIC_CONCURRENCY", raising=False)
    assert llm._resolve_semantic_concurrency("openai", 4) == 4
    assert llm._resolve_semantic_concurrency("ollama", 4) == 1
    monkeypatch.setenv("GRAPHIFY_SEMANTIC_CONCURRENCY", "2")
    assert llm._resolve_semantic_concurrency("openai", 8) == 2


# ── request admission and completion metrics ───────────────────────────────

def test_output_is_capped_by_the_remaining_budget(tmp_path, monkeypatch):
    captured: dict = {}
    _install_openai(monkeypatch, captured)
    doc = _doc(tmp_path)
    budget = llm._RunBudget(max_tokens=1000)
    budget.charge({"input_tokens": 500, "output_tokens": 400, "finish_reason": "stop"})

    llm._extract_with_adaptive_retry(
        [doc], "openai", "k", "m", tmp_path, 3, budget=budget,
    )

    assert captured["max_completion_tokens"] <= 100


def test_admission_refuses_a_prompt_that_cannot_fit(tmp_path, monkeypatch):
    calls: list = []
    monkeypatch.setattr(
        llm, "extract_files_direct",
        lambda *a, **k: calls.append(1) or {},
    )
    doc = _doc(tmp_path)
    budget = llm._RunBudget(max_tokens=1)

    result = llm._extract_with_adaptive_retry(
        [doc], "openai", "k", "m", tmp_path, 3, budget=budget,
    )

    assert calls == []
    assert result["_budget_exhausted"]


def test_budget_records_finish_reasons():
    budget = llm._RunBudget()
    budget.charge({"input_tokens": 1, "output_tokens": 2, "finish_reason": "length"})
    budget.charge({"input_tokens": 1, "output_tokens": 2, "finish_reason": "hollow"})
    snapshot = budget.snapshot()
    assert snapshot["finish_reasons"] == {"length": 1, "hollow": 1}
    assert snapshot["used"]["requests"] == 2
