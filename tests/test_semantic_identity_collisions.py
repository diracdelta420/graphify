"""G02: semantic identities are deterministic and collisions are lossless.

Two records sharing an id are not necessarily one entity. The canonical record
keeps the id; every genuinely different record is re-keyed from its own source
path (never dropped), and edge/hyperedge endpoints follow the record their
provenance points at. Records that are the same entity merge with their
provenance preserved.
"""
from __future__ import annotations

from graphify.dedup import deduplicate_entities


def _sem(nid: str, label: str, source_file: str, location: str | None = None,
         file_type: str = "concept", **extra) -> dict:
    node = {
        "id": nid, "label": label, "source_file": source_file,
        "file_type": file_type, "_origin": "semantic",
    }
    if location is not None:
        node["source_location"] = location
    node.update(extra)
    return node


def _ast(nid: str, label: str, source_file: str, location: str = "L10") -> dict:
    return {
        "id": nid, "label": label, "source_file": source_file,
        "file_type": "code", "source_location": location, "_origin": "ast",
    }


def _edge(source: str, target: str, source_file: str, relation: str = "references") -> dict:
    return {
        "source": source, "target": target, "relation": relation,
        "source_file": source_file, "confidence": "INFERRED", "weight": 1.0,
    }


def _by_id(nodes: list[dict]) -> dict[str, dict]:
    return {n["id"]: n for n in nodes}


def test_different_entities_sharing_an_id_are_both_kept(tmp_path):
    nodes = [
        _sem("shared_topic", "Auth Flow", "docs/a.md", "L1"),
        _sem("shared_topic", "Billing Flow", "docs/b.md", "L2"),
    ]
    out_nodes, _ = deduplicate_entities(nodes, [], communities={}, root=tmp_path)

    assert len(out_nodes) == 2, out_nodes
    by_id = _by_id(out_nodes)
    assert "shared_topic" in by_id
    rekeyed = [n for nid, n in by_id.items() if nid != "shared_topic"]
    assert len(rekeyed) == 1
    assert rekeyed[0]["source_file"] == "docs/b.md"
    assert rekeyed[0]["label"] == "Billing Flow"
    # Explicit entity-resolution evidence, not an accidental id collision.
    assert rekeyed[0]["identity_collision_with"] == "shared_topic"


def test_rekeying_is_independent_of_arrival_order(tmp_path):
    nodes = [
        _sem("shared_topic", "Auth Flow", "docs/a.md", "L1"),
        _sem("shared_topic", "Billing Flow", "docs/b.md", "L2"),
    ]
    forward, _ = deduplicate_entities(list(nodes), [], communities={}, root=tmp_path)
    backward, _ = deduplicate_entities(list(reversed(nodes)), [], communities={}, root=tmp_path)
    assert {n["id"] for n in forward} == {n["id"] for n in backward}
    assert _by_id(forward)["shared_topic"]["source_file"] == "docs/a.md"


def test_same_entity_across_documents_merges_with_provenance(tmp_path):
    nodes = [
        _sem("auth_flow", "Auth Flow", "docs/a.md", "L1"),
        _sem("auth_flow", "Auth Flow", "docs/b.md", "L9"),
    ]
    out_nodes, _ = deduplicate_entities(nodes, [], communities={}, root=tmp_path)

    assert len(out_nodes) == 1
    survivor = out_nodes[0]
    assert survivor["source_file"] == "docs/a.md"
    # Only fields that differ from the survivor's own provenance are recorded.
    assert survivor["merged_sources"] == [{
        "source_file": "docs/b.md", "source_location": "L9",
    }]


def test_ast_definition_keeps_id_and_document_mention_provenance(tmp_path):
    nodes = [
        _ast("src_models_modelmanager", "ModelManager", "src/models.py"),
        _sem("src_models_modelmanager", "ModelManager facade", "docs/design.md", "L5",
              file_type="code"),
    ]
    edges = [_edge("docs_design", "src_models_modelmanager", "docs/design.md")]
    out_nodes, out_edges = deduplicate_entities(
        nodes, edges, communities={}, root=tmp_path,
    )

    # The code definition is authoritative; the document mention is an
    # observation of it, not a second entity, so its provenance is kept.
    assert len(out_nodes) == 1
    ast = out_nodes[0]
    assert ast["source_file"] == "src/models.py"
    assert ast["merged_sources"] == [{
        "source_file": "docs/design.md", "source_location": "L5",
        "label": "ModelManager facade", "_origin": "semantic",
    }]
    # Entity resolution keeps the doc's reference on the definition.
    assert out_edges[0]["target"] == "src_models_modelmanager"


def test_same_file_records_merge_and_keep_both_locations(tmp_path):
    """Same file = one entity (enrichment); both occurrences stay in provenance."""
    nodes = [
        _sem("guide_engine", "Engine", "docs/guide.md", "L3"),
        _sem("guide_engine", "Engine lifecycle", "docs/guide.md", "L40"),
    ]
    out_nodes, _ = deduplicate_entities(nodes, [], communities={}, root=tmp_path)

    assert len(out_nodes) == 1
    assert out_nodes[0]["source_location"] == "L3"
    assert out_nodes[0]["merged_sources"] == [
        {"source_location": "L40", "label": "Engine lifecycle"},
    ]


def test_endpoint_without_provenance_falls_back_to_the_canonical_record(tmp_path):
    nodes = [
        _sem("shared", "Alpha", "docs/a.md", "L1"),
        _sem("shared", "Beta", "docs/b.md", "L2"),
    ]
    edges = [_edge("caller", "shared", "unknown/file.md")]
    _, out_edges = deduplicate_entities(nodes, edges, communities={}, root=tmp_path)

    assert out_edges[0]["target"] == "shared"


def test_hyperedge_members_follow_their_own_source(tmp_path):
    nodes = [
        _sem("shared", "Alpha", "docs/a.md", "L1"),
        _sem("shared", "Beta", "docs/b.md", "L2"),
    ]
    hyperedges = [{
        "id": "group", "label": "Group", "nodes": ["shared", "x", "y"],
        "relation": "participate_in", "source_file": "docs/b.md",
    }]
    out_nodes, _ = deduplicate_entities(
        nodes, [], communities={}, root=tmp_path, hyperedges=hyperedges,
    )
    beta = next(n for n in out_nodes if n["label"] == "Beta")
    assert hyperedges[0]["nodes"][0] == beta["id"]
