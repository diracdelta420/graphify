"""Versioned experiment receipt (G14).

One JSON object per extraction run, shaped for the experiment platform's
generic adapters. The contract is explicit and validated: every field of the
template is always present (``null`` when the value is unavailable), unknown
fields are rejected, and :func:`validate_receipt` is the single consumer-side
check for shape, types and enum values. New fields are added only under a new
``schema`` value.

The receipt is evidence, not orchestration: Graphify records what it did and
what it could measure. Scheduling, statistics and hypothesis progression stay
with PR-Agent Orchestrator (or whatever platform consumes these files).

Tool provenance is part of the contract:

- ``producer`` names the tool and revision that wrote the receipt;
- ``artifacts`` maps each output to ``{path, producer, status}`` so a consumer
  can tell a written artifact from a skipped or failed one;
- ``graph.origin_counts`` summarises where graph records came from
  (AST, semantic, external stub, unknown) so a downstream analysis can qualify
  its input without re-reading the graph.

Storage layout under the output directory::

    graphify-out/receipts/<run_id>.json   # every run, never rewritten
    graphify-out/receipts/latest.json     # copy of the newest run
"""
from __future__ import annotations

import json
import math
import os
import re
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

RECEIPT_SCHEMA_V1 = "graphify.receipt/v1"  # legacy shape, still readable
RECEIPT_SCHEMA = "graphify.receipt/v2"      # current shape
RECEIPTS_DIR = "receipts"
LATEST_RECEIPT = "latest.json"

# Publication outcomes are a closed vocabulary: a consumer must never guess
# whether an unqualified string means "written" or "refused".
PUBLICATION_OUTCOMES = frozenset({
    "promoted",
    "partial_promoted",
    "incomplete_promoted",
    "no_changes",
    "rejected",
    "failed",
    "previous_graph_preserved",
})

_ARTIFACT_STATUSES = frozenset({"written", "skipped", "failed"})
PRODUCER_SOURCES = frozenset({
    "checkout", "vcs-install", "archive", "installed", "unknown",
})
_RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def new_run_id(now: datetime | None = None) -> str:
    """Sortable, process-local-unique run id (UTC timestamp + pid)."""
    stamp = (now or _utc_now()).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return f"{stamp}-{os.getpid()}"


def artifact(path: str | Path, producer: str, status: str = "written") -> dict:
    """One artifact provenance record."""
    if status not in _ARTIFACT_STATUSES:
        raise ValueError(f"artifact status must be one of {sorted(_ARTIFACT_STATUSES)}")
    return {"path": str(path), "producer": producer, "status": status}


def receipt_template() -> dict:
    """The full field contract, empty. Every key is always emitted."""
    return {
        "schema": RECEIPT_SCHEMA,
        "run_id": None,
        "generated_at": None,
        "producer": {
            "tool": "graphify",
            "command": None,
            "version": None,
            "git_revision": None,
            # checkout | vcs-install | archive | installed | unknown
            "source": None,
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
            "capabilities": {
                "json_mode": None,
                "vision": None,
            },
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
            "origin_counts": {
                "ast": None,
                "semantic": None,
                "external": None,
                "unknown": None,
            },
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



def receipt_template_v1() -> dict:
    """The FROZEN legacy ``graphify.receipt/v1`` shape.

    Kept verbatim so receipts written before the v2 contract stay readable
    (HANDOFF-graphify-receipt-v1-field-break). Do not add fields here: a new
    field belongs to v2 (or a later schema).
    """
    return {
        "schema": RECEIPT_SCHEMA_V1,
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

def _sections() -> frozenset[str]:
    return frozenset(
        key for key, value in receipt_template().items() if isinstance(value, dict)
    )


def _deep_update(base: dict, extra: dict) -> dict:
    """Recursively merge ``extra`` into ``base`` (nested sections keep defaults)."""
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _deep_update(base[key], value)
        else:
            base[key] = value
    return base


def build_receipt(
    *,
    run_id: str | None = None,
    generated_at: datetime | None = None,
    limitations: "list[str] | None" = None,
    details: "dict | None" = None,
    **sections,
) -> dict:
    """Assemble and validate a receipt.

    Keyword arguments are top-level fields: scalars replace the template value,
    dict sections are deep-merged (so a caller can pass ``graph={"nodes_after":
    10}`` without repeating the rest), and ``limitations``/``details`` extend
    the template. Unknown fields raise ``ValueError`` - the contract is
    versioned, not open-ended - and so does an invalid assembled receipt.
    """
    receipt = receipt_template()
    receipt["run_id"] = run_id or new_run_id(generated_at)
    receipt["generated_at"] = _iso(generated_at or _utc_now())
    known_sections = _sections()
    for key, value in sections.items():
        if key not in receipt:
            raise ValueError(
                f"unknown receipt field {key!r}; add it under a new schema "
                f"version instead of {RECEIPT_SCHEMA}"
            )
        if key in known_sections and isinstance(value, dict):
            _deep_update(receipt[key], value)
        else:
            receipt[key] = value
    if limitations:
        receipt["limitations"] = list(dict.fromkeys(limitations))
    if details:
        _deep_update(receipt["details"], details)
    errors = validate_receipt(receipt)
    if errors:
        raise ValueError("invalid receipt: " + "; ".join(errors))
    return receipt


# ── consumer-side validation ─────────────────────────────────────────────────

def _json_scalar(value) -> bool:
    if value is None or isinstance(value, (str, bool, int)):
        return True
    return isinstance(value, float) and math.isfinite(value)


def _check_tree(expected: dict, actual, path: str, errors: list[str]) -> None:
    """Exact key set per section plus JSON-scalar checks for empty slots."""
    if not isinstance(actual, dict):
        errors.append(f"{path}: expected object, got {type(actual).__name__}")
        return
    if expected:  # a closed section; {} means an open map (details, artifacts)
        for key in actual:
            if key not in expected:
                child = f"{path}.{key}" if path else key
                errors.append(f"{child}: unknown field")
    for key, default in expected.items():
        child = f"{path}.{key}" if path else key
        if key not in actual:
            errors.append(f"{child}: missing")
            continue
        value = actual[key]
        if isinstance(default, dict):
            _check_tree(default, value, child, errors)
        elif isinstance(default, list):
            if not isinstance(value, list):
                errors.append(f"{child}: expected list")
        elif not _json_scalar(value):
            errors.append(f"{child}: expected a JSON scalar")


def _non_negative(value, path: str, errors: list[str]) -> None:
    if value is None:
        return
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        errors.append(f"{path}: expected a non-negative integer, got {value!r}")


def _validate_v1(receipt) -> list[str]:
    """Legacy v1 receipts stay READABLE, never re-tightened.

    v1 was frozen with ``command``/``graphify``; producers later drifted
    within v1 (a ``producer`` block), which is exactly why v2 exists. Both
    historical spellings are accepted, the old core fields are required, and
    unknown fields are tolerated: a consumer's job with legacy evidence is to
    read it, not to retroactively change a frozen contract.
    """
    errors: list[str] = []
    if not isinstance(receipt.get("run_id"), str) or not receipt["run_id"]:
        errors.append("run_id: missing")
    if "producer" in receipt:
        producer = receipt["producer"]
        if not isinstance(producer, dict) or producer.get("tool") != "graphify":
            errors.append("producer.tool: expected 'graphify'")
    else:
        if "command" not in receipt:
            errors.append("command: missing (legacy v1)")
        if not isinstance(receipt.get("graphify"), dict):
            errors.append("graphify: missing (legacy v1)")
    for key in ("repository", "extraction", "inventory", "publication"):
        if not isinstance(receipt.get(key), dict):
            errors.append(f"{key}: missing")
    try:
        json.dumps(receipt, allow_nan=False)
    except (TypeError, ValueError) as exc:
        errors.append(f"receipt is not JSON-serializable: {exc}")
    return errors


def validate_receipt(receipt) -> list[str]:
    """Consumer-side validation of one receipt. Returns [] when valid.

    Dispatches on ``schema``: the current v2 contract is strict (exact field
    set, types, enums), the legacy v1 contract is read leniently so evidence
    written before the v2 bump never becomes unreadable.
    """
    if not isinstance(receipt, dict):
        return [f"receipt: expected object, got {type(receipt).__name__}"]
    schema = receipt.get("schema")
    if schema == RECEIPT_SCHEMA:
        return _validate_v2(receipt)
    if schema == RECEIPT_SCHEMA_V1:
        return _validate_v1(receipt)
    return [
        f"schema: unsupported {schema!r} (expected {RECEIPT_SCHEMA!r} "
        f"or legacy {RECEIPT_SCHEMA_V1!r})"
    ]


def schema_version(receipt) -> int:
    """1 or 2 for a known receipt, 0 otherwise."""
    if not isinstance(receipt, dict):
        return 0
    return {RECEIPT_SCHEMA_V1: 1, RECEIPT_SCHEMA: 2}.get(receipt.get("schema"), 0)


def _validate_v2(receipt) -> list[str]:
    """Strict validation of the current v2 contract. Returns [] when valid.

    This is the single place that decides whether a file may be handed to an
    experiment adapter: exact schema string, exact field set (unknown fields are
    rejected so a producer cannot smuggle data past a consumer), JSON scalars
    only, and semantic checks for the fields whose meaning matters (run id,
    timestamps, closed enums, non-negative counts).
    """
    if not isinstance(receipt, dict):
        return [f"receipt: expected object, got {type(receipt).__name__}"]
    errors: list[str] = []
    _check_tree(receipt_template(), receipt, "", errors)
    if receipt.get("schema") != RECEIPT_SCHEMA:
        errors.append(f"schema: expected {RECEIPT_SCHEMA!r}, got {receipt.get('schema')!r}")
    run_id = receipt.get("run_id")
    if not isinstance(run_id, str) or not _RUN_ID_RE.match(run_id):
        errors.append(f"run_id: invalid {run_id!r}")
    generated = receipt.get("generated_at")
    if not isinstance(generated, str):
        errors.append("generated_at: expected an ISO-8601 string")
    else:
        try:
            datetime.fromisoformat(generated)
        except ValueError:
            errors.append(f"generated_at: not ISO-8601 ({generated!r})")
    producer = receipt.get("producer")
    if isinstance(producer, dict):
        if producer.get("tool") != "graphify":
            errors.append(f"producer.tool: expected 'graphify', got {producer.get('tool')!r}")
        source = producer.get("source")
        if source is not None and source not in PRODUCER_SOURCES:
            errors.append(f"producer.source: unknown {source!r}")
    publication = receipt.get("publication")
    if isinstance(publication, dict):
        outcome = publication.get("outcome")
        if outcome is not None and outcome not in PUBLICATION_OUTCOMES:
            errors.append(f"publication.outcome: unknown {outcome!r}")
    retries = receipt.get("retry_classifications")
    if isinstance(retries, dict):
        for kind, count in retries.items():
            if not isinstance(kind, str) or not isinstance(count, int) or count < 0:
                errors.append(f"retry_classifications.{kind}: expected a non-negative integer")
    for section in ("inference", "chunks", "slices", "cache", "inventory", "coverage", "graph"):
        value = receipt.get(section)
        if not isinstance(value, dict):
            continue
        for key, item in value.items():
            if isinstance(item, bool):
                errors.append(f"{section}.{key}: expected a number, got bool")
            elif isinstance(item, int):
                _non_negative(item, f"{section}.{key}", errors)
    timing = receipt.get("timing")
    if isinstance(timing, dict) and isinstance(timing.get("wall_seconds"), (int, float)):
        if timing["wall_seconds"] < 0:
            errors.append("timing.wall_seconds: must be >= 0")
    artifacts = receipt.get("artifacts")
    if isinstance(artifacts, dict):
        for name, entry in artifacts.items():
            if not isinstance(entry, dict):
                errors.append(f"artifacts.{name}: expected an artifact object")
                continue
            if set(entry) != {"path", "producer", "status"}:
                errors.append(f"artifacts.{name}: expected path/producer/status")
            elif entry.get("status") not in _ARTIFACT_STATUSES:
                errors.append(f"artifacts.{name}.status: unknown {entry.get('status')!r}")
    limitations = receipt.get("limitations")
    if isinstance(limitations, list) and not all(isinstance(x, str) for x in limitations):
        errors.append("limitations: expected strings")
    try:
        json.dumps(receipt, allow_nan=False)
    except (TypeError, ValueError) as exc:
        errors.append(f"receipt is not JSON-serializable: {exc}")
    return errors


def _merge_known(base: dict, extra: dict) -> None:
    """Deep-merge only keys the contract knows; extras are kept by the caller."""
    for key, value in extra.items():
        if key not in base:
            continue
        if isinstance(base[key], dict) and isinstance(value, dict):
            _merge_known(base[key], value)
        else:
            base[key] = value


def migrate_receipt_v1_to_v2(receipt: dict) -> dict:
    """Explicit, validated migration of a legacy v1 receipt to v2.

    The one field that is deliberately NOT promoted: v1's
    ``graphify.git_revision`` was the CORPUS revision (``_git_head(cwd=target)``),
    so copying it into ``producer.git_revision`` would launder the attribution
    bug into the new schema. It is dropped (and noted under
    ``details.migration``) unless it differs from ``repository.revision``, the
    only case where it can be evidence of something else.
    """
    if not isinstance(receipt, dict) or receipt.get("schema") != RECEIPT_SCHEMA_V1:
        raise ValueError(f"not a {RECEIPT_SCHEMA_V1} receipt")
    legacy_errors = _validate_v1(receipt)
    if legacy_errors:
        raise ValueError("invalid legacy receipt: " + "; ".join(legacy_errors))

    migrated = receipt_template()
    extras: dict = {}
    for key, value in receipt.items():
        if key in ("schema", "command", "graphify", "producer"):
            continue
        if key in migrated and isinstance(migrated[key], dict) and isinstance(value, dict):
            _merge_known(migrated[key], value)
        elif key in migrated:
            migrated[key] = value
        else:
            extras[key] = value

    old_graphify = receipt.get("graphify") if isinstance(receipt.get("graphify"), dict) else {}
    old_producer = receipt.get("producer") if isinstance(receipt.get("producer"), dict) else {}
    repository = receipt.get("repository") if isinstance(receipt.get("repository"), dict) else {}
    corpus_revision = repository.get("revision")
    claimed = old_producer.get("git_revision") or old_graphify.get("git_revision")
    producer_revision = claimed if claimed and claimed != corpus_revision else None
    migrated["producer"] = {
        "tool": "graphify",
        "command": old_producer.get("command") or receipt.get("command"),
        "version": old_producer.get("version") or old_graphify.get("version"),
        "git_revision": producer_revision,
        "source": old_producer.get("source") or ("checkout" if producer_revision else "unknown"),
    }

    artifacts: dict = {}
    for name, value in (receipt.get("artifacts") or {}).items():
        if isinstance(value, dict) and {"path", "producer", "status"} <= set(value):
            artifacts[name] = value
        else:
            artifacts[name] = {
                "path": str(value), "producer": "graphify", "status": "written",
            }
    migrated["artifacts"] = artifacts
    migrated["details"].setdefault("migration", {})["from"] = RECEIPT_SCHEMA_V1
    if claimed and producer_revision is None:
        migrated["details"]["migration"]["dropped_corpus_revision_as_producer"] = claimed
    if extras:
        migrated["details"].setdefault("v1_extra", {}).update(extras)

    errors = validate_receipt(migrated)
    if errors:
        raise ValueError("migrated receipt is invalid: " + "; ".join(errors))
    return migrated


def load_receipt(path: str | Path) -> dict | None:
    """Load and validate one receipt file; None when missing, corrupt or invalid."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if not validate_receipt(data) else None


def write_receipt(receipt: dict, out_dir: str | Path) -> Path:
    """Persist ``receipt`` under ``<out_dir>/receipts/`` and return its path.

    The per-run file is written once; ``latest.json`` is updated atomically to
    the same bytes so a reader always sees a complete receipt, never a partial
    write. An invalid receipt is refused here too: a consumer must never be
    handed a file this module itself would reject.
    """
    from graphify.paths import write_json_atomic

    errors = validate_receipt(receipt)
    if errors:
        raise ValueError("refusing to write an invalid receipt: " + "; ".join(errors))
    directory = Path(out_dir) / RECEIPTS_DIR
    directory.mkdir(parents=True, exist_ok=True)
    run_id = str(receipt.get("run_id"))
    # run_id is embedded in a filename: keep it path-safe without changing it.
    safe = "".join(ch if ch.isalnum() or ch in "-_.TZ" else "_" for ch in run_id)
    path = directory / f"{safe}.json"
    write_json_atomic(path, receipt, indent=2, ensure_ascii=False)
    write_json_atomic(directory / LATEST_RECEIPT, receipt, indent=2, ensure_ascii=False)
    return path


def load_latest_receipt(out_dir: str | Path) -> dict | None:
    """The newest VALID receipt under ``out_dir``, or None.

    Invalid files are reported on stderr once and treated as absent, so a
    consumer never acts on a half-written or schema-drifted receipt.
    """
    path = Path(out_dir) / RECEIPTS_DIR / LATEST_RECEIPT
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    errors = validate_receipt(data)
    if errors:
        import sys
        print(
            f"[graphify] warning: ignoring invalid receipt {path}: {errors[0]}",
            file=sys.stderr,
        )
        return None
    return data


def corpus_fingerprint(paths: "list[str] | set[str]") -> str:
    """Stable digest of WHICH files a run covers (not their contents).

    Contents are already tracked by the manifest hashes; the fingerprint names
    the corpus a receipt describes, so two runs can be compared only when
    they looked at the same set.
    """
    import hashlib

    joined = "\\n".join(sorted(str(p) for p in paths))
    return hashlib.sha256(joined.encode("utf-8", "replace")).hexdigest()[:16]
