#!/usr/bin/env python3
"""Retrieval benchmark for a built Graphify graph (G11/AC18).

Runs a fixed, reviewed case set against any graph.json and reports the four
metrics the specification asks for:

- recall@K    - fraction of expected evidence groups found in the top K seeds
- precision@K - fraction of the top K seeds that are relevant
- MRR         - reciprocal rank of the first relevant seed
- token overhead - tokens returned by the real query answer divided by a
  minimal citation cost (the expected nodes' labels + source paths)

Expected evidence is described by SOURCE PATH GLOBS (plus optional label
substrings), never by node ids: ids carry extractor salting and change across
rebuilds, while a file and a symbol name are the stable facts a reviewer writes.

Usage:
    python scripts/retrieval_benchmark.py [--graph graphify-out/graph.json]
                                          [--k 10] [--json]
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import sys
from pathlib import Path

# Reviewed against the graphify repository itself (a fixed, non-sensitive
# corpus). Each case names the files a correct answer must point at.
DEFAULT_CASES = [
    {"question": "where is normalize_id defined",
     "files": ["graphify/ids.py"], "labels": ["normalize_id"]},
    {"question": "where is build_from_json implemented",
     "files": ["graphify/build.py"], "labels": ["build_from_json"]},
    {"question": "what calls build_from_json",
     "files": ["graphify/build.py"], "labels": ["build"]},
    {"question": "what does build_from_json call",
     "files": ["graphify/build.py"],
     "labels": ["_fold_also_seen", "norm_source_file", "hashable", "edge_data"]},
    {"question": "which tests exercise deduplicate_entities",
     "files": ["tests/test_dedup.py"]},
    {"question": "where is the AST cache schema defined",
     "files": ["graphify/cache.py"]},
    {"question": "how does extract_corpus_parallel work",
     "files": ["graphify/llm.py"]},
    {"question": "what is affected if normalize_id changes",
     "files": ["graphify/ids.py", "graphify/build.py"]},
    {"question": "what is the application entry point",
     "files": ["pyproject.toml"]},
    {"question": "where is semantic source attribution validated",
     "files": ["graphify/llm.py"]},
]


def _relevant(node_id: str, data: dict, case: dict) -> bool:
    """File-level relevance for precision/MRR.

    Every node from an expected file is relevant context, so labels are not
    applied here; ``_group_hit`` uses them to require that the *specific*
    expected evidence (a symbol, not just its file) was recalled.
    """
    source = str(data.get("source_file") or "").replace("\\", "/")
    if not source:
        return False
    return any(fnmatch.fnmatch(source, pattern) for pattern in case["files"])


def _group_hit(case: dict, ranked_data: list[dict]) -> int:
    """How many expected evidence groups the ranking covers."""
    patterns = case["files"]
    labels = [str(part).lower() for part in case.get("labels") or []]
    hits = 0
    for pattern in patterns:
        for data in ranked_data:
            source = str(data.get("source_file") or "").replace("\\", "/")
            if not fnmatch.fnmatch(source, pattern):
                continue
            if labels and not any(p in str(data.get("label") or "").lower() for p in labels):
                continue
            hits += 1
            break
    return hits


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def run(
    graph_path: Path, cases: list[dict], k: int, *,
    use_intent: bool = True, use_entry: bool = True,
) -> dict:
    from graphify.serve import (
        _entry_point_priority,
        _intent_priority,
        _query_graph_text,
        _query_path_weight,
        _query_terms,
        _read_graph,
        _score_query,
        _search_tokens,
        _QUERY_WHY_WORDS,
    )

    G = _read_graph(str(graph_path))
    rows = []
    for case in cases:
        terms = _query_terms(case["question"])
        why = bool(set(_search_tokens(case["question"])) & _QUERY_WHY_WORDS)
        priority: dict[str, float] = {}
        if use_entry:
            priority.update(_entry_point_priority(G, terms))
        if use_intent:
            for nid, bonus in _intent_priority(G, terms, case["question"]).items():
                priority[nid] = priority.get(nid, 0.0) + bonus
        ranked = _score_query(
            G, terms, collect_per_term_seeds=False,
            path_weight=_query_path_weight(terms, rationale_intent=why),
            priority_ids=priority,
        ).ranked
        top = [nid for _score, nid in ranked[:k]]
        top_data = [G.nodes[nid] for nid in top]
        first = next(
            (rank for rank, data in enumerate(top_data, 1) if _relevant("", data, case)),
            None,
        )
        expected_groups = len(case["files"])
        answer = _query_graph_text(
            G, case["question"], mode="bfs", depth=2, token_budget=2000,
        )
        answer_tokens = _estimate_tokens(answer)
        ideal_tokens = sum(
            _estimate_tokens(
                f"{data.get('label', '')} {data.get('source_file', '')}"
            )
            for data in top_data if _relevant("", data, case)
        ) or 1
        rows.append({
            "question": case["question"],
            "recall_at_k": round(_group_hit(case, top_data) / expected_groups, 3),
            "precision_at_k": round(
                sum(1 for data in top_data if _relevant("", data, case)) / max(len(top), 1), 3
            ),
            "rr": round(1.0 / first, 3) if first else 0.0,
            "answer_tokens": answer_tokens,
            "token_overhead": round(answer_tokens / ideal_tokens, 2),
            "first_relevant_rank": first,
        })
    count = len(rows) or 1
    return {
        "graph": str(graph_path),
        "nodes": G.number_of_nodes(),
        "edges": G.number_of_edges(),
        "k": k,
        "cases": rows,
        "mean_recall_at_k": round(sum(r["recall_at_k"] for r in rows) / count, 3),
        "mean_precision_at_k": round(sum(r["precision_at_k"] for r in rows) / count, 3),
        "mrr": round(sum(r["rr"] for r in rows) / count, 3),
        "mean_answer_tokens": round(sum(r["answer_tokens"] for r in rows) / count, 1),
        "mean_token_overhead": round(sum(r["token_overhead"] for r in rows) / count, 2),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph", default="graphify-out/graph.json")
    parser.add_argument("--cases", help="JSON file with a list of cases")
    parser.add_argument("--k", type=int, default=10)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--no-intent", action="store_true",
                        help="disable relational-intent promotion (A/B)")
    parser.add_argument("--no-entry", action="store_true",
                        help="disable packaging entry-point priority (A/B)")
    args = parser.parse_args(argv)

    graph_path = Path(args.graph)
    if not graph_path.is_file():
        print(f"error: graph not found: {graph_path}", file=sys.stderr)
        return 2
    cases = DEFAULT_CASES
    if args.cases:
        loaded = json.loads(Path(args.cases).read_text(encoding="utf-8"))
        if not isinstance(loaded, list) or not loaded:
            print("error: --cases must hold a non-empty JSON list", file=sys.stderr)
            return 2
        cases = loaded
    result = run(
        graph_path, cases, max(1, args.k),
        use_intent=not args.no_intent, use_entry=not args.no_entry,
    )
    if args.json:
        print(json.dumps(result, indent=2))
        return 0
    print(
        f"Retrieval benchmark: {result['graph']} "
        f"({result['nodes']} nodes, {result['edges']} edges, K={result['k']})"
    )
    for row in result["cases"]:
        print(
            f"  recall@K={row['recall_at_k']:.2f} "
            f"precision@K={row['precision_at_k']:.2f} rr={row['rr']:.2f} "
            f"tokens={row['answer_tokens']:>5} overhead={row['token_overhead']:>5.2f}  "
            f"{row['question']}"
        )
    print(
        f"mean recall@K={result['mean_recall_at_k']:.3f} "
        f"precision@K={result['mean_precision_at_k']:.3f} MRR={result['mrr']:.3f} "
        f"answer_tokens={result['mean_answer_tokens']} "
        f"token_overhead={result['mean_token_overhead']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
