"""G10: an incomplete extraction must not erase the previous valid data.

Truncated/hollow chunks and failed slices mark their sources ``_partial_files``.
Those sources stay out of the replace set, so their prior contribution survives
while the new partial items are merged in additively; the manifest leaves them
unstamped so the next run retries. ``--allow-partial`` opts back into
replacement.
"""
from __future__ import annotations

import json
from pathlib import Path

from graphify.build import build_merge, merge_raw_extraction


def _node(nid: str, label: str, source_file: str) -> dict:
    return {
        "id": nid, "label": label, "file_type": "concept",
        "source_file": source_file, "_origin": "semantic",
        "source_location": "L1",
    }


def _save(tmp_path: Path) -> Path:
    path = tmp_path / "graph.json"
    path.write_text(json.dumps({
        "directed": False, "multigraph": False, "graph": {},
        "nodes": [_node("old_a", "Old A", "a.md")],
        "links": [],
    }), encoding="utf-8")
    return path


def _chunk() -> dict:
    return {
        "nodes": [_node("new_a", "New A", "a.md")],
        "edges": [], "hyperedges": [],
        "_partial_files": ["a.md"],
    }


def test_build_merge_retains_prior_nodes_for_a_partial_source(tmp_path):
    graph_path = _save(tmp_path)
    G = build_merge([_chunk()], graph_path=str(graph_path), dedup=False)
    assert {"old_a", "new_a"} <= set(G.nodes)


def test_build_merge_replaces_when_partial_is_explicitly_allowed(tmp_path):
    graph_path = _save(tmp_path)
    G = build_merge(
        [_chunk()], graph_path=str(graph_path), dedup=False,
        retain_partial_sources=False,
    )
    assert "old_a" not in G.nodes
    assert "new_a" in G.nodes


def test_raw_merge_retains_prior_nodes_for_a_partial_source(tmp_path):
    graph_path = _save(tmp_path)
    merged = merge_raw_extraction(
        {**_chunk(), "input_tokens": 0, "output_tokens": 0},
        graph_path=graph_path,
    )
    ids = {n["id"] for n in merged["nodes"]}
    assert {"old_a", "new_a"} <= ids


def test_raw_merge_replaces_when_partial_is_explicitly_allowed(tmp_path):
    graph_path = _save(tmp_path)
    merged = merge_raw_extraction(
        {**_chunk(), "input_tokens": 0, "output_tokens": 0},
        graph_path=graph_path,
        retain_partial_sources=False,
    )
    ids = {n["id"] for n in merged["nodes"]}
    assert "old_a" not in ids
    assert "new_a" in ids
