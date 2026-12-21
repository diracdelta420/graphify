"""G14: the receipt consumer validates before trusting a file.

Valid receipts load; every shape of invalid receipt is rejected with a
diagnostic instead of reaching an experiment adapter.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from graphify import receipt as rc


def _valid() -> dict:
    return rc.build_receipt(
        run_id="run-1",
        producer={"command": "extract", "version": "0.9.130"},
        graph={"nodes_after": 3, "origin_counts": {"ast": 2, "semantic": 1}},
        publication={"outcome": "promoted"},
        artifacts={"graph_json": rc.artifact("graphify-out/graph.json", "graphify extract")},
        retry_classifications={"hollow_retry": 1},
    )


def test_a_valid_receipt_has_no_errors_and_round_trips():
    receipt = _valid()
    assert rc.validate_receipt(receipt) == []
    assert rc.load_receipt(_write(_receipt_path(), receipt)) is not None


def _receipt_path() -> Path:
    import tempfile
    return Path(tempfile.mkdtemp()) / "receipt.json"


def _write(path: Path, receipt: dict) -> Path:
    path.write_text(json.dumps(receipt), encoding="utf-8")
    return path


def _invalid(mutate) -> list[str]:
    receipt = _valid()
    mutate(receipt)
    return rc.validate_receipt(receipt)


@pytest.mark.parametrize("mutate, expected", [
    (lambda r: r.pop("producer"), "producer: missing"),
    (lambda r: r.update(surprise=1), "surprise: unknown field"),
    (lambda r: r.__setitem__("schema", "graphify.receipt/v9"), "schema:"),
    (lambda r: r.__setitem__("run_id", "bad id/with slash"), "run_id:"),
    (lambda r: r.__setitem__("generated_at", "not-a-date"), "generated_at:"),
    (lambda r: r["publication"].__setitem__("outcome", "maybe"), "publication.outcome:"),
    (lambda r: r["graph"].__setitem__("nodes_after", -1), "graph.nodes_after:"),
    (lambda r: r["graph"].__setitem__("nodes_after", True), "graph.nodes_after:"),
    (lambda r: r["retry_classifications"].__setitem__("hollow", -2), "retry_classifications.hollow:"),
    (lambda r: r["artifacts"].__setitem__("x", {"path": "x"}), "artifacts.x:"),
    (lambda r: r["artifacts"].__setitem__("x", {"path": "x", "producer": "p", "status": "maybe"}), "artifacts.x.status:"),
    (lambda r: r["timing"].__setitem__("wall_seconds", -0.5), "timing.wall_seconds:"),
])
def test_invalid_receipts_are_rejected(mutate, expected):
    errors = _invalid(mutate)
    assert any(expected in error for error in errors), errors


def test_nested_unknown_field_is_rejected():
    receipt = _valid()
    receipt["extraction"]["not_a_field"] = 1
    assert any("extraction.not_a_field" in e for e in rc.validate_receipt(receipt))


def test_non_finite_numbers_are_rejected():
    receipt = _valid()
    receipt["details"]["bad"] = float("nan")
    errors = rc.validate_receipt(receipt)
    assert any("not JSON-serializable" in e for e in errors), errors


def test_write_receipt_refuses_invalid_payloads(tmp_path):
    receipt = _valid()
    receipt["publication"]["outcome"] = "maybe"
    with pytest.raises(ValueError, match="invalid receipt"):
        rc.write_receipt(receipt, tmp_path)
    assert not (tmp_path / rc.RECEIPTS_DIR).exists()


def test_load_latest_receipt_ignores_an_invalid_file(tmp_path, capsys):
    directory = tmp_path / rc.RECEIPTS_DIR
    directory.mkdir()
    (directory / rc.LATEST_RECEIPT).write_text('{"schema": "graphify.receipt/v1"}', encoding="utf-8")
    assert rc.load_latest_receipt(tmp_path) is None
    assert "invalid receipt" in capsys.readouterr().err


def test_load_receipt_tolerates_corrupt_json(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text("{not json", encoding="utf-8")
    assert rc.load_receipt(path) is None
