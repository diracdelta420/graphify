"""An extractor/schema change must invalidate unchanged files on `extract`.

The AST cache is namespaced by extractor version + schema + grammar, but
manifest.json only tracks content hashes: after an upgrade every source is
"unchanged" and the incremental gate skipped it forever, so the graph kept the
old extractor's output. `watch`/`update` already compare a build-state epoch;
`extract` now re-queues files whose current-schema cache entry is missing.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

_LLM_ENV_KEYS = (
    "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY",
    "MOONSHOT_API_KEY", "DEEPSEEK_API_KEY", "OLLAMA_BASE_URL",
)


def _run(project: Path) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k not in _LLM_ENV_KEYS}
    env["GRAPHIFY_BACKEND"] = "none"
    return subprocess.run(
        [sys.executable, "-m", "graphify", "extract", ".", "--code-only", "--no-cluster"],
        cwd=project, capture_output=True, text=True, env=env,
    )


def _ast_entries(project: Path) -> list[Path]:
    cache = project / "graphify-out" / "cache" / "ast"
    return sorted(cache.rglob("*.json")) if cache.is_dir() else []


def test_missing_current_schema_cache_entry_requeues_unchanged_file(tmp_path):
    (tmp_path / "app.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    first = _run(tmp_path)
    assert first.returncode == 0, first.stderr
    entries = _ast_entries(tmp_path)
    assert entries, "first run should populate the AST cache"

    # Simulate a schema/extractor bump: old entries are no longer consulted.
    for entry in entries:
        entry.unlink()

    second = _run(tmp_path)
    assert second.returncode == 0, second.stderr
    assert "prior extraction is stale" in second.stdout, second.stdout
    assert _ast_entries(tmp_path), "the re-queued file should be extracted and cached again"


def test_warm_incremental_run_does_not_requeue(tmp_path):
    (tmp_path / "app.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    assert _run(tmp_path).returncode == 0

    second = _run(tmp_path)
    assert second.returncode == 0, second.stderr
    assert "prior extraction is stale" not in second.stdout, second.stdout
