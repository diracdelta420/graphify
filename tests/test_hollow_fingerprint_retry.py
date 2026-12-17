"""A repeated, identical hollow response is a persistent failure, not a hiccup.

G08: retries must be bounded and must not resubmit an unchanged deterministic
request after it has demonstrated a persistent failure. The hollow-retry loop
already bounded the number of attempts; these tests pin the fingerprint check
that stops it as soon as a retry returns the same response again.
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from graphify import llm


def _hollow(fingerprint: str | None = None) -> dict:
    result = {
        "nodes": [], "edges": [], "hyperedges": [],
        "input_tokens": 100, "output_tokens": 2790,
        "model": "m", "finish_reason": "hollow",
    }
    if fingerprint is not None:
        result["_hollow_fingerprint"] = fingerprint
    return result


def test_mark_hollow_stamps_equal_fingerprints_for_identical_content():
    a = llm._mark_hollow(_hollow(), '{"sorry": "I cannot"}', "ollama")
    b = llm._mark_hollow(_hollow(), '{"sorry": "I cannot"}', "ollama")
    c = llm._mark_hollow(_hollow(), '{"sorry": "different"}', "ollama")
    assert a["_hollow_fingerprint"] == b["_hollow_fingerprint"]
    assert a["_hollow_fingerprint"] != c["_hollow_fingerprint"]


def test_mark_hollow_empty_content_fingerprint_includes_token_shape():
    a = llm._mark_hollow(_hollow(), "", "ollama")
    b = llm._mark_hollow({**_hollow(), "output_tokens": 12}, "", "ollama")
    c = llm._mark_hollow({**_hollow(), "input_tokens": 7}, "", "ollama")
    assert a["_hollow_fingerprint"] != b["_hollow_fingerprint"]
    assert a["_hollow_fingerprint"] != c["_hollow_fingerprint"]
    assert a["_hollow_fingerprint"].startswith("empty:")


def test_adaptive_retry_stops_after_an_identical_hollow_response(tmp_path, monkeypatch):
    """1 hollow + 1 identical retry = stop; the third attempt is not spent."""
    monkeypatch.setattr(llm, "_HOLLOW_BACKOFF_S", (0.0, 0.0))
    files = [tmp_path / f"f{i}.md" for i in range(4)]
    for f in files:
        f.write_text("hello")

    seen: list[int] = []

    def fake_extract(chunk, *_, **__):
        seen.append(len(chunk))
        return _hollow("same-fingerprint")

    with patch("graphify.llm.extract_files_direct", side_effect=fake_extract):
        result = llm._extract_with_adaptive_retry(
            files, backend="ollama", api_key="ollama", model="m",
            root=tmp_path, max_depth=3,
        )

    assert seen == [4, 4], f"an identical hollow response must not be retried again, got {seen}"
    assert sorted(Path(p).name for p in result["_partial_files"]) == [
        "f0.md", "f1.md", "f2.md", "f3.md",
    ]
    assert result["finish_reason"] == "stop"


def test_adaptive_retry_keeps_retrying_a_changing_hollow_response(tmp_path, monkeypatch):
    """A different hollow shape is a new condition: all bounded attempts run."""
    monkeypatch.setattr(llm, "_HOLLOW_BACKOFF_S", (0.0, 0.0))
    files = [tmp_path / f"f{i}.md" for i in range(4)]
    for f in files:
        f.write_text("hello")

    fingerprints = iter(["a", "b", "c"])

    def fake_extract(chunk, *_, **__):
        return _hollow(next(fingerprints))

    with patch("graphify.llm.extract_files_direct", side_effect=fake_extract):
        result = llm._extract_with_adaptive_retry(
            files, backend="ollama", api_key="ollama", model="m",
            root=tmp_path, max_depth=3,
        )

    assert result["finish_reason"] == "stop"
    assert result["_partial_files"]
