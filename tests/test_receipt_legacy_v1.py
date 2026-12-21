"""Legacy ``graphify.receipt/v1`` stays readable; incompatible changes get v2.

The v1 field set changed in place once (command/graphify -> producer). The
resolution is explicit versioning: v2 is the current shape, v1 remains a
frozen legacy contract, and migration is an explicit validated step that never
launders the corpus revision into producer provenance.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from graphify import receipt as rc

CORPUS_SHA = "a" * 40


def _legacy(**overrides) -> dict:
    receipt = rc.receipt_template_v1()
    receipt.update({
        "run_id": "legacy-run-1",
        "generated_at": "2026-12-17T10:00:00+00:00",
        "command": "extract",
        "graphify": {"version": "0.9.130", "git_revision": CORPUS_SHA},
        "repository": {
            "root": "/corpus", "revision": CORPUS_SHA, "corpus_fingerprint": "fp",
        },
        "publication": {"outcome": "promoted", "previous_graph_preserved": False},
        "artifacts": {"graph_json": "graphify-out/graph.json"},
    })
    receipt.update(overrides)
    return receipt


def test_legacy_v1_receipt_still_validates_and_loads(tmp_path):
    receipt = _legacy()
    assert rc.validate_receipt(receipt) == []
    assert rc.schema_version(receipt) == 1

    directory = tmp_path / rc.RECEIPTS_DIR
    directory.mkdir()
    (directory / rc.LATEST_RECEIPT).write_text(json.dumps(receipt), encoding="utf-8")
    assert rc.load_latest_receipt(tmp_path) == receipt


def test_v1_receipt_with_the_later_producer_spelling_is_readable():
    """The 0c72837f-era receipt was still called v1; legacy reading tolerates it."""
    receipt = _legacy()
    receipt.pop("command")
    receipt.pop("graphify")
    receipt["producer"] = {
        "tool": "graphify", "command": "extract", "version": "0.9.130",
        "git_revision": CORPUS_SHA,
    }
    assert rc.validate_receipt(receipt) == []


def test_v1_with_missing_core_fields_is_rejected():
    receipt = _legacy()
    receipt.pop("repository")
    assert any("repository" in error for error in rc.validate_receipt(receipt))


def test_unknown_schema_is_rejected_with_a_versioned_message():
    errors = rc.validate_receipt({"schema": "graphify.receipt/v9", "run_id": "x"})
    assert len(errors) == 1
    assert "graphify.receipt/v1" in errors[0] and "graphify.receipt/v2" in errors[0]
    assert rc.schema_version({"schema": "graphify.receipt/v9"}) == 0


def test_current_receipt_is_v2():
    receipt = rc.build_receipt(run_id="now-1")
    assert receipt["schema"] == rc.RECEIPT_SCHEMA == "graphify.receipt/v2"
    assert rc.schema_version(receipt) == 2
    assert rc.validate_receipt(receipt) == []


def test_migration_maps_fields_and_never_launders_the_corpus_revision():
    migrated = rc.migrate_receipt_v1_to_v2(_legacy())

    assert migrated["schema"] == rc.RECEIPT_SCHEMA
    assert migrated["producer"]["tool"] == "graphify"
    assert migrated["producer"]["command"] == "extract"
    assert migrated["producer"]["version"] == "0.9.130"
    # v1 stamped the CORPUS commit as the producer: it must not survive.
    assert migrated["producer"]["git_revision"] is None
    assert migrated["repository"]["revision"] == CORPUS_SHA
    assert migrated["details"]["migration"]["dropped_corpus_revision_as_producer"] == CORPUS_SHA
    # Legacy artifact strings become explicit provenance objects.
    assert migrated["artifacts"]["graph_json"] == {
        "path": "graphify-out/graph.json", "producer": "graphify", "status": "written",
    }
    assert rc.validate_receipt(migrated) == []


def test_migration_keeps_a_genuine_producer_revision():
    # A value differing from the corpus revision is real producer evidence.
    other = "b" * 40
    migrated = rc.migrate_receipt_v1_to_v2(_legacy())
    assert migrated["producer"]["git_revision"] is None
    legacy = _legacy(graphify={"version": "0.9.130", "git_revision": other})
    migrated = rc.migrate_receipt_v1_to_v2(legacy)
    assert migrated["producer"]["git_revision"] == other


def test_migration_preserves_v1_era_extra_fields_in_details():
    migrated = rc.migrate_receipt_v1_to_v2(_legacy(session="abc"))
    assert migrated["details"]["v1_extra"] == {"session": "abc"}


def test_only_v1_can_be_migrated():
    with pytest.raises(ValueError, match="not a graphify.receipt/v1"):
        rc.migrate_receipt_v1_to_v2(rc.build_receipt(run_id="v2"))
