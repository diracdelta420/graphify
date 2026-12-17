"""G05/G06: backend capability detection and verified token budgeting.

JSON-constrained generation is a capability, not an assumption: it is requested
where declared, and a single rejected request disables it for the process
instead of failing every chunk. Budget knobs are read, validated and actually
applied to packing/context sizing.
"""
from __future__ import annotations

import sys
import types

import pytest

from graphify import llm


class _Rejected(Exception):
    status_code = 400


def _response(content: str = '{"nodes":[{"id":"n"}],"edges":[],"hyperedges":[]}'):
    message = types.SimpleNamespace(content=content)
    choice = types.SimpleNamespace(message=message, finish_reason="stop")
    usage = types.SimpleNamespace(prompt_tokens=3, completion_tokens=2)
    return types.SimpleNamespace(choices=[choice], usage=usage)


def _install(monkeypatch, create, post=None):
    calls = {"create": [], "post": []}

    class FakeOpenAI:
        def __init__(self, *_, **__):
            self.chat = self
            self.completions = self

        def create(self, **kwargs):
            calls["create"].append(kwargs)
            return create(kwargs)

        def post(self, path, *, body, **__):
            calls["post"].append((path, body))
            assert post is not None
            return post(body)

    module = types.ModuleType("openai")
    module.OpenAI = FakeOpenAI
    module.APIStatusError = _Rejected
    monkeypatch.setitem(sys.modules, "openai", module)
    return calls


@pytest.fixture(autouse=True)
def _fresh_rejection_memory(monkeypatch):
    monkeypatch.setattr(llm, "_JSON_MODE_REJECTED", set())
    monkeypatch.delenv("GRAPHIFY_JSON_MODE", raising=False)


def _call(backend="openai"):
    return llm._call_openai_compat(
        "http://localhost:8080/v1", "k", "m", "hello",
        temperature=0, max_completion_tokens=64, backend=backend,
    )


def test_json_mode_is_requested_when_the_backend_declares_it(monkeypatch):
    calls = _install(monkeypatch, lambda _kwargs: _response())
    _call()
    assert calls["create"][0]["response_format"] == {"type": "json_object"}


def test_env_can_disable_json_mode(monkeypatch):
    monkeypatch.setenv("GRAPHIFY_JSON_MODE", "0")
    calls = _install(monkeypatch, lambda _kwargs: _response())
    _call()
    assert "response_format" not in calls["create"][0]


def test_a_rejected_response_format_is_retried_without_it(monkeypatch):
    def create(kwargs):
        if "response_format" in kwargs:
            raise _Rejected("response_format is not supported by this server")
        return _response()

    calls = _install(monkeypatch, create)
    result = _call()

    assert len(calls["create"]) == 2
    assert "response_format" not in calls["create"][1]
    assert "openai" in llm._JSON_MODE_REJECTED
    assert result["finish_reason"] == "stop"


def test_rejection_is_remembered_for_the_process(monkeypatch):
    monkeypatch.setattr(llm, "_JSON_MODE_REJECTED", {"openai"})
    calls = _install(monkeypatch, lambda _kwargs: _response())
    _call()
    assert "response_format" not in calls["create"][0]


def test_unrelated_errors_are_not_swallowed(monkeypatch):
    def create(_kwargs):
        raise _Rejected("model not found")

    _install(monkeypatch, create)
    with pytest.raises(_Rejected, match="model not found"):
        _call()


def test_ollama_native_requests_json_format(monkeypatch):
    def post(body):
        return {"message": {"content": '{"nodes":[],"edges":[],"hyperedges":[]}'},
                "prompt_eval_count": 1, "eval_count": 1, "done_reason": "stop"}

    calls = _install(monkeypatch, lambda _kwargs: _response(), post=post)
    _call(backend="ollama")

    path, body = calls["post"][0]
    assert path.endswith("/api/chat")
    assert body["format"] == "json"


def test_ollama_native_falls_back_when_format_is_rejected(monkeypatch):
    seen: list[dict] = []

    def post(body):
        seen.append(dict(body))
        if "format" in body:
            raise _Rejected("format: json unsupported")
        return {"message": {"content": '{"nodes":[],"edges":[],"hyperedges":[]}'},
                "prompt_eval_count": 1, "eval_count": 1, "done_reason": "stop"}

    _install(monkeypatch, lambda _kwargs: _response(), post=post)
    _call(backend="ollama")

    assert "format" in seen[0]
    assert "format" not in seen[1]


# ── token budgeting knobs ────────────────────────────────────────────────────

def test_context_safety_margin_is_read_and_validated(monkeypatch, capsys):
    monkeypatch.delenv("GRAPHIFY_CONTEXT_SAFETY_MARGIN", raising=False)
    assert llm._resolve_context_safety_margin() == 2000
    monkeypatch.setenv("GRAPHIFY_CONTEXT_SAFETY_MARGIN", "512")
    assert llm._resolve_context_safety_margin() == 512
    monkeypatch.setenv("GRAPHIFY_CONTEXT_SAFETY_MARGIN", "-3")
    assert llm._resolve_context_safety_margin() == 2000
    assert "not a non-negative integer" in capsys.readouterr().err


def test_context_safety_margin_reaches_num_ctx(monkeypatch):
    monkeypatch.setenv("GRAPHIFY_CONTEXT_SAFETY_MARGIN", "5000")
    monkeypatch.delenv("GRAPHIFY_OLLAMA_NUM_CTX", raising=False)
    extras = llm._ollama_request_extras("x" * 400, 1000, "")
    expected_floor = 100 + 1000 + 5000  # estimate + output + margin
    assert extras["options"]["num_ctx"] >= expected_floor


def test_max_input_tokens_is_read_and_validated(monkeypatch, capsys):
    monkeypatch.delenv("GRAPHIFY_MAX_INPUT_TOKENS", raising=False)
    assert llm._resolve_max_input_tokens() is None
    monkeypatch.setenv("GRAPHIFY_MAX_INPUT_TOKENS", "4096")
    assert llm._resolve_max_input_tokens() == 4096
    monkeypatch.setenv("GRAPHIFY_MAX_INPUT_TOKENS", "nope")
    assert llm._resolve_max_input_tokens() is None
    assert "ignoring it" in capsys.readouterr().err


def test_max_input_tokens_clamps_chunk_packing(monkeypatch, capsys):
    monkeypatch.setenv("GRAPHIFY_MAX_INPUT_TOKENS", "300")
    monkeypatch.setattr(llm, "_estimate_file_tokens", lambda _unit: 100)
    from pathlib import Path
    files = [Path(f"f{i}.md") for i in range(7)]

    chunks = llm._pack_chunks_by_tokens(files, token_budget=10_000)

    # 300-token ceiling = 3 files per chunk, not the 10_000-token budget's 100.
    assert [len(chunk) for chunk in chunks] == [3, 3, 1]
    assert "clamped to GRAPHIFY_MAX_INPUT_TOKENS=300" in capsys.readouterr().err
