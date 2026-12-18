"""G08: repair only structurally complete but sloppy JSON.

Trailing commas and empty array slots are recoverable. A truncated response
is not repaired - the adaptive-retry layer owns truncation, and accepting a
half answer as complete is the failure this distinction prevents.
"""
from __future__ import annotations

from graphify.llm import _parse_llm_json


def test_trailing_comma_in_object_and_array_is_repaired():
    parsed = _parse_llm_json(
        '{"nodes":[{"id":"a","label":"A"},],"edges":[{"source":"a","target":"b","relation":"calls"},]}'
    )
    assert [n["id"] for n in parsed["nodes"]] == ["a"]
    assert parsed["edges"][0]["relation"] == "calls"


def test_empty_array_slot_and_doubled_comma_are_repaired():
    parsed = _parse_llm_json(
        '{"nodes":[,{"id":"a","label":"A"},,],"edges":[]}'
    )
    assert [n["id"] for n in parsed["nodes"]] == ["a"]


def test_truncated_response_is_not_fabricated_into_a_complete_one():
    parsed = _parse_llm_json('{"nodes":[{"id":"a","label":"A"}],"edges":[')
    # No extraction items are invented from the half-written tail.
    assert not parsed.get("nodes")
    assert not parsed.get("edges")


def test_valid_json_is_untouched():
    raw = '{"nodes":[{"id":"a"}],"edges":[],"hyperedges":[]}'
    assert _parse_llm_json(raw)["nodes"] == [{"id": "a"}]
