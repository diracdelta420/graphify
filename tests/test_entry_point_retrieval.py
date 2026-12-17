"""Entry-point retrieval uses authoritative packaging evidence (G11/AC17).

A declared ``[project.scripts]`` target must outrank a same-named ``main()``
elsewhere and generic prose that merely repeats the question's words.
"""
from __future__ import annotations

import networkx as nx

from graphify.serve import (
    _entry_point_priority,
    _query_graph_text,
    _query_terms,
    _score_query,
)


def _graph() -> nx.DiGraph:
    G = nx.DiGraph()
    G.add_node(
        "entrypoint_demo_console_scripts_demo",
        label="demo entry point", type="entry_point", file_type="code",
        source_file="pyproject.toml",
        metadata={"entry_point_target": "pkg.cli:main", "package": "demo"},
    )
    # Authoritative target.
    G.add_node("pkg_cli_main", label="main()", source_file="pkg/cli.py")
    G.add_node("pkg_cli_run", label="run()", source_file="pkg/cli.py")
    # Same-named decoys.
    G.add_node("pkg_core_main", label="main()", source_file="pkg/core.py")
    G.add_node("scripts_helper_main", label="main()", source_file="scripts/helper.py")
    # Prose that repeats the question's words, as the rationale tier sees it.
    G.add_node(
        "pkg_cli_rationale",
        label="Application entry point: parse arguments and run.",
        source_file="pkg/cli.py",
    )
    G.add_node(
        "pkg_core_rationale",
        label="Test helper, not the application entry point.",
        source_file="pkg/core.py",
    )
    G.add_edge("pkg_cli_main", "pkg_cli_run", relation="calls")
    G.add_edge("pkg_core_main", "pkg_cli_run", relation="calls")
    G.add_edge("pkg_cli_rationale", "pkg_cli_main", relation="rationale_for")
    G.add_edge("pkg_core_rationale", "pkg_core_main", relation="rationale_for")
    return G


def _rank(question: str) -> list[str]:
    terms = _query_terms(question)
    ranked = _score_query(
        _graph(), terms, collect_per_term_seeds=False,
        priority_ids=_entry_point_priority(_graph(), terms),
    ).ranked
    return [nid for _score, nid in ranked]


def test_entry_point_priority_resolves_the_declared_target_only():
    terms = _query_terms("what is the application entry point")
    priority = _entry_point_priority(_graph(), terms)
    assert "entrypoint_demo_console_scripts_demo" in priority
    assert "pkg_cli_main" in priority
    assert "pkg_core_main" not in priority
    assert "scripts_helper_main" not in priority


def test_entry_point_priority_needs_entry_intent():
    terms = _query_terms("how does authentication work")
    assert _entry_point_priority(_graph(), terms) == {}


def test_entry_point_priority_fails_closed_on_an_unresolvable_target():
    G = nx.DiGraph()
    G.add_node(
        "entrypoint_demo_console_scripts_demo", label="demo entry point",
        type="entry_point", source_file="pyproject.toml",
        metadata={"entry_point_target": "pkg.missing:main"},
    )
    terms = _query_terms("where is the entry point")
    assert _entry_point_priority(G, terms) == {
        "entrypoint_demo_console_scripts_demo": 2000.0,
    }


def _position(ranked: list[str], nid: str) -> int:
    """Rank position, or len(ranked) for a node that scores zero (absent)."""
    return ranked.index(nid) if nid in ranked else len(ranked)


def test_declared_entry_point_outranks_same_named_decoys_and_prose():
    ranked = _rank("what is the application entry point")
    assert _position(ranked, "pkg_cli_main") < _position(ranked, "pkg_core_main")
    assert _position(ranked, "pkg_cli_main") < _position(ranked, "scripts_helper_main")
    assert _position(ranked, "pkg_cli_main") < _position(ranked, "pkg_cli_rationale")
    # The declaration itself is also a top-ranked seed.
    assert _position(ranked, "entrypoint_demo_console_scripts_demo") < _position(
        ranked, "pkg_core_main"
    )


def test_query_text_starts_from_the_declared_entry_point():
    out = _query_graph_text(_graph(), "what is the application entry point", depth=2)
    header = out.splitlines()[0]
    assert header.startswith("Traversal:")
    assert "demo entry point" in header
    assert "main()" in header


def test_manifest_extraction_emits_entry_point_nodes(tmp_path):
    from graphify.manifest_ingest import extract_package_manifest

    manifest = tmp_path / "pyproject.toml"
    manifest.write_text(
        '[project]\nname = "demo"\nversion = "0.1"\n\n'
        '[project.scripts]\ndemo = "pkg.cli:main"\n',
        encoding="utf-8",
    )
    result = extract_package_manifest(manifest)
    entries = [n for n in result["nodes"] if n.get("type") == "entry_point"]
    assert [n["id"] for n in entries] == ["entrypoint_demo_console_scripts_demo"]
    assert entries[0]["label"] == "demo entry point"
    assert entries[0]["source_location"] == "L6"
    assert entries[0]["metadata"]["entry_point_target"] == "pkg.cli:main"
    assert any(
        e["source"] == "pkg_demo" and e["target"] == entries[0]["id"]
        and e["relation"] == "declares_entry_point"
        for e in result["edges"]
    )


def test_extracted_graph_ranks_the_packaging_entry_point_first(tmp_path):
    from graphify.build import build_from_json
    from graphify.extract import extract

    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nversion = "0.1"\n\n'
        '[project.scripts]\ndemo = "pkg.cli:main"\n',
        encoding="utf-8",
    )
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "pkg" / "cli.py").write_text(
        "def main():\n    return 1\n", encoding="utf-8",
    )
    (tmp_path / "pkg" / "core.py").write_text(
        "def main():\n    return 2\n", encoding="utf-8",
    )
    files = [
        tmp_path / "pyproject.toml", tmp_path / "pkg" / "__init__.py",
        tmp_path / "pkg" / "cli.py", tmp_path / "pkg" / "core.py",
    ]
    extraction = extract(files, root=tmp_path, cache_root=tmp_path / "cache")
    G = build_from_json(extraction, directed=True, root=tmp_path)
    assert any(d.get("type") == "entry_point" for _n, d in G.nodes(data=True))

    terms = _query_terms("what is the application entry point")
    ranked = [
        nid for _score, nid in _score_query(
            G, terms, collect_per_term_seeds=False,
            priority_ids=_entry_point_priority(G, terms),
        ).ranked
    ]
    assert _position(ranked, "pkg_cli_main") < _position(ranked, "pkg_core_main")
