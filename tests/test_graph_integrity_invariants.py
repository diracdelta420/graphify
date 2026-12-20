"""End-to-end graph integrity invariants across build and persistence.

The in-memory graph is a projection, graph.json is the canonical record. These
checks pin the invariants a consumer relies on: unique node identities, every
edge/hyperedge endpoint resolvable, parallel and reciprocal records preserved
through the write, and no provenance hard problems in the exported payload.
"""
from __future__ import annotations

import json

import networkx as nx
from networkx.readwrite import json_graph

from graphify.build import build_from_json
from graphify.diagnostics import provenance_report
from graphify.export import to_json

EXTRACTION = {
    "nodes": [
        {"id": "a", "label": "A", "file_type": "code",
         "source_file": "a.py", "_origin": "ast"},
        {"id": "b", "label": "B", "file_type": "code",
         "source_file": "b.py", "_origin": "ast"},
        {"id": "a", "label": "A mention", "file_type": "concept",
         "source_file": "docs/a.md", "_origin": "semantic"},
        {"id": "ext_json", "label": "json", "file_type": "concept",
         "type": "external", "external": True, "source_file": ""},
    ],
    "edges": [
        {"source": "a", "target": "b", "relation": "calls",
         "confidence": "EXTRACTED", "source_file": "a.py", "source_location": "L1"},
        {"source": "a", "target": "b", "relation": "imports",
         "confidence": "EXTRACTED", "source_file": "a.py", "source_location": "L1"},
        {"source": "b", "target": "a", "relation": "calls",
         "confidence": "INFERRED", "source_file": "b.py", "source_location": "L2"},
        {"source": "a", "target": "ext_json", "relation": "imports",
         "confidence": "EXTRACTED", "source_file": "a.py"},
    ],
    "hyperedges": [
        {"id": "h", "label": "Flow", "nodes": ["a", "b", "ext_json"],
         "relation": "form", "confidence": "INFERRED", "source_file": "a.py"},
    ],
}


def _built() -> nx.Graph:
    return build_from_json(json.loads(json.dumps(EXTRACTION)), directed=True)


def test_in_memory_graph_has_unique_ids_and_resolvable_endpoints():
    G = _built()
    ids = list(G.nodes)
    assert len(ids) == len(set(ids))
    for u, v in G.edges():
        assert u in G and v in G
    for hyperedge in G.graph.get("hyperedges", []):
        for member in hyperedge.get("nodes", []):
            assert member in G, f"hyperedge member {member!r} has no node"


def test_mention_never_displaces_the_definition():
    G = _built()
    assert G.nodes["a"]["source_file"] == "a.py"
    assert G.nodes["a"]["_origin"] == "ast"
    assert G.nodes["a"]["merged_sources"] == [{
        "source_file": "docs/a.md", "label": "A mention",
        "file_type": "concept", "_origin": "semantic",
    }]


def test_persistence_keeps_parallel_reciprocal_and_distinct_relations(tmp_path):
    G = _built()
    out = tmp_path / "graph.json"
    assert to_json(G, {}, str(out), force=True, original_links=EXTRACTION["edges"])

    data = json.loads(out.read_text(encoding="utf-8"))
    triples = {(e.get("source"), e.get("target"), e.get("relation")) for e in data["links"]}
    assert ("a", "b", "calls") in triples
    assert ("a", "b", "imports") in triples
    assert ("b", "a", "calls") in triples  # direction survives
    assert ("a", "ext_json", "imports") in triples
    assert data.get("multigraph") is True

    reloaded = json_graph.node_link_graph(data, edges="links")
    assert reloaded.number_of_nodes() == len({n["id"] for n in data["nodes"]})


def test_exported_payload_has_no_provenance_hard_problems(tmp_path):
    G = _built()
    out = tmp_path / "graph.json"
    assert to_json(G, {}, str(out), force=True, original_links=EXTRACTION["edges"])
    report = provenance_report(json.loads(out.read_text(encoding="utf-8")))
    assert report["problems"] == 0, report
    assert report["duplicate_ids"]["count"] == 0
    assert report["dangling_edge_endpoints"]["count"] == 0
    assert report["absolute_source_files"]["count"] == 0
