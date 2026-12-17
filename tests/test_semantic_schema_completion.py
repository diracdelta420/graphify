"""G05: deterministic schema completion for compact model output.

A smaller model often omits fields every consumer needs. The parser fills the
safe ones instead of rejecting the fragment - but never invents identity or
claims verbatim evidence it does not have.
"""
from __future__ import annotations

from graphify.llm import _complete_fragment, _parse_llm_json


def test_missing_optional_fields_are_completed():
    parsed = _complete_fragment(_parse_llm_json(
        '{"nodes":[{"id":"pkg_a","source_file":"a.md"}],'
        '"edges":[{"source":"pkg_a","target":"pkg_b","relation":"references"}]}'
    ))
    node = parsed["nodes"][0]
    assert node["file_type"] == "concept"
    assert node["label"] == "pkg_a"
    edge = parsed["edges"][0]
    # Missing confidence must never read as verbatim evidence.
    assert edge["confidence"] == "INFERRED"
    assert edge["weight"] == 1.0


def test_explicit_values_are_preserved():
    parsed = _complete_fragment(_parse_llm_json(
        '{"nodes":[{"id":"n","label":"Name","file_type":"code","source_file":"a.py"}],'
        '"edges":[{"source":"n","target":"m","relation":"calls",'
        '"confidence":"EXTRACTED","weight":0.5}]}'
    ))
    assert parsed["nodes"][0]["label"] == "Name"
    assert parsed["nodes"][0]["file_type"] == "code"
    assert parsed["edges"][0]["confidence"] == "EXTRACTED"
    assert parsed["edges"][0]["weight"] == 0.5


def test_completion_does_not_resurrect_non_object_entries():
    parsed = _complete_fragment(_parse_llm_json(
        '{"nodes":[["not a node"],{"id":"ok","source_file":"a.md"}],'
        '"edges":["nope",{"source":"ok","target":"x","relation":"references"}]}'
    ))
    assert [n.get("id") for n in parsed["nodes"]] == ["ok"]
    assert len(parsed["edges"]) == 1
