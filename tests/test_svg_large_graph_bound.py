"""SVG export must stay bounded on large graphs - and say what it omitted.

A 26k-node graph spent 14+ minutes in ``spring_layout`` before being killed,
with no output. The export now draws a bounded highest-degree view and reports
the omission instead of hanging (G13).
"""
from __future__ import annotations

import networkx as nx

from graphify import export
from graphify.export import to_svg


def _labelled(n: int) -> nx.Graph:
    G = nx.path_graph(n)
    for node in G:
        G.nodes[node]["label"] = f"node{node}"
    return G


def test_large_graph_is_bounded_and_reported(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(export, "_MAX_SVG_NODES", 40)
    G = _labelled(60)
    out = tmp_path / "graph.svg"

    to_svg(G, {0: list(G.nodes)}, str(out))

    assert out.exists() and out.stat().st_size > 0
    err = capsys.readouterr().err
    assert "60 nodes" in err
    assert "40 highest-degree" in err
    assert "20 nodes omitted" in err
    assert "interactive HTML export" in err


def test_small_graph_is_not_bounded(tmp_path, capsys):
    G = _labelled(10)
    out = tmp_path / "graph.svg"

    to_svg(G, {0: list(G.nodes)}, str(out))

    assert out.exists() and out.stat().st_size > 0
    assert "omitted" not in capsys.readouterr().err
