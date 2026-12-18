"""Frozen retrieval benchmark: structural lookups + natural-language ranking.

A tiny but realistic application is extracted once, then a fixed set of queries
with known relevant nodes is scored. The benchmark covers definitions, callers,
callees, tests, configuration, architecture, impact analysis and entry points.

It is a regression gate, not a proof of quality: thresholds are set from the
current measured baseline, so a change that degrades any category fails here
before it reaches an agent.
"""
from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from graphify import terse
from graphify.affected import format_affected
from graphify.build import build_from_json
from graphify.export import to_json
from graphify.extract import extract
from graphify.serve import (
    _entry_point_priority,
    _query_path_weight,
    _query_terms,
    _score_query,
    _search_tokens,
    _QUERY_WHY_WORDS,
)

PROJECT = {
    "pyproject.toml": (
        '[project]\nname = "demo"\nversion = "0.1.0"\n\n'
        '[project.scripts]\ndemo = "pkg.api:login_handler"\n'
    ),
    "pkg/__init__.py": "",
    "pkg/auth.py": (
        "from pkg.tokens import decode_token, make_token\n"
        "\n"
        "class SessionManager:\n"
        "    def __init__(self):\n"
        "        self.sessions = {}\n"
        "\n"
        "    def open(self, user):\n"
        "        self.sessions[user] = make_token(user)\n"
        "        return self.sessions[user]\n"
        "\n"
        "def validate_token(token):\n"
        "    return decode_token(token)\n"
        "\n"
        "def authenticate(user, password):\n"
        "    token = make_token(user)\n"
        "    return validate_token(token)\n"
    ),
    "pkg/tokens.py": (
        "def make_token(user):\n"
        '    return f"token-{user}"\n'
        "\n"
        "def decode_token(token):\n"
        '    return token.split("-", 1)[-1]\n'
    ),
    "pkg/api.py": (
        "from pkg.auth import authenticate, validate_token\n"
        "\n"
        "def login_handler(request):\n"
        "    return authenticate(request.user, request.password)\n"
        "\n"
        "def refresh_handler(request):\n"
        "    return validate_token(request.token)\n"
    ),
    "pkg/config.py": (
        'DATABASE_URL = "sqlite:///demo.db"\n'
        "\n"
        "def load_config():\n"
        '    return {"database": DATABASE_URL}\n'
    ),
    "tests/test_auth.py": (
        "from pkg.auth import authenticate\n"
        "\n"
        "def test_authenticate_accepts_valid_user():\n"
        '    assert authenticate("user", "password")\n'
    ),
}

AUTHENTICATE = "pkg_auth_authenticate"
VALIDATE = "pkg_auth_validate_token"
DECODE = "pkg_tokens_decode_token"
LOGIN = "pkg_api_login_handler"
CONFIG = "pkg_config"
TEST_NODE = "tests_test_auth_test_authenticate_accepts_valid_user"
ENTRY = "entrypoint_demo_console_scripts_demo"

# (question, relevant node ids, category). The first relevant node found in the
# ranked list decides the reciprocal rank.
QUERY_CASES = [
    ("where is authenticate defined", [AUTHENTICATE], "definition"),
    ("what calls authenticate", [LOGIN, TEST_NODE], "callers"),
    ("what does validate_token call", [DECODE], "callees"),
    ("which tests exercise authenticate", [TEST_NODE], "tests"),
    ("where is DATABASE_URL configured", [CONFIG], "configuration"),
    ("how does a login request flow through the application", [LOGIN], "architecture"),
    ("what is affected if decode_token changes", [VALIDATE], "impact"),
    ("what is the application entry point", [ENTRY], "entry_point"),
]


def _write_project(root: Path) -> list[Path]:
    files: list[Path] = []
    for rel, text in PROJECT.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        files.append(path)
    return files


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = tmp_path_factory.mktemp("retrieval-bench")
    files = _write_project(root)
    extraction = extract(files, root=root, cache_root=root / "cache")
    G = build_from_json(extraction, directed=True, root=root)
    out = root / "graphify-out"
    out.mkdir()
    to_json(G, {}, str(out / "graph.json"), force=True)
    return root, G, out / "graph.json"


def _terse_output(loaded, command: str, argument: str) -> str:
    out, err = io.StringIO(), io.StringIO()
    if command == "callers":
        rc = terse.cmd_callers(loaded, argument, 1, out, err)
    else:
        rc = getattr(terse, f"cmd_{command}")(loaded, argument, out, err)
    assert rc == 0, err.getvalue()
    return out.getvalue()


def test_structural_commands_retrieve_verified_sources(built):
    _root, _G, graph_path = built
    loaded = terse.load_graph(str(graph_path))
    assert not isinstance(loaded, tuple), loaded
    expectations = {
        "def": ("authenticate", ("pkg/auth.py:", "def authenticate")),
        "callers": ("authenticate", ("pkg/api.py:", "login_handler()")),
        "callees": ("validate_token", ("pkg/auth.py:", "decode_token()")),
        "tests": ("authenticate", ("tests/test_auth.py:", "test_authenticate")),
        "importers": ("pkg.tokens", ("pkg/auth.py:",)),
        "outline": ("pkg/auth.py", ("SessionManager", "authenticate()", "validate_token()")),
    }
    for command, (argument, expected_parts) in expectations.items():
        text = _terse_output(loaded, command, argument)
        for expected in expected_parts:
            assert expected in text, f"{command} {argument} -> {text!r}"


def test_impact_analysis_reaches_transitive_callers(built):
    _root, G, _graph_path = built
    text = format_affected(G, DECODE, depth=3)
    for expected in ("validate_token", "refresh_handler"):
        assert expected in text, text


def _ranked(G, question: str) -> list[str]:
    terms = _query_terms(question)
    rationale_intent = bool(set(_search_tokens(question)) & _QUERY_WHY_WORDS)
    ranked = _score_query(
        G, terms, collect_per_term_seeds=False,
        path_weight=_query_path_weight(terms, rationale_intent=rationale_intent),
        priority_ids=_entry_point_priority(G, terms),
    ).ranked
    return [nid for _score, nid in ranked]


def test_natural_language_retrieval_benchmark(built, capsys):
    _root, G, _graph_path = built
    rows = []
    reciprocal_ranks = []
    for question, relevant, category in QUERY_CASES:
        ranked = _ranked(G, question)
        rank = next(
            (i for i, nid in enumerate(ranked, 1) if nid in relevant), None,
        )
        rr = 1.0 / rank if rank else 0.0
        reciprocal_ranks.append(rr)
        rows.append((category, question, rank, rr))
    with capsys.disabled():
        for category, question, rank, rr in rows:
            print(f"  {category:14s} rank={str(rank):>4s} rr={rr:.2f}  {question}")
    mrr = sum(reciprocal_ranks) / len(reciprocal_ranks)
    # Frozen baseline (2026-12-17): every category retrieves its relevant node
    # in the top 10, aggregate MRR ~0.71. Raise the floors when it improves.
    assert all(row[2] is not None and row[2] <= 10 for row in rows), rows
    assert mrr >= 0.60, f"retrieval MRR regressed: {mrr:.2f} ({rows})"


def test_self_corpus_benchmark_script_reports_all_metrics(built):
    """The standalone benchmark (used on the self graph) is itself covered."""
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import retrieval_benchmark as rb

    _root, _G, graph_path = built
    result = rb.run(
        graph_path,
        [{"question": "where is authenticate defined", "files": ["pkg/auth.py"]}],
        5,
    )
    assert result["mrr"] > 0
    assert result["mean_recall_at_k"] == 1.0
    assert set(result) >= {
        "mean_precision_at_k", "mean_answer_tokens", "mean_token_overhead",
    }
