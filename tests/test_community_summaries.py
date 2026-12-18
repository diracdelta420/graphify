"""G12: deterministic community summaries need no model inference.

Size, internal/crossing edges, dominant directories and hub members are read
from the community attributes a clustered graph already carries.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import networkx as nx

from graphify.analyze import summarize_communities


def _graph() -> nx.Graph:
    G = nx.Graph()
    G.add_node("api_login", label="login()", source_file="pkg/api.py",
               community=0, community_name="API")
    G.add_node("api_refresh", label="refresh()", source_file="pkg/api.py", community=0)
    G.add_node("auth_token", label="validate()", source_file="pkg/auth.py", community=1)
    G.add_node("tests_auth", label="test_auth.py", source_file="tests/test_auth.py", community=1)
    G.add_edge("api_login", "api_refresh")
    G.add_edge("api_login", "auth_token")  # crossing 0 <-> 1
    G.add_edge("auth_token", "tests_auth")
    return G


def test_summary_reports_size_edges_and_directories():
    rows = summarize_communities(_graph())
    assert [row["community"] for row in rows] == [0, 1]  # equal size -> cid order
    api = rows[0]
    assert api["label"] == "API"
    assert api["size"] == 2
    assert api["internal_edges"] == 1
    assert api["crossing_edges"] == 1
    assert api["top_directories"] == [{"directory": "pkg", "nodes": 2}]
    assert [hub["id"] for hub in api["hub_members"]] == ["api_login", "api_refresh"]


def test_summary_is_deterministic_and_top_bounded():
    first = summarize_communities(_graph(), top_n=1)
    second = summarize_communities(_graph(), top_n=1)
    assert first == second
    assert len(first) == 1


def test_nodes_without_a_community_are_ignored():
    G = _graph()
    G.add_node("loose", label="loose", source_file="x.py")
    rows = summarize_communities(G)
    assert sum(row["size"] for row in rows) == 4


def test_communities_cli_json(tmp_path: Path):
    out = tmp_path / "graphify-out"
    out.mkdir()
    data = nx.node_link_data(_graph(), edges="links")
    (out / "graph.json").write_text(json.dumps(data), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-m", "graphify", "communities", "--graph",
         str(out / "graph.json"), "--json"],
        cwd=tmp_path, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    rows = json.loads(result.stdout)
    assert {row["community"] for row in rows} == {0, 1}
