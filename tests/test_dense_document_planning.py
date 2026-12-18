"""G07: dense documents are pre-split before they truncate.

A short, entity-dense document can need more completion capacity than a long
repetitive one. Planning splits it at heading/paragraph boundaries up front,
keeping the parent file as source and covering every character.
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from graphify import llm
from graphify.file_slice import FileSlice, is_complete_slice_coverage, unit_path


def _length(unit) -> int:
    if isinstance(unit, FileSlice):
        return unit.end - unit.start
    return len(Path(unit).read_text(encoding="utf-8"))


def _dense_document(tmp_path: Path, sections: int = 200) -> Path:
    doc = tmp_path / "dense.md"
    doc.write_text(
        "\n".join(
            f"# Section {i}\n\nProse with `code` and a call()." for i in range(sections)
        ),
        encoding="utf-8",
    )
    return doc


def test_dense_document_is_pre_split_into_covering_slices(tmp_path, monkeypatch):
    doc = _dense_document(tmp_path)
    monkeypatch.setattr(
        llm, "_estimate_output_tokens", lambda unit: max(1, _length(unit) // 10),
    )

    out = llm._plan_dense_documents([doc], output_budget=250)

    assert len(out) > 1
    assert all(isinstance(unit, FileSlice) and unit.path == doc for unit in out)
    assert is_complete_slice_coverage(doc, out)
    assert all(llm._estimate_output_tokens(unit) <= 250 for unit in out)


def test_sparse_document_is_left_whole(tmp_path, monkeypatch):
    doc = _dense_document(tmp_path)
    monkeypatch.setattr(llm, "_estimate_output_tokens", lambda unit: 10)
    assert llm._plan_dense_documents([doc], output_budget=250) == [doc]


def test_non_splittable_unit_is_left_for_adaptive_retry(tmp_path, monkeypatch):
    code = tmp_path / "module.py"
    code.write_text("def f():\n    return 1\n", encoding="utf-8")
    monkeypatch.setattr(llm, "_estimate_output_tokens", lambda unit: 10_000)
    assert llm._plan_dense_documents([code], output_budget=250) == [code]


def test_planning_is_bounded_by_the_char_floor(tmp_path, monkeypatch):
    doc = tmp_path / "huge.md"
    doc.write_text(("word " * 600) + "\n\n" + ("word " * 600), encoding="utf-8")
    monkeypatch.setattr(llm, "_estimate_output_tokens", lambda unit: 10_000)

    out = llm._plan_dense_documents([doc], output_budget=250)

    # The floor stops the recursion: no further split is possible once a unit is
    # at the floor, so the fan-out is finite.
    assert 1 < len(out) <= 4
    assert is_complete_slice_coverage(doc, out)


def test_corpus_dispatches_every_dense_slice(tmp_path, monkeypatch):
    doc = _dense_document(tmp_path)
    monkeypatch.setattr(
        llm, "_estimate_output_tokens", lambda unit: max(1, _length(unit) // 10),
    )
    monkeypatch.setenv("GRAPHIFY_MAX_OUTPUT_TOKENS", "250")
    captured: list = []

    def fake_extract(chunk, *_, **__):
        captured.extend(chunk)
        return {"nodes": [], "edges": [], "hyperedges": [],
                "input_tokens": 0, "output_tokens": 0, "model": "m",
                "finish_reason": "stop"}

    with patch("graphify.llm.extract_files_direct", side_effect=fake_extract):
        llm.extract_corpus_parallel(
            [doc], backend="kimi", root=tmp_path, token_budget=None,
            chunk_size=50, max_concurrency=1,
        )

    slices = [unit for unit in captured if unit_path(unit) == doc]
    assert len(slices) > 1
    assert is_complete_slice_coverage(doc, slices)
