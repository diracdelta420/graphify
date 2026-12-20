"""G14: the versioned experiment receipt contract."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from graphify import receipt as rc


def test_template_is_complete_and_empty():
    template = rc.receipt_template()
    required = {
        "schema", "run_id", "generated_at", "producer", "repository",
        "extraction", "token_budgets", "inventory", "cache", "chunks", "slices",
        "retry_classifications", "inference", "timing", "graph", "coverage",
        "publication", "artifacts", "limitations", "details",
    }
    assert required <= set(template)
    assert template["schema"] == rc.RECEIPT_SCHEMA
    # Every contract field is present with an empty value, never missing.
    assert template["inference"]["input_tokens"] is None
    assert template["publication"]["outcome"] is None
    assert template["limitations"] == []


def test_build_merges_sections_and_metadata():
    stamp = datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc)
    receipt = rc.build_receipt(
        run_id="run-1", generated_at=stamp, producer={"command": "extract"},
        graph={"nodes_after": 10},
        inference={"input_tokens": 100, "output_tokens": 20},
        limitations=["backend telemetry unavailable"],
        details={"corpus": "demo"},
    )
    assert receipt["schema"] == rc.RECEIPT_SCHEMA
    assert receipt["run_id"] == "run-1"
    assert receipt["generated_at"] == stamp.isoformat()
    assert receipt["graph"]["nodes_after"] == 10
    assert receipt["graph"]["nodes_before"] is None  # untouched template field
    assert receipt["inference"]["input_tokens"] == 100
    assert receipt["limitations"] == ["backend telemetry unavailable"]
    assert receipt["details"] == {"corpus": "demo"}


def test_unknown_field_is_refused():
    with pytest.raises(ValueError, match="unknown receipt field"):
        rc.build_receipt(not_a_field=1)


def test_run_id_is_sortable_and_path_safe():
    early = rc.new_run_id(datetime(2026, 1, 1, tzinfo=timezone.utc))
    late = rc.new_run_id(datetime(2026, 1, 2, tzinfo=timezone.utc))
    assert early < late
    assert "/" not in early and " " not in early


def test_write_and_load_latest(tmp_path):
    receipt = rc.build_receipt(run_id="run-42", producer={"command": "extract"})
    path = rc.write_receipt(receipt, tmp_path)

    assert path == tmp_path / rc.RECEIPTS_DIR / "run-42.json"
    assert rc.load_latest_receipt(tmp_path) == receipt
    assert (tmp_path / rc.RECEIPTS_DIR / rc.LATEST_RECEIPT).exists()


def test_load_latest_returns_none_for_missing_or_corrupt(tmp_path):
    assert rc.load_latest_receipt(tmp_path) is None
    directory = tmp_path / rc.RECEIPTS_DIR
    directory.mkdir()
    (directory / rc.LATEST_RECEIPT).write_text("{not json", encoding="utf-8")
    assert rc.load_latest_receipt(tmp_path) is None


def test_corpus_fingerprint_is_order_independent_and_distinct():
    a = rc.corpus_fingerprint(["b.py", "a.py"])
    b = rc.corpus_fingerprint({"a.py", "b.py"})
    c = rc.corpus_fingerprint(["a.py"])
    assert a == b
    assert a != c
