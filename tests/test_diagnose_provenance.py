"""G03/G16: provenance and completeness audit for a graph.json payload.

Hard problems are structural (duplicate ids, absolute paths, dangling
endpoints). An isolated source-less placeholder is a provenance warning that
--strict can gate on; connected external stubs are informational.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from graphify.diagnostics import provenance_report


def _payload(nodes, links=()):
    return {"nodes": list(nodes), "links": list(links)}


def test_clean_graph_has_no_problems():
    report = provenance_report(_payload(
        [{"id": "a", "source_file": "a.py"}, {"id": "b", "source_file": "b.py"}],
        [{"source": "a", "target": "b", "source_file": "a.py"}],
    ))
    assert report["problems"] == 0
    assert report["warnings"] == 0


def test_duplicate_ids_and_dangling_endpoints_are_hard_problems():
    report = provenance_report(_payload(
        [{"id": "a", "source_file": "a.py"}, {"id": "a", "source_file": "b.py"}],
        [{"source": "a", "target": "missing", "source_file": "a.py"}],
    ))
    assert report["duplicate_ids"]["count"] == 1
    assert report["dangling_edge_endpoints"]["count"] == 1
    assert report["problems"] == 2


def test_absolute_source_paths_are_a_hard_problem():
    report = provenance_report(_payload(
        [{"id": "a", "source_file": "/home/user/project/a.py"}],
    ))
    assert report["absolute_source_files"]["count"] == 1
    assert report["problems"] == 1


def test_isolated_sourceless_is_a_warning_but_connected_stub_is_informational():
    report = provenance_report(_payload(
        [
            {"id": "lonely"},
            {"id": "stub"},
            {"id": "real", "source_file": "real.py"},
        ],
        [{"source": "stub", "target": "real", "source_file": "real.py"}],
    ))
    assert report["missing_node_source_file"]["examples"] == ["lonely"]
    assert report["sourceless_linked_nodes"]["examples"] == ["stub"]
    assert report["warnings"] == 1
    assert report["problems"] == 0


def test_example_lists_are_bounded():
    nodes = [{"id": f"n{i}"} for i in range(20)]
    report = provenance_report(_payload(nodes), max_examples=3)
    assert report["missing_node_source_file"]["count"] == 20
    assert len(report["missing_node_source_file"]["examples"]) == 3


def test_cli_exit_codes_distinguish_warnings_from_hard_problems(tmp_path: Path):
    out = tmp_path / "graphify-out"
    out.mkdir()
    graph = out / "graph.json"
    graph.write_text(json.dumps(_payload([{"id": "lonely"}])), encoding="utf-8")

    def run(*extra: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-m", "graphify", "diagnose", "provenance",
             "--graph", str(graph), *extra],
            cwd=tmp_path, capture_output=True, text=True,
        )

    assert run().returncode == 0
    assert run("--strict").returncode == 1
    graph.write_text(json.dumps(_payload([{"id": "a"}, {"id": "a"}])), encoding="utf-8")
    assert run().returncode == 1
