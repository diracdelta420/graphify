"""G14: the `graphify receipt` consumer surface.

Exit codes are part of the contract: 0 for a valid receipt (shown or
validated), 1 for missing, corrupt or schema-invalid input.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from graphify import receipt as rc


def _receipt() -> dict:
    return rc.build_receipt(
        run_id="20261218T000000000000Z-1",
        producer={"command": "extract", "version": "0.9.130", "git_revision": "abc123"},
        graph={"nodes_before": 2, "nodes_after": 3,
               "origin_counts": {"ast": 2, "semantic": 1, "external": 0, "unknown": 0}},
        publication={"outcome": "promoted", "previous_graph_preserved": False},
        coverage={"files_dispatched": 2, "files_covered": 2, "files_partial": 0,
                  "files_uncovered": 0, "ratio": 1.0},
        inference={"input_tokens": 100, "output_tokens": 20},
        retry_classifications={"hollow_retry": 1},
    )


def _run(project: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "graphify", "receipt", *args],
        cwd=project, capture_output=True, text=True,
    )


def _write_latest(project: Path, receipt: dict) -> Path:
    directory = project / "graphify-out" / "receipts"
    directory.mkdir(parents=True)
    path = directory / rc.LATEST_RECEIPT
    path.write_text(json.dumps(receipt), encoding="utf-8")
    return project / "graphify-out" / "graph.json"


def test_summary_and_json_for_a_valid_receipt(tmp_path):
    graph = _write_latest(tmp_path, _receipt())
    summary = _run(tmp_path, "--graph", str(graph))
    assert summary.returncode == 0, summary.stderr
    assert "20261218T000000000000Z-1" in summary.stdout
    assert "promoted" in summary.stdout

    as_json = _run(tmp_path, "--graph", str(graph), "--json")
    assert as_json.returncode == 0, as_json.stderr
    assert json.loads(as_json.stdout)["schema"] == rc.RECEIPT_SCHEMA


def test_missing_receipt_exits_1(tmp_path):
    result = _run(tmp_path, "--graph", str(tmp_path / "graphify-out" / "graph.json"))
    assert result.returncode == 1
    assert "no valid receipt" in result.stderr


def test_invalid_latest_exits_1(tmp_path):
    graph = _write_latest(tmp_path, {"schema": rc.RECEIPT_SCHEMA})
    result = _run(tmp_path, "--graph", str(graph))
    assert result.returncode == 1
    assert "no valid receipt" in result.stderr


def test_validate_valid_and_invalid_files(tmp_path):
    good = tmp_path / "good.json"
    good.write_text(json.dumps(_receipt()), encoding="utf-8")
    result = _run(tmp_path, "--validate", str(good))
    assert result.returncode == 0, result.stderr
    assert "valid receipt" in result.stdout

    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"schema": rc.RECEIPT_SCHEMA, "run_id": "x"}), encoding="utf-8")
    result = _run(tmp_path, "--validate", str(bad))
    assert result.returncode == 1
    assert "invalid receipt" in result.stderr
    assert "missing" in result.stderr


def test_validate_corrupt_file_exits_1(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    result = _run(tmp_path, "--validate", str(bad))
    assert result.returncode == 1
    assert "could not read receipt" in result.stderr
