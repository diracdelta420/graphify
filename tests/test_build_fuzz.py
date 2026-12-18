"""G16: build must not crash on arbitrary JSON-shaped extraction records.

The contract is deliberately narrow: records are dicts (non-dict entries are
reported by the caller instead), ids are hashable, and every other field can be
any JSON value a model might emit. Provenance normalisation and graph assembly
must coerce or skip, never raise.
"""
from __future__ import annotations

from hypothesis import HealthCheck, given, settings, strategies as st

from graphify.build import build_from_json

_scalar = (
    st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False, allow_infinity=False)
    | st.text(max_size=24)
)
_node = st.fixed_dictionaries(
    {"id": st.text(min_size=1, max_size=12)},
    optional={
        "label": _scalar,
        "source_file": st.text(max_size=24),
        "file_type": _scalar,
        "source_location": _scalar,
        "metadata": st.dictionaries(st.text(max_size=6), _scalar, max_size=3),
        "_origin": st.sampled_from(["ast", "semantic", None]),
    },
)
_edge = st.fixed_dictionaries(
    {"source": st.text(max_size=12), "target": st.text(max_size=12)},
    optional={
        "relation": _scalar,
        "confidence": _scalar,
        "source_file": st.text(max_size=24),
        "weight": _scalar,
        "also_seen": st.lists(st.dictionaries(st.text(max_size=6), _scalar, max_size=2), max_size=2),
    },
)


@settings(max_examples=120, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(nodes=st.lists(_node, max_size=6), edges=st.lists(_edge, max_size=6))
def test_build_never_crashes_on_json_shaped_records(nodes, edges):
    G = build_from_json(
        {"nodes": nodes, "edges": edges, "hyperedges": []}, dedup=False,
    )
    assert G.number_of_nodes() <= len(nodes)


@settings(max_examples=120, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(nodes=st.lists(_node, max_size=8), edges=st.lists(_edge, max_size=8))
def test_dedup_never_crashes_and_leaves_unique_identities(nodes, edges):
    from graphify.dedup import deduplicate_entities

    out_nodes, out_edges = deduplicate_entities(
        [dict(n) for n in nodes], [dict(e) for e in edges], communities={},
    )
    ids = [n["id"] for n in out_nodes]
    assert len(ids) == len(set(ids)), "dedup must leave one record per identity"
    assert isinstance(out_edges, list)
