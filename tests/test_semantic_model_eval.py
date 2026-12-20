"""The bounded real-model evaluation harness (G05-G08).

No model is called here: the plan, the local-only guard, the metric summary
and the budget plumbing are tested; --execute is exercised with a fake backend.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import semantic_model_eval as ev  # noqa: E402


def _corpus(tmp_path: Path) -> Path:
    root = tmp_path / "corpus"
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "guide.md").write_text("# Guide\n\nUses `Engine`.\n", encoding="utf-8")
    (root / "notes.txt").write_text("plain notes\n", encoding="utf-8")
    (root / "code.py").write_text("x = 1\n", encoding="utf-8")
    (root / ".hidden.md").write_text("# hidden\n", encoding="utf-8")
    return root


def test_corpus_is_deterministic_and_text_only(tmp_path):
    root = _corpus(tmp_path)
    files = ev.corpus_files(root)
    assert [f.relative_to(root).as_posix() for f in files] == ["docs/guide.md", "notes.txt"]


def test_corpus_digest_tracks_content(tmp_path):
    root = _corpus(tmp_path)
    first = ev.corpus_digest(ev.corpus_files(root), root)
    assert first == ev.corpus_digest(ev.corpus_files(root), root)
    (root / "notes.txt").write_text("changed\n", encoding="utf-8")
    assert ev.corpus_digest(ev.corpus_files(root), root) != first


@pytest.mark.parametrize("backend", ["kimi", "gemini", "claude", "deepseek", "bedrock"])
def test_cloud_backends_are_refused(backend):
    with pytest.raises(ValueError, match="local-only|not a local endpoint"):
        ev.assert_local_backend(backend)


def test_claude_cli_is_refused():
    with pytest.raises(ValueError, match="claude-cli"):
        ev.assert_local_backend("claude-cli")


def test_unknown_backend_is_refused():
    with pytest.raises(ValueError, match="unknown backend"):
        ev.assert_local_backend("nope")


def test_ollama_plan_is_local_and_bounded(tmp_path):
    root = _corpus(tmp_path)
    report = ev.plan(
        root, backend="ollama", model="m",
        max_requests=3, max_tokens=1000, max_seconds=60,
    )
    assert report["schema"] == ev.EVAL_SCHEMA
    assert report["mode"] == "dry-run"
    assert report["corpus"]["files"] == 2
    assert report["corpus"]["digest"]
    assert report["limits"] == {
        "max_requests": 3, "max_tokens": 1000, "max_seconds": 60,
        "chunk_budget": ev.EVAL_CHUNK_BUDGET, "max_concurrency": 1,
    }
    assert report["backend"]["base_url"].startswith("http://localhost")


def test_summary_reports_attribution_and_collisions(tmp_path):
    root = _corpus(tmp_path)
    files = ev.corpus_files(root)
    result = {
        "nodes": [
            {"id": "a", "source_file": str(files[0])},
            {"id": "b", "source_file": str(files[1]), "identity_collision_with": "x"},
            {"id": "c", "source_file": "elsewhere/other.md"},
            {"id": "d"},
        ],
        "edges": [{"source": "a", "target": "b"}],
        "hyperedges": [],
        "input_tokens": 100, "output_tokens": 20,
        "_retry_classifications": {"hollow_retry": 1},
    }
    budget = {"limits": {"max_requests": 2}, "used": {"requests": 1}, "exhausted": None}

    report = ev.summarize(files, result, budget, 1.5)

    assert report["result"]["nodes"] == 4
    assert report["result"]["edges"] == 1
    assert report["result"]["attributed_nodes"] == 2
    assert report["result"]["unattributed_nodes"] == 2
    assert report["result"]["attribution_ratio"] == 0.5
    assert report["result"]["identity_collisions"] == 1
    assert report["retry_classifications"] == {"hollow_retry": 1}
    assert report["tokens"] == {"input": 100, "output": 20}
    assert report["budget"] == budget
    assert report["elapsed_seconds"] == 1.5


def test_execute_passes_hard_budgets_to_the_extractor(tmp_path, monkeypatch):
    root = _corpus(tmp_path)
    files = ev.corpus_files(root)
    captured = {}

    def fake_extract(files_arg, **kwargs):
        captured["files"] = files_arg
        captured["kwargs"] = kwargs
        captured["budget"] = kwargs["budget"]
        return {"nodes": [], "edges": [], "hyperedges": [],
                "input_tokens": 0, "output_tokens": 0}

    monkeypatch.setattr("graphify.llm.extract_corpus_parallel", fake_extract)

    report = ev.execute(
        root, files, backend="ollama", model="m",
        max_requests=2, max_tokens=500, max_seconds=30,
    )

    budget = captured["budget"]
    assert budget.max_requests == 2
    assert budget.max_tokens == 500
    assert budget.max_seconds == 30
    assert captured["kwargs"]["token_budget"] == ev.EVAL_CHUNK_BUDGET
    assert captured["kwargs"]["max_concurrency"] == 1
    assert report["mode"] == "execute"
    assert report["result"]["valid_fragment"] is False


def test_main_dry_run_writes_the_plan(tmp_path):
    root = _corpus(tmp_path)
    out = tmp_path / "plan.json"
    rc = ev.main([
        "--corpus", str(root), "--dry-run", "--out", str(out),
    ])
    assert rc == 0
    plan = json.loads(out.read_text(encoding="utf-8"))
    assert plan["mode"] == "dry-run"


def test_main_refuses_a_cloud_backend(tmp_path, capsys):
    root = _corpus(tmp_path)
    assert ev.main(["--corpus", str(root), "--backend", "kimi"]) == 2
    assert "local-only" in capsys.readouterr().err or "not a local endpoint" in capsys.readouterr().err
