"""G12: architectural hub analysis is separated by role.

One mixed degree ranking lets mechanically repeated records (imports, module
anchors, repeated doc concepts) outrank the architecture. Each view is
computed over its own edge set.
"""
from __future__ import annotations

import networkx as nx

from graphify.analyze import architecture_hubs


def _graph() -> nx.Graph:
    G = nx.Graph()
    G.add_node("pkg_api_login", label="login()", file_type="code", source_file="pkg/api/login.py")
    G.add_node("pkg_api_refresh", label="refresh()", file_type="code", source_file="pkg/api/refresh.py")
    G.add_node("pkg_auth_token", label="validate_token()", file_type="code", source_file="pkg/auth/token.py")
    G.add_node("pkg_config", label="config.py", file_type="code", source_file="pkg/config.py")
    G.add_node("shared_concept", label="Session lifecycle", file_type="concept",
               source_file="docs/session.md")
    G.add_node("tests_auth", label="test_auth.py", file_type="code", source_file="tests/test_auth.py")
    G.add_node("json", label="json", file_type="concept", type="external", external=True)
    G.add_node("axios", label="axios", file_type="concept", source_file="package.json")
    G.add_edge("pkg_api_login", "pkg_auth_token", relation="calls")
    G.add_edge("pkg_api_refresh", "pkg_auth_token", relation="calls")
    G.add_edge("pkg_api_login", "pkg_config", relation="imports")
    G.add_edge("pkg_api_refresh", "pkg_config", relation="imports")
    G.add_edge("pkg_auth_token", "pkg_config", relation="imports")
    G.add_edge("tests_auth", "pkg_api_login", relation="calls")
    G.add_edge("shared_concept", "pkg_api_login", relation="references")
    G.add_edge("pkg_api_login", "json", relation="imports")
    return G


def test_dependency_and_call_hubs_use_their_own_edges():
    hubs = architecture_hubs(_graph(), top_n=5)
    assert hubs["dependency_hubs"][0]["id"] == "pkg_config"
    assert {row["id"] for row in hubs["call_hubs"][:2]} == {"pkg_auth_token", "pkg_api_login"}


def test_document_concepts_are_not_mixed_into_code_hubs():
    hubs = architecture_hubs(_graph(), top_n=10)
    assert [row["id"] for row in hubs["document_concepts"]] == ["shared_concept"]
    assert "shared_concept" not in {row["id"] for row in hubs["code_hubs"]}


def test_external_stubs_are_qualified_not_counted_as_document_concepts():
    hubs = architecture_hubs(_graph(), top_n=10)
    assert "json" not in {row["id"] for row in hubs["document_concepts"]}
    assert "axios" not in {row["id"] for row in hubs["document_concepts"]}
    dependency = {row["id"]: row for row in hubs["dependency_hubs"]}
    assert dependency["json"]["external"] is True
    assert dependency["pkg_config"]["external"] is False


def test_test_relationships_are_reported_separately():
    hubs = architecture_hubs(_graph(), top_n=10)
    assert [row["id"] for row in hubs["test_hubs"]] == ["tests_auth"]


def test_cross_module_coupling_counts_edges_between_top_level_dirs():
    hubs = architecture_hubs(_graph(), top_n=5)
    pairs = {tuple(row["modules"]): row["edges"] for row in hubs["cross_module"]}
    assert pairs[("pkg", "tests")] == 1
    assert ("pkg", "pkg") not in pairs
