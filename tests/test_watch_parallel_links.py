"""The clustered update write must not replace canonical relationship records.

The in-memory simple graph is a projection: reciprocal calls and repeated call
sites between one pair collapse there. graph.json is the canonical record, so
the watch/update write has to preserve the raw links while still carrying the
edges only the build added (G04).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

_LLM_ENV_KEYS = (
    "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY",
    "MOONSHOT_API_KEY", "DEEPSEEK_API_KEY", "OLLAMA_BASE_URL",
    "AWS_PROFILE", "AWS_REGION", "AWS_DEFAULT_REGION", "AWS_ACCESS_KEY_ID",
)


def _run(project: Path) -> None:
    env = {k: v for k, v in os.environ.items() if k not in _LLM_ENV_KEYS}
    env["GRAPHIFY_BACKEND"] = "none"
    result = subprocess.run(
        [sys.executable, "-m", "graphify", "update", "."],
        cwd=project, capture_output=True, text=True, env=env,
    )
    assert result.returncode == 0, result.stderr


def _links(project: Path) -> tuple[list[dict], dict]:
    graph = json.loads((project / "graphify-out" / "graph.json").read_text(encoding="utf-8"))
    return graph.get("links", graph.get("edges", [])), graph


def test_update_preserves_reciprocal_and_repeated_call_sites(tmp_path):
    (tmp_path / "app.py").write_text(
        "def ping(n):\n"
        "    return pong(n - 1)\n"
        "\n"
        "def pong(n):\n"
        "    return ping(n - 1)\n"
        "\n"
        "def main():\n"
        "    a = ping(1)\n"
        "    b = ping(2)\n"
        "    return a + b\n",
        encoding="utf-8",
    )
    _run(tmp_path)
    links, graph = _links(tmp_path)

    pairs = {(e.get("source"), e.get("target"), e.get("relation")) for e in links}
    # Reciprocal calls keep both directions instead of collapsing into one.
    assert ("app_ping", "app_pong", "calls") in pairs, pairs
    assert ("app_pong", "app_ping", "calls") in pairs, pairs
    # Repeated call sites stay distinguishable (separate records or also_seen).
    main_records = [e for e in links if e.get("source") == "app_main" and e.get("relation") == "calls"]
    locations = {
        e.get("source_location") for e in main_records if e.get("source_location")
    } | {
        seen.get("source_location") for e in main_records for seen in e.get("also_seen", [])
        if isinstance(seen, dict)
    }
    assert {"L8", "L9"} <= locations, locations
    # The serialized flag agrees with the links so readers do not collapse them.
    assert graph.get("multigraph") is True
