"""G07: plan chunks against estimated OUTPUT size, not only input size.

A chunk that fits the model's context can still truncate mid-JSON when the
documents in it are entity-dense. Packing closes a chunk early when its
estimated extraction output would exceed the completion budget; the proxy only
ever splits earlier, never merges.
"""
from __future__ import annotations

from pathlib import Path

from graphify import llm


def test_output_bound_closes_chunks_early(monkeypatch, capsys):
    monkeypatch.setattr(llm, "_estimate_file_tokens", lambda _unit: 10)
    monkeypatch.setattr(llm, "_estimate_output_tokens", lambda _unit: 100)
    monkeypatch.setenv("GRAPHIFY_MAX_OUTPUT_TOKENS", "250")
    files = [Path(f"f{i}.md") for i in range(5)]

    chunks = llm._pack_chunks_by_tokens(files, token_budget=10_000)

    assert [len(chunk) for chunk in chunks] == [2, 2, 1]
    assert "split 2 chunk(s) early on estimated output size" in capsys.readouterr().err


def test_input_budget_still_wins_when_smaller(monkeypatch, capsys):
    monkeypatch.setattr(llm, "_estimate_file_tokens", lambda _unit: 100)
    monkeypatch.setattr(llm, "_estimate_output_tokens", lambda _unit: 1)
    monkeypatch.setenv("GRAPHIFY_MAX_OUTPUT_TOKENS", "100000")
    files = [Path(f"f{i}.md") for i in range(5)]

    chunks = llm._pack_chunks_by_tokens(files, token_budget=250)

    assert [len(chunk) for chunk in chunks] == [2, 2, 1]
    assert "output size" not in capsys.readouterr().err


def test_one_oversized_output_unit_is_still_dispatched_alone(monkeypatch):
    monkeypatch.setattr(llm, "_estimate_file_tokens", lambda _unit: 10)
    monkeypatch.setattr(llm, "_estimate_output_tokens", lambda _unit: 10_000)
    monkeypatch.setenv("GRAPHIFY_MAX_OUTPUT_TOKENS", "250")

    chunks = llm._pack_chunks_by_tokens([Path("huge.md"), Path("small.md")], token_budget=10_000)

    assert chunks[0] == [Path("huge.md")]
    assert chunks[1] == [Path("small.md")]


def test_dense_document_estimates_more_output_than_a_long_sparse_one(tmp_path):
    dense = tmp_path / "dense.md"
    dense.write_text(
        "\n".join(["# Heading", "`a` `b` `c` foo() bar() baz()"] * 50),
        encoding="utf-8",
    )
    sparse = tmp_path / "sparse.md"
    sparse.write_text("word " * 5000, encoding="utf-8")

    assert llm._estimate_output_tokens(dense) > llm._estimate_output_tokens(sparse)


def test_vision_image_output_is_a_single_reference(monkeypatch, tmp_path):
    image = tmp_path / "shot.png"
    image.write_bytes(b"\x89PNG\r\n")
    assert llm._estimate_output_tokens(image) == 64
