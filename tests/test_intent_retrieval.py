"""G11: relational questions promote the neighbours they ask about.

Seeding only on the subject leaves "what calls X" answering with X itself.
Caller/callee/test intent promotes the corresponding structural relation,
with edge direction respected on directed graphs.
"""
from __future__ import annotations

import networkx as nx

from graphify.serve import _intent_priority, _query_terms


def _graph() -> nx.DiGraph:
    G = nx.DiGraph()
    G.add_node("pkg_api_login", label="login()", source_file="pkg/api.py")
    G.add_node("pkg_api_refresh", label="refresh()", source_file="pkg/api.py")
    G.add_node("pkg_auth_authenticate", label="authenticate()", source_file="pkg/auth.py")
    G.add_node("pkg_tokens_decode", label="decode_token()", source_file="pkg/tokens.py")
    G.add_node("tests_test_auth_login", label="test_login()", source_file="tests/test_auth.py")
    G.add_edge("pkg_api_login", "pkg_auth_authenticate", relation="calls")
    G.add_edge("pkg_api_refresh", "pkg_auth_authenticate", relation="calls")
    G.add_edge("pkg_auth_authenticate", "pkg_tokens_decode", relation="calls")
    G.add_edge("tests_test_auth_login", "pkg_api_login", relation="calls")
    return G


def _priority(question: str, G: nx.Graph | None = None) -> dict[str, float]:
    graph = G if G is not None else _graph()
    return _intent_priority(graph, _query_terms(question), question)


def test_caller_intent_promotes_incoming_call_neighbours():
    priority = _priority("what calls authenticate")
    assert "pkg_api_login" in priority
    assert "pkg_api_refresh" in priority
    assert "pkg_tokens_decode" not in priority


def test_callee_intent_promotes_outgoing_call_neighbours():
    priority = _priority("what does authenticate call")
    assert "pkg_tokens_decode" in priority
    assert "pkg_api_login" not in priority


def test_test_intent_promotes_connected_test_nodes_only():
    priority = _priority("which tests exercise login")
    assert "tests_test_auth_login" in priority
    # The auth function is a call neighbour, not a test, and was not asked for.
    assert "pkg_auth_authenticate" not in priority


def test_unrelated_question_gets_no_intent_bonus():
    assert _priority("how does authentication work") == {}


def test_subject_itself_is_never_promoted():
    assert "pkg_auth_authenticate" not in _priority("what calls authenticate")


def test_undirected_graph_treats_incident_calls_as_both_directions():
    G = _graph().to_undirected()
    callers = _priority("what calls authenticate", G)
    callees = _priority("what does authenticate call", G)
    assert {"pkg_api_login", "pkg_tokens_decode"} <= set(callers)
    assert {"pkg_api_login", "pkg_tokens_decode"} <= set(callees)


def test_query_text_seeds_the_caller_for_a_caller_question():
    from graphify.serve import _query_graph_text

    text = _query_graph_text(_graph(), "what calls authenticate", depth=1)
    header = text.splitlines()[0]
    assert "login()" in header, header
