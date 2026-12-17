"""Assembly must never let a lower-tier record overwrite an AST definition.

G02/AC01/AC02: two records sharing an id are not necessarily the same record.
An AST definition and a semantic mention attributed to the defining file used
to collapse through ``nx.add_node`` last-wins, so the mention replaced the
definition's ``source_file``/``_origin``/``label``. Direct ``build_from_json``
callers do not run ``build()``'s entity dedup, so assembly itself has to be
authoritative.
"""
from __future__ import annotations

from graphify.build import build_from_json


def _ast(nid: str, label: str, source_file: str, location: str = "L10") -> dict:
    return {
        "id": nid, "label": label, "file_type": "code", "_origin": "ast",
        "source_file": source_file, "source_location": location,
    }


def _semantic(nid: str, label: str, source_file: str, location: str = "L5") -> dict:
    return {
        "id": nid, "label": label, "file_type": "concept", "_origin": "semantic",
        "source_file": source_file, "source_location": location,
    }


def _graph(nodes: list) -> dict:
    return {"nodes": nodes, "edges": [], "hyperedges": []}


def test_ast_definition_survives_a_later_semantic_mention():
    G = build_from_json(_graph([
        _ast("src_models_modelmanager", "ModelManager", "src/models.py"),
        _semantic("src_models_modelmanager", "ModelManager", "docs/design.md"),
    ]), dedup=False)

    attrs = G.nodes["src_models_modelmanager"]
    assert attrs["source_file"] == "src/models.py"
    assert attrs["_origin"] == "ast"
    assert attrs["label"] == "ModelManager"
    # The mention is not discarded: its provenance is recorded on the survivor.
    # Only fields that differ from the survivor are recorded.
    assert attrs["merged_sources"] == [{
        "source_file": "docs/design.md", "source_location": "L5",
        "file_type": "concept", "_origin": "semantic",
    }]


def test_ast_definition_wins_regardless_of_arrival_order():
    G = build_from_json(_graph([
        _semantic("src_models_modelmanager", "ModelManager mention", "docs/design.md"),
        _ast("src_models_modelmanager", "ModelManager", "src/models.py"),
    ]), dedup=False)

    attrs = G.nodes["src_models_modelmanager"]
    assert attrs["source_file"] == "src/models.py"
    assert attrs["_origin"] == "ast"
    assert attrs["merged_sources"][0]["source_file"] == "docs/design.md"


def test_ast_twin_is_not_rekeyed_by_the_semantic_rekey_pass():
    """The semantic twin's legacy stem must not rename the AST node.

    ``design_widget`` is an old short stem of ``docs/design.md``; the rekey
    pass maps it to ``docs_design_widget``. Applying that map to every node
    with the id renamed the AST definition too, even though the rekey pass
    had deliberately skipped AST nodes when building the map.
    """
    G = build_from_json(_graph([
        _ast("design_widget", "Widget", "src/design.py"),
        _semantic("design_widget", "Widget", "docs/design.md"),
    ]), dedup=False)

    assert set(G.nodes) == {"design_widget"}
    assert G.nodes["design_widget"]["source_file"] == "src/design.py"


def test_equal_tier_duplicates_keep_last_wins_and_prior_provenance():
    G = build_from_json(_graph([
        _semantic("shared_topic", "Topic", "docs/a.md", "L1"),
        _semantic("shared_topic", "Topic A", "docs/a.md", "L9"),
    ]), dedup=False)

    attrs = G.nodes["shared_topic"]
    assert attrs["label"] == "Topic A"  # historical last-wins
    assert attrs["source_location"] == "L9"
    assert attrs["merged_sources"] == [
        {"source_location": "L1", "label": "Topic"},
    ]


def test_edges_keep_pointing_at_the_surviving_definition():
    extraction = _graph([
        _ast("src_engine", "Engine", "src/engine.py"),
        _semantic("src_engine", "Engine", "docs/design.md"),
        {"id": "docs_design", "label": "design.md", "file_type": "document",
         "source_file": "docs/design.md", "source_location": "L1"},
    ])
    extraction["edges"] = [{
        "source": "docs_design", "target": "src_engine", "relation": "references",
        "source_file": "docs/design.md", "confidence": "INFERRED", "weight": 1.0,
    }]
    G = build_from_json(extraction, dedup=False)

    assert G.has_edge("docs_design", "src_engine")


def test_folding_is_idempotent_when_a_written_graph_is_rebuilt():
    once = build_from_json(_graph([
        _ast("src_engine", "Engine", "src/engine.py"),
        _semantic("src_engine", "Engine", "docs/design.md"),
    ]), dedup=False)
    payload = {
        "nodes": [
            {"id": nid, **attrs} for nid, attrs in once.nodes(data=True)
        ],
        "edges": [], "hyperedges": [],
    }

    twice = build_from_json(payload)
    attrs = twice.nodes["src_engine"]
    assert attrs["source_file"] == "src/engine.py"
    assert len(attrs["merged_sources"]) == 1


def test_raw_writer_dedupe_also_keeps_ast_authority():
    """The --no-cluster/update raw dump bypasses build_from_json's insertion."""
    from graphify.build import dedupe_nodes

    out = dedupe_nodes([
        _ast("src_engine", "Engine", "src/engine.py"),
        _semantic("src_engine", "Engine mention", "docs/design.md"),
    ])
    assert len(out) == 1
    assert out[0]["source_file"] == "src/engine.py"
    assert out[0]["_origin"] == "ast"
    assert out[0]["merged_sources"][0]["source_file"] == "docs/design.md"


def test_raw_writer_dedupe_keeps_equal_tier_last_wins():
    from graphify.build import dedupe_nodes

    out = dedupe_nodes([
        _semantic("shared", "First", "docs/a.md", "L1"),
        _semantic("shared", "Second", "docs/a.md", "L9"),
    ])
    assert [n["id"] for n in out] == ["shared"]
    assert out[0]["label"] == "Second"
    assert out[0]["source_location"] == "L9"
