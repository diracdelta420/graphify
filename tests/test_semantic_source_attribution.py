"""Graphify owns source attribution; model-supplied paths are untrusted.

G03: a documentation reference must survive even when the referenced code file
was not dispatched. The dispatch manifest repairs what it can prove and leaves
anything ambiguous to the loud out-of-scope filter.
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from graphify import llm


def _node(nid: str, source_file: str | None = None, **extra) -> dict:
    node = {"id": nid, "label": nid, "file_type": "document"}
    if source_file is not None:
        node["source_file"] = source_file
    node.update(extra)
    return node


def test_missing_source_file_is_filled_from_a_single_file_dispatch(tmp_path):
    doc = tmp_path / "docs" / "guide.md"
    doc.parent.mkdir()
    doc.write_text("# guide\n", encoding="utf-8")
    result = {"nodes": [_node("guide_topic")], "edges": [], "hyperedges": []}

    n = llm._attribute_semantic_sources(result, [doc], tmp_path)

    assert n == 1
    assert result["nodes"][0]["source_file"] == "docs/guide.md"


def test_missing_source_file_uses_a_unique_id_stem_in_a_multi_file_dispatch(tmp_path):
    a = tmp_path / "alpha.md"
    b = tmp_path / "beta.md"
    a.write_text("# a\n", encoding="utf-8")
    b.write_text("# b\n", encoding="utf-8")
    result = {
        "nodes": [_node("alpha_topic"), _node("unrelated_topic")],
        "edges": [], "hyperedges": [],
    }

    llm._attribute_semantic_sources(result, [a, b], tmp_path)

    by_id = {n["id"]: n for n in result["nodes"]}
    assert by_id["alpha_topic"]["source_file"] == "alpha.md"
    # Ambiguous / unmatched: no invented provenance.
    assert "source_file" not in by_id["unrelated_topic"]


def test_out_of_scope_reference_is_re_attributed_to_the_observing_document(tmp_path):
    doc = tmp_path / "docs" / "architecture.md"
    doc.parent.mkdir()
    doc.write_text("# architecture\n", encoding="utf-8")
    code = tmp_path / "pkg" / "core.py"
    code.parent.mkdir()
    code.write_text("class Engine: ...\n", encoding="utf-8")

    result = {
        "nodes": [_node("pkg_core_engine", "pkg/core.py", file_type="code")],
        "edges": [{
            "source": "docs_architecture", "target": "pkg_core_engine",
            "relation": "references", "source_file": "pkg/core.py",
        }],
        "hyperedges": [],
    }

    n = llm._attribute_semantic_sources(result, [doc], tmp_path)

    assert n == 2
    node = result["nodes"][0]
    assert node["source_file"] == "docs/architecture.md"
    assert node["referenced_file"] == "pkg/core.py"
    assert node["metadata"]["graphify_reference_stub"] is True
    assert node["metadata"]["reattributed_from"] == "pkg/core.py"
    assert result["edges"][0]["source_file"] == "docs/architecture.md"


def test_out_of_scope_reference_is_left_alone_when_the_observer_is_ambiguous(tmp_path):
    a = tmp_path / "a.md"
    b = tmp_path / "b.md"
    a.write_text("# a\n", encoding="utf-8")
    b.write_text("# b\n", encoding="utf-8")
    code = tmp_path / "pkg" / "core.py"
    code.parent.mkdir()
    code.write_text("x = 1\n", encoding="utf-8")
    result = {"nodes": [_node("pkg_core_x", "pkg/core.py")], "edges": [], "hyperedges": []}

    llm._attribute_semantic_sources(result, [a, b], tmp_path)

    # Unchanged: the out-of-scope filter will drop it loudly rather than guess.
    assert result["nodes"][0]["source_file"] == "pkg/core.py"
    assert "referenced_file" not in result["nodes"][0]


def test_in_scope_and_concept_attributions_are_untouched(tmp_path):
    doc = tmp_path / "guide.md"
    doc.write_text("# guide\n", encoding="utf-8")
    result = {
        "nodes": [
            _node("guide_own", "guide.md"),
            _node("auth_flow", "auth flow"),
        ],
        "edges": [], "hyperedges": [],
    }

    n = llm._attribute_semantic_sources(result, [doc], tmp_path)

    assert n == 0
    assert result["nodes"] == [
        _node("guide_own", "guide.md"),
        _node("auth_flow", "auth flow"),
    ]


def test_extract_files_direct_applies_attribution(tmp_path):
    """Wiring test: the repair runs inside the real extraction entry point."""
    doc = tmp_path / "docs" / "guide.md"
    doc.parent.mkdir()
    doc.write_text("# guide\n", encoding="utf-8")
    code = tmp_path / "pkg" / "core.py"
    code.parent.mkdir()
    code.write_text("class Engine: ...\n", encoding="utf-8")

    model_result = {
        "nodes": [_node("pkg_core_engine", "pkg/core.py", file_type="code")],
        "edges": [], "hyperedges": [],
        "input_tokens": 1, "output_tokens": 1, "model": "m", "finish_reason": "stop",
    }

    with patch("graphify.llm._call_openai_compat", return_value=dict(model_result)):
        result = llm.extract_files_direct(
            [doc], backend="ollama", api_key="ollama", model="m", root=tmp_path,
        )

    assert result["nodes"][0]["source_file"] == "docs/guide.md"
    assert result["nodes"][0]["referenced_file"] == "pkg/core.py"


def test_path_traversal_attribution_is_contained(tmp_path):
    """A model-supplied ``../`` path is never read or trusted as the source.

    It may name a real file outside the corpus, but attribution stays on the
    dispatched document and the claimed path is kept as inert reference data.
    """
    root = tmp_path / "proj"
    doc = root / "docs" / "guide.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# guide\n", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("outside the corpus\n", encoding="utf-8")
    result = {
        "nodes": [_node("escape_node", "../secret.txt")],
        "edges": [], "hyperedges": [],
    }

    llm._attribute_semantic_sources(result, [doc], root)

    node = result["nodes"][0]
    assert node["source_file"] == "docs/guide.md"
    assert node["referenced_file"] == "../secret.txt"
    assert node["metadata"]["graphify_reference_stub"] is True
