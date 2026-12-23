#!/usr/bin/env python3
"""Bounded real-model evaluation harness for semantic extraction (G05-G08).

Runs a FROZEN corpus through the semantic extractor with hard campaign budgets
and reports quality/cost signals without writing into a production graph:

- valid-fragment rate: chunks that produced at least one graph item;
- attribution accuracy: nodes whose source_file is one of the dispatched files;
- identity collisions: records carrying identity_collision_with;
- retry classifications (truncation, overflow, timeout, hollow, ...);
- tokens in/out, wall time and the budget snapshot.

Safety: dry-run by default, local backends only (a cloud endpoint is refused -
the overnight contract forbids paid services), no cache reuse unless asked, and
the output is a standalone JSON report, never a graph rewrite.

Usage:
    python scripts/semantic_model_eval.py --corpus tests/fixtures --dry-run
    python scripts/semantic_model_eval.py --corpus <dir> --backend ollama \
        --model qwen2.5-coder:7b --execute --out .work/model-eval.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

EVAL_SCHEMA = "graphify.model-eval/v1"
EVAL_SUFFIXES = (".md", ".txt", ".rst", ".mdx")
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
# One request's input cap: keeps a single prompt inside a small local context.
EVAL_CHUNK_BUDGET = 4096


def classify_corpus(root: Path) -> dict:
    """Which supplied files the evaluator includes, and why the rest are not.

    Semantic extraction evaluates text documents, so code/binary/hidden files
    are intentionally excluded - but the plan must SAY so instead of silently
    turning six supplied files into two inputs.
    """
    root = Path(root)
    included: list[Path] = []
    excluded: list[dict] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if any(part.startswith(".") for part in path.relative_to(root).parts):
            excluded.append({"path": rel, "reason": "hidden path"})
        elif path.suffix.lower() not in EVAL_SUFFIXES:
            excluded.append({
                "path": rel,
                "reason": f"suffix {path.suffix.lower() or '(none)'} is not a text document",
            })
        else:
            included.append(path)
    return {"included": included, "excluded": excluded}


def corpus_files(root: Path) -> list[Path]:
    """Deterministic frozen corpus: text documents only, sorted, no hidden dirs."""
    return classify_corpus(root)["included"]


def corpus_digest(files: list[Path], root: Path) -> str:
    """Content digest: the evaluation is only comparable on identical bytes."""
    import hashlib

    digest = hashlib.sha256()
    for path in files:
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()[:16]


def assert_local_backend(backend: str) -> str:
    """Return the backend's base URL, refusing a non-local endpoint.

    The evaluation must never reach a paid service overnight. ``claude-cli`` is
    refused too: it shells out to a CLI whose endpoint is not inspectable here.
    """
    from graphify.llm import BACKENDS

    if backend not in BACKENDS:
        raise ValueError(f"unknown backend {backend!r}; choose from {sorted(BACKENDS)}")
    if backend == "claude-cli":
        raise ValueError(
            "claude-cli is refused: its endpoint is not inspectable, so a "
            "local-only evaluation cannot be guaranteed"
        )
    base_url = str(BACKENDS[backend].get("base_url") or "")
    host = (urlparse(base_url).hostname or "").lower()
    if host not in LOCAL_HOSTS:
        raise ValueError(
            f"backend {backend!r} points at {host or base_url!r}, not a local "
            "endpoint; this evaluation is local-only (no paid services)"
        )
    return base_url


def plan(
    root: Path,
    *,
    backend: str,
    model: str | None,
    max_requests: int,
    max_tokens: int,
    max_seconds: float,
) -> dict:
    """The bounded evaluation plan, printed by --dry-run."""
    from graphify.llm import (
        _completion_ceiling,
        _request_input_budget,
        _resolve_context_window,
        _resolve_semantic_concurrency,
    )

    classified = classify_corpus(root)
    files = classified["included"]
    base_url = assert_local_backend(backend)
    window = _resolve_context_window(backend)
    return {
        "schema": EVAL_SCHEMA,
        "mode": "dry-run",
        "corpus": {
            "root": str(root),
            "files": len(files),
            "digest": corpus_digest(files, root) if files else None,
            "included": [f.relative_to(root).as_posix() for f in files],
            "excluded": classified["excluded"],
        },
        "backend": {"name": backend, "model": model, "base_url": base_url},
        "context": {
            "window": window,
            "input_budget": _request_input_budget(backend, model),
            "completion_ceiling": _completion_ceiling(backend),
            "concurrency": _resolve_semantic_concurrency(backend, 1),
        },
        "limits": {
            "max_requests": max_requests,
            "max_tokens": max_tokens,
            "max_seconds": max_seconds,
            "chunk_budget": EVAL_CHUNK_BUDGET,
            "max_concurrency": 1,
        },
        "would_call_model": bool(files),
    }


def summarize(
    files: list[Path],
    result: dict,
    budget_snapshot: dict,
    elapsed: float,
    *,
    root: Path | None = None,
) -> dict:
    """Quality/cost signals of one bounded evaluation run.

    ``root`` is the corpus root that relative ``source_file`` values are
    anchored to - never the process CWD (the extraction reports paths relative
    to the corpus, and the evaluator may run from anywhere).
    """
    root_files = {str(path.resolve()) for path in files}
    nodes = [n for n in result.get("nodes", []) if isinstance(n, dict)]
    edges = [e for e in result.get("edges", []) if isinstance(e, dict)]
    anchor = Path(root) if root is not None else Path.cwd()

    def resolved(value) -> str:
        path = Path(str(value))
        if not path.is_absolute():
            path = anchor / path
        try:
            return str(path.resolve())
        except (OSError, RuntimeError):
            return str(path)

    attributed = [n for n in nodes if n.get("source_file") and resolved(n["source_file"]) in root_files]
    collisions = [n for n in nodes if n.get("identity_collision_with")]
    finish_reasons = budget_snapshot.get("finish_reasons") or {}
    valid_fragment = bool(nodes or edges)
    exhausted = budget_snapshot.get("exhausted")
    status = (
        "budget_exhausted" if exhausted
        else "hollow" if not valid_fragment
        else "complete"
    )
    return {
        "schema": EVAL_SCHEMA,
        "mode": "execute",
        "status": status,
        "corpus": {"root": str(root) if root is not None else None, "files": len(files)},
        "result": {
            "nodes": len(nodes),
            "edges": len(edges),
            "hyperedges": len(result.get("hyperedges", []) or []),
            "valid_fragment": valid_fragment,
            "attributed_nodes": len(attributed),
            "unattributed_nodes": len(nodes) - len(attributed),
            "attribution_ratio": round(len(attributed) / len(nodes), 4) if nodes else None,
            "identity_collisions": len(collisions),
        },
        "retry_classifications": result.get("_retry_classifications") or {},
        "completion": {
            "finish_reasons": finish_reasons,
            "hollow_responses": int(finish_reasons.get("hollow", 0)),
            "truncated_responses": int(finish_reasons.get("length", 0)),
        },
        "tokens": {
            "input": result.get("input_tokens", 0),
            "output": result.get("output_tokens", 0),
        },
        "budget": budget_snapshot,
        "elapsed_seconds": round(elapsed, 3),
    }


def execute(
    root: Path,
    files: list[Path],
    *,
    backend: str,
    model: str | None,
    max_requests: int,
    max_tokens: int,
    max_seconds: float,
    max_concurrency: int = 1,
) -> dict:
    """Run the bounded evaluation through the real extraction path."""
    from graphify import llm

    assert_local_backend(backend)
    budget = llm._RunBudget(
        max_requests=max_requests, max_tokens=max_tokens, max_seconds=max_seconds,
    )
    started = time.monotonic()
    result = llm.extract_corpus_parallel(
        files,
        backend=backend,
        model=model,
        root=root,
        token_budget=EVAL_CHUNK_BUDGET,
        max_concurrency=max_concurrency,
        budget=budget,
        cache_root=root / ".eval-cache",
    )
    return summarize(
        files, result, budget.snapshot(), time.monotonic() - started, root=root,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", required=True, help="frozen corpus directory")
    parser.add_argument("--backend", default="ollama")
    parser.add_argument("--model", default=None)
    parser.add_argument("--execute", action="store_true",
                        help="actually call the model (default: dry-run plan)")
    parser.add_argument("--dry-run", action="store_true",
                        help="explicit form of the default: print the plan only")
    parser.add_argument("--out", default=None, help="write the JSON report here")
    parser.add_argument("--json", action="store_true", help="print JSON")
    parser.add_argument("--max-requests", type=int, default=8)
    parser.add_argument("--max-tokens", type=int, default=20_000)
    parser.add_argument("--max-seconds", type=float, default=300.0)
    parser.add_argument("--context-window", type=int, default=None,
                        help="model context window (GRAPHIFY_CONTEXT_WINDOW)")
    parser.add_argument("--max-output-tokens", type=int, default=None,
                        help="completion ceiling incl. reasoning (GRAPHIFY_MAX_OUTPUT_TOKENS)")
    parser.add_argument("--reasoning-effort", default=None,
                        help="minimal|low|medium|high|none (GRAPHIFY_REASONING_EFFORT)")
    parser.add_argument("--concurrency", type=int, default=1,
                        help="semantic chunks in flight (default 1 for a shared local server)")
    args = parser.parse_args(argv)

    if args.context_window is not None:
        if args.context_window <= 0:
            print("error: --context-window must be positive", file=sys.stderr)
            return 2
        os.environ["GRAPHIFY_CONTEXT_WINDOW"] = str(args.context_window)
    if args.max_output_tokens is not None:
        if args.max_output_tokens <= 0:
            print("error: --max-output-tokens must be positive", file=sys.stderr)
            return 2
        os.environ["GRAPHIFY_MAX_OUTPUT_TOKENS"] = str(args.max_output_tokens)
    if args.reasoning_effort is not None:
        os.environ["GRAPHIFY_REASONING_EFFORT"] = args.reasoning_effort
    if args.concurrency <= 0:
        print("error: --concurrency must be positive", file=sys.stderr)
        return 2

    root = Path(args.corpus).resolve()
    if not root.is_dir():
        print(f"error: corpus directory not found: {root}", file=sys.stderr)
        return 2
    for name, value in (("--max-requests", args.max_requests),
                       ("--max-tokens", args.max_tokens),
                       ("--max-seconds", args.max_seconds)):
        if value <= 0:
            print(f"error: {name} must be positive", file=sys.stderr)
            return 2
    files = corpus_files(root)
    try:
        if not args.execute or args.dry_run:
            report = plan(
                root, backend=args.backend, model=args.model,
                max_requests=args.max_requests, max_tokens=args.max_tokens,
                max_seconds=args.max_seconds,
            )
        else:
            report = execute(
                root, files, backend=args.backend, model=args.model,
                max_requests=args.max_requests, max_tokens=args.max_tokens,
                max_seconds=args.max_seconds, max_concurrency=args.concurrency,
            )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    text = json.dumps(report, indent=2)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text + "\n", encoding="utf-8")
    print(text if args.json or not args.out else f"wrote {args.out}")
    if args.execute and not args.dry_run and report.get("status") != "complete":
        # An incomplete or hollow run is not a success: the caller (campaign
        # automation) must see a non-zero exit, not just a JSON field.
        print(
            f"error: evaluation incomplete (status={report.get('status')}, "
            f"budget={report.get('budget', {}).get('exhausted')})",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
