"""G06/G08: campaign budgets bound requests, tokens, retries and wall-clock.

One budget object is shared by every chunk and retry, so a single misbehaving
chunk cannot overspend the campaign. Exhaustion never raises: the affected
files are marked partial and stay unstamped for the next run.
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from graphify import llm


def _result(input_tokens: int = 10, output_tokens: int = 5) -> dict:
    return {
        "nodes": [{"id": "n", "label": "n", "source_file": "f.md"}],
        "edges": [], "hyperedges": [],
        "input_tokens": input_tokens, "output_tokens": output_tokens,
        "model": "m", "finish_reason": "stop",
    }


def test_request_budget_stops_after_the_limit():
    budget = llm._RunBudget(max_requests=2)
    assert budget.charge(_result()) is None
    assert budget.charge(_result()) == "request budget exhausted (2)"
    assert budget.check() == "request budget exhausted (2)"


def test_token_budget_counts_input_and_output():
    budget = llm._RunBudget(max_tokens=100)
    assert budget.charge(_result(60, 30)) is None
    assert budget.charge(_result(input_tokens=5, output_tokens=5)) == "token budget exhausted (100)"
    assert budget.snapshot()["used"]["tokens"] == 100


def test_retry_token_budget_only_counts_retries():
    budget = llm._RunBudget(max_retry_tokens=50)
    assert budget.charge(_result(100, 100), retry=False) is None
    assert budget.charge(_result(20, 40), retry=True) == "retry token budget exhausted (50)"
    assert budget.snapshot()["used"]["tokens"] == 260
    assert budget.snapshot()["used"]["retry_tokens"] == 60


def test_duration_budget_uses_the_clock(monkeypatch):
    now = {"t": 100.0}
    monkeypatch.setattr(llm.time, "monotonic", lambda: now["t"])
    budget = llm._RunBudget(max_seconds=10)
    now["t"] = 109.0
    assert budget.check() is None
    now["t"] = 110.0
    assert budget.check() == "duration budget exhausted (10s)"


def test_budget_env_is_parsed_and_validated(monkeypatch, capsys):
    monkeypatch.setenv("GRAPHIFY_MAX_REQUESTS", "3")
    monkeypatch.setenv("GRAPHIFY_MAX_TOKENS", "1000")
    monkeypatch.setenv("GRAPHIFY_MAX_RETRY_TOKENS", "200")
    monkeypatch.setenv("GRAPHIFY_MAX_DURATION", "12.5")
    budget = llm._resolve_run_budget()
    assert budget.snapshot()["limits"] == {
        "max_requests": 3, "max_tokens": 1000,
        "max_retry_tokens": 200, "max_seconds": 12.5,
    }
    monkeypatch.setenv("GRAPHIFY_MAX_REQUESTS", "nope")
    assert llm._resolve_run_budget().max_requests is None
    assert "ignoring it" in capsys.readouterr().err


def test_adaptive_retry_does_not_retry_past_the_budget(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "_HOLLOW_BACKOFF_S", (0.0, 0.0))
    files = [tmp_path / f"f{i}.md" for i in range(2)]
    for f in files:
        f.write_text("hello", encoding="utf-8")
    calls: list[int] = []
    budget = llm._RunBudget(max_requests=1)

    def fake_extract(chunk, *_, budget=None, budget_retry=False, **__):
        calls.append(len(chunk))
        hollow = {"nodes": [], "edges": [], "hyperedges": [],
                  "input_tokens": 10, "output_tokens": 0,
                  "model": "m", "finish_reason": "hollow"}
        if budget is not None:
            budget.charge(hollow, retry=budget_retry)
        return hollow

    with patch("graphify.llm.extract_files_direct", side_effect=fake_extract):
        result = llm._extract_with_adaptive_retry(
            files, backend="ollama", api_key="ollama", model="m",
            root=tmp_path, max_depth=3, budget=budget,
        )

    assert calls == [2], f"no retry may start after the budget is spent: {calls}"
    assert sorted(Path(p).name for p in result["_partial_files"]) == ["f0.md", "f1.md"]


def test_exhausted_budget_dispatches_nothing(tmp_path):
    files = [tmp_path / "f.md"]
    files[0].write_text("hello", encoding="utf-8")
    budget = llm._RunBudget(max_requests=0)

    result = llm._extract_with_adaptive_retry(
        files, backend="ollama", api_key="ollama", model="m",
        root=tmp_path, max_depth=3, budget=budget,
    )

    assert result["_budget_exhausted"]
    assert result["_partial_files"]


def test_corpus_budget_is_shared_across_chunks(tmp_path):
    files = [tmp_path / f"f{i}.md" for i in range(3)]
    for f in files:
        f.write_text("hello", encoding="utf-8")
    calls: list[str] = []

    def fake_backend(user_message, *_, **__):
        calls.append(user_message)
        return {**_result(60, 40), "source_file": None}

    budget = llm._RunBudget(max_tokens=150)
    with patch("graphify.llm._call_openai_compat", side_effect=fake_backend):
        merged = llm.extract_corpus_parallel(
            files, backend="openai", api_key="k", model="m", root=tmp_path,
            token_budget=None, chunk_size=1, max_concurrency=1, budget=budget,
        )

    assert len(calls) == 2, "the third chunk must short-circuit on the shared budget"
    snapshot = merged["_budget"]
    assert snapshot["used"]["requests"] == 2
    assert snapshot["exhausted"] == "token budget exhausted (150)"
    assert merged["_partial_files"], "unsent files must be marked partial"


def test_budget_exhausted_direct_call_marks_every_file_partial(tmp_path):
    files = [tmp_path / "a.md", tmp_path / "b.md"]
    for f in files:
        f.write_text("hello", encoding="utf-8")
    budget = llm._RunBudget(max_requests=0)

    result = llm.extract_files_direct(
        files, backend="ollama", api_key="ollama", model="m",
        root=tmp_path, budget=budget,
    )

    assert result["_budget_exhausted"] == "request budget exhausted (0)"
    assert sorted(Path(p).name for p in result["_partial_files"]) == ["a.md", "b.md"]


def test_retry_classifications_are_reported(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "_HOLLOW_BACKOFF_S", (0.0, 0.0))
    files = [tmp_path / "f.md"]
    files[0].write_text("hello", encoding="utf-8")
    calls = {"n": 0}

    def fake_extract(chunk, *_, **__):
        calls["n"] += 1
        if calls["n"] == 1:
            return {"nodes": [], "edges": [], "hyperedges": [],
                    "input_tokens": 10, "output_tokens": 0,
                    "model": "m", "finish_reason": "hollow"}
        return _result()

    with patch("graphify.llm.extract_files_direct", side_effect=fake_extract):
        result = llm._extract_with_adaptive_retry(
            files, backend="ollama", api_key="ollama", model="m",
            root=tmp_path, max_depth=3,
        )

    assert result["_retry_classifications"]["hollow_retry"] == 1
