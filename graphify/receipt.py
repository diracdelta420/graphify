"""Versioned experiment receipt (G14).

One JSON object per extraction run, shaped for the experiment platform's
generic adapters. The contract is explicit: every field of the template is
always present (``null`` when the value is unavailable), so a consumer never
has to guess whether a key is missing or unknown, and new fields are added
only under a new ``schema`` value.

The receipt is evidence, not orchestration: Graphify records what it did and
what it could measure. Scheduling, statistics and hypothesis progression stay
with PR-Agent Orchestrator (or whatever platform consumes these files).

Storage layout under the output directory::

    graphify-out/receipts/<run_id>.json   # every run, never rewritten
    graphify-out/receipts/latest.json     # copy of the newest run
"""
from __future__ import annotations

import json
import os
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

RECEIPT_SCHEMA = "graphify.receipt/v1"
RECEIPTS_DIR = "receipts"
LATEST_RECEIPT = "latest.json"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def new_run_id(now: datetime | None = None) -> str:
    """Sortable, process-local-unique run id (UTC timestamp + pid)."""
    stamp = (now or _utc_now()).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return f"{stamp}-{os.getpid()}"


def receipt_template() -> dict:
    """The full field contract, empty. Every key is always emitted."""
    return {
        "schema": RECEIPT_SCHEMA,
        "run_id": None,
        "generated_at": None,
        "command": None,
        "graphify": {
            "version": None,
            "git_revision": None,
        },
        "repository": {
            "root": None,
            "revision": None,
            "corpus_fingerprint": None,
        },
        "extraction": {
            "mode": None,
            "deep": None,
            "code_only": None,
            "backend": None,
            "model": None,
            "prompt_version": None,
            "schema_version": None,
        },
        "token_budgets": {
            "chunk_budget": None,
            "max_input_tokens": None,
            "max_output_tokens": None,
            "context_safety_margin": None,
            "max_retry_depth": None,
            "max_concurrency": None,
            "max_requests": None,
            "max_tokens": None,
            "max_retry_tokens": None,
            "max_duration_seconds": None,
        },
        "inventory": {
            "total": None,
            "code": None,
            "document": None,
            "paper": None,
            "image": None,
            "video": None,
        },
        "cache": {
            "ast_hits": None,
            "ast_misses": None,
            "semantic_hits": None,
            "semantic_misses": None,
        },
        "chunks": {
            "planned": None,
            "executed": None,
            "succeeded": None,
            "failed": None,
        },
        "slices": {
            "succeeded": None,
            "failed": None,
        },
        "retry_classifications": {},
        "inference": {
            "requests": None,
            "input_tokens": None,
            "output_tokens": None,
            "estimated_input_tokens": None,
            "estimated_output_tokens": None,
            "inference_seconds": None,
        },
        "timing": {
            "started_at": None,
            "finished_at": None,
            "wall_seconds": None,
        },
        "graph": {
            "nodes_before": None,
            "nodes_after": None,
            "edges_before": None,
            "edges_after": None,
            "added": None,
            "removed": None,
            "replaced": None,
            "identity_collisions": None,
            "provenance_violations": None,
            "rejected_records": None,
        },
        "coverage": {
            "files_dispatched": None,
            "files_covered": None,
            "files_partial": None,
            "files_uncovered": None,
            "ratio": None,
        },
        "publication": {
            "outcome": None,
            "reason": None,
            "previous_graph_preserved": None,
        },
        "artifacts": {},
        "limitations": [],
        "details": {},
    }


_SECTIONS = frozenset(k for k in receipt_template() if isinstance(receipt_template()[k], dict))


def build_receipt(
    *,
    run_id: str | None = None,
    generated_at: datetime | None = None,
    limitations: "list[str] | None" = None,
    details: "dict | None" = None,
    **sections,
) -> dict:
    """Assemble a receipt.

    Keyword arguments are top-level fields: scalars replace the template value,
    dict sections are deep-merged (so a caller can pass ``graph={"nodes_after":
    10}`` without repeating the rest), and ``limitations``/``details`` extend
    the template lists. Unknown fields raise ``ValueError`` - the contract is
    versioned, not open-ended.
    """
    receipt = receipt_template()
    receipt["run_id"] = run_id or new_run_id(generated_at)
    receipt["generated_at"] = _iso(generated_at or _utc_now())
    for key, value in sections.items():
        if key not in receipt:
            raise ValueError(
                f"unknown receipt field {key!r}; add it under a new schema "
                f"version instead of {RECEIPT_SCHEMA}"
            )
        if key in _SECTIONS and isinstance(value, dict):
            receipt[key].update(value)
        else:
            receipt[key] = value
    if limitations:
        receipt["limitations"] = list(dict.fromkeys(limitations))
    if details:
        receipt["details"].update(details)
    return receipt


def write_receipt(receipt: dict, out_dir: str | Path) -> Path:
    """Persist ``receipt`` under ``<out_dir>/receipts/`` and return its path.

    The per-run file is written once; ``latest.json`` is updated atomically to
    the same bytes so a reader always sees a complete receipt, never a partial
    write. A write failure is the caller's to report - receipts must not break
    an extraction run.
    """
    from graphify.paths import write_json_atomic

    directory = Path(out_dir) / RECEIPTS_DIR
    directory.mkdir(parents=True, exist_ok=True)
    run_id = str(receipt.get("run_id") or new_run_id())
    # run_id is embedded in a filename: keep it path-safe without changing it.
    safe = "".join(ch if ch.isalnum() or ch in "-_.TZ" else "_" for ch in run_id)
    path = directory / f"{safe}.json"
    write_json_atomic(path, receipt, indent=2, ensure_ascii=False)
    write_json_atomic(directory / LATEST_RECEIPT, receipt, indent=2, ensure_ascii=False)
    return path


def load_latest_receipt(out_dir: str | Path) -> dict | None:
    """The newest receipt written under ``out_dir``, or None."""
    path = Path(out_dir) / RECEIPTS_DIR / LATEST_RECEIPT
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def corpus_fingerprint(paths: "list[str] | set[str]") -> str:
    """Stable digest of WHICH files a run covers (not their contents).

    Contents are already tracked by the manifest hashes; the fingerprint names
    the corpus a receipt describes, so two runs can be compared only when
    they looked at the same set.
    """
    import hashlib

    joined = "\n".join(sorted(str(p) for p in paths))
    return hashlib.sha256(joined.encode("utf-8", "replace")).hexdigest()[:16]
