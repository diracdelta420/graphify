"""Producer identity is the Graphify implementation, never the corpus.

The two revisions in a receipt answer different questions:
``repository.revision`` is the corpus commit, ``producer.git_revision`` is the
tool commit. These tests use separate producer and corpus repositories, a
non-Git corpus, an installed package and a frozen archive.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from graphify.provenance import producer_identity

REPO = Path(__file__).resolve().parents[1]
FAKE_SHA = "0123456789abcdef0123456789abcdef01234567"


def _git(path: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(path), *args],
        capture_output=True, text=True, check=True,
    )
    return result.stdout.strip()


def _commit(path: Path, message: str) -> str:
    _git(path, "init", "-q")
    _git(path, "add", "-A")
    _git(
        path, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
        "commit", "-qm", message,
    )
    return _git(path, "rev-parse", "HEAD")


def _tool_checkout(tmp_path: Path) -> tuple[Path, str]:
    tool = tmp_path / "graphify-tool"
    (tool / "graphify").mkdir(parents=True)
    (tool / "graphify" / "__init__.py").write_text("", encoding="utf-8")
    return tool, _commit(tool, "tool revision")


def _corpus_repo(tmp_path: Path) -> tuple[Path, str]:
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "app.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    return corpus, _commit(corpus, "corpus revision")


def test_producer_revision_is_the_tool_checkout_not_the_corpus(tmp_path, monkeypatch):
    tool, tool_rev = _tool_checkout(tmp_path)
    corpus, corpus_rev = _corpus_repo(tmp_path)
    assert tool_rev != corpus_rev

    identity = producer_identity(package_dir=tool / "graphify", version="0.9.130")

    assert identity == {
        "tool": "graphify", "version": "0.9.130",
        "git_revision": tool_rev, "source": "checkout",
    }
    assert identity["git_revision"] != corpus_rev
    # CWD must never influence the answer (#2316).
    monkeypatch.chdir(corpus)
    assert producer_identity(package_dir=tool / "graphify")["git_revision"] == tool_rev


def test_non_git_corpus_does_not_null_the_producer(tmp_path, monkeypatch):
    tool, tool_rev = _tool_checkout(tmp_path)
    plain = tmp_path / "plain-corpus"
    plain.mkdir()
    (plain / "notes.md").write_text("# notes\n", encoding="utf-8")
    monkeypatch.chdir(plain)

    identity = producer_identity(package_dir=tool / "graphify", version="0.9.130")

    assert identity["git_revision"] == tool_rev
    assert identity["source"] == "checkout"


def _installed_package(base: Path, direct_url: dict | None) -> Path:
    site = base / "venv" / "lib" / "python3.13" / "site-packages"
    package = site / "graphify"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    dist_info = site / "graphifyy-0.9.130.dist-info"
    dist_info.mkdir()
    if direct_url is not None:
        (dist_info / "direct_url.json").write_text(json.dumps(direct_url), encoding="utf-8")
    return package


def test_installed_package_uses_pep610_vcs_commit(tmp_path):
    package = _installed_package(
        tmp_path, {"url": "https://example.invalid/graphify.git",
                   "vcs_info": {"vcs": "git", "commit_id": FAKE_SHA}},
    )
    identity = producer_identity(package_dir=package, version="0.9.130")
    assert identity["git_revision"] == FAKE_SHA
    assert identity["source"] == "vcs-install"


def test_installed_package_inside_a_git_project_does_not_borrow_its_revision(tmp_path):
    """The .venv's project repository must never become the producer."""
    project = tmp_path / "some-project"
    project.mkdir()
    (project / "readme.md").write_text("x\n", encoding="utf-8")
    project_rev = _commit(project, "project revision")
    package = _installed_package(project / ".venv", None)

    identity = producer_identity(package_dir=package, version="0.9.130")

    assert identity["git_revision"] is None
    assert identity["source"] == "installed"
    assert identity["git_revision"] != project_rev


def test_frozen_archive_without_metadata_reports_no_revision(tmp_path):
    package = _installed_package(
        tmp_path, {"url": "file:///downloads/graphifyy-0.9.130.tar.gz",
                   "archive_info": {"hash": "sha256=deadbeef"}},
    )
    identity = producer_identity(package_dir=package, version="0.9.130")
    assert identity["git_revision"] is None
    assert identity["source"] == "archive"


def test_git_archive_export_uses_the_embedded_node(tmp_path):
    tool = tmp_path / "frozen"
    (tool / "graphify").mkdir(parents=True)
    (tool / "graphify" / "__init__.py").write_text("", encoding="utf-8")
    (tool / ".git_archival.txt").write_text(
        f"node: {FAKE_SHA}\nnode-date: 2026-12-20T00:00:00+00:00\n", encoding="utf-8",
    )
    identity = producer_identity(package_dir=tool / "graphify", version="0.9.130")
    assert identity["git_revision"] == FAKE_SHA
    assert identity["source"] == "archive"


def test_extract_receipt_attributes_both_revisions(tmp_path):
    """End-to-end: a Git corpus different from the Graphify checkout."""
    corpus, corpus_rev = _corpus_repo(tmp_path)
    out = tmp_path / "out"
    env = {
        "PATH": "/usr/bin:/bin",
        "HOME": str(tmp_path),
        "GRAPHIFY_BACKEND": "none",
    }
    result = subprocess.run(
        [sys.executable, "-m", "graphify", "extract", str(corpus),
         "--code-only", "--no-cluster", "--max-workers", "1", "--out", str(out)],
        cwd=str(tmp_path), capture_output=True, text=True, env=env,
    )
    assert result.returncode == 0, result.stderr
    receipt = json.loads(
        (out / "graphify-out" / "receipts" / "latest.json").read_text(encoding="utf-8")
    )
    tool_rev = _git(REPO, "rev-parse", "HEAD")
    assert receipt["schema"] == "graphify.receipt/v2"
    assert receipt["repository"]["revision"] == corpus_rev
    assert receipt["producer"]["git_revision"] == tool_rev
    assert receipt["producer"]["git_revision"] != receipt["repository"]["revision"]
    assert receipt["producer"]["source"] == "checkout"
