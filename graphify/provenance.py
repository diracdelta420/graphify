"""Which Graphify implementation produced an artifact (G14 provenance).

A receipt has two revisions, and they answer different questions:

- ``repository.revision`` - the commit of the CORPUS that was extracted.
- ``producer.git_revision`` - the commit of the GRAPHIFY TOOL that did the
  extracting.

Conflating them made attribution impossible: a Git corpus stamped its own
commit as the producer, and a non-Git corpus stamped ``null`` even when
Graphify itself ran from a checkout.

Resolution is anchored to the package location (``graphify.__file__``), never
to the process CWD or the corpus - the same rule issue #2316 established for
graph writing. Supported layouts:

- **source checkout** - walk up from the package to the checkout root (a
  ``.git`` directory or worktree file) and read its ``HEAD``;
- **installed package** - read PEP 610 ``direct_url.json`` from the sibling
  ``graphifyy-*.dist-info``; a VCS install yields ``vcs_info.commit_id``;
- **frozen source archive** - a ``.git_archival.txt`` embedded by
  ``git archive`` (``$Format`` export-subst) yields the archived commit; a
  plain sdist/archive yields no revision and is reported as such;
- **unknown** - no checkout, no metadata: revision is ``None`` and the
  ``source`` says why, instead of borrowing the corpus revision.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

# A revision is reported only when it is a full object name; a short or
# symbolic value would not be reproducible evidence.
_REVISION_RE = re.compile(r"^[0-9a-f]{40}(?:[0-9a-f]{24})?$")

_ARCHIVAL_NAMES = (".git_archival.txt", "git_archival.txt")
_ARCHIVAL_KEYS = ("node", "commit", "node-id", "commit-id")


def _valid_revision(value) -> str | None:
    text = str(value or "").strip().lower()
    return text if _REVISION_RE.match(text) else None


def _git_revision(path: Path) -> str | None:
    """HEAD of the repository containing ``path``, or None.

    ``cwd`` is the repository, never the corpus; ``--show-toplevel`` guards
    against a parent repository when the package is installed outside a
    checkout.
    """
    import subprocess

    try:
        result = subprocess.run(
            ["git", "rev-parse", "--show-toplevel", "HEAD"],
            cwd=str(path), stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    if len(lines) < 2:
        return None
    toplevel, revision = lines[-2], lines[-1]
    try:
        # The package must live inside the checkout we are claiming, not merely
        # under some parent repository of the install location.
        Path(path).resolve().relative_to(Path(toplevel).resolve())
    except (OSError, ValueError):
        return None
    return _valid_revision(revision)


_INSTALL_BOUNDARIES = ("site-packages", "dist-packages")


def _checkout_root(package_dir: Path, max_depth: int = 6) -> Path | None:
    current = package_dir
    for _ in range(max_depth):
        # An installed package lives inside some project's .venv; the project's
        # own .git must never be mistaken for the producer's checkout.
        if current.name in _INSTALL_BOUNDARIES:
            return None
        if (current / ".git").exists():
            return current
        if current.parent == current:
            return None
        current = current.parent
    return None


def _archival_revision(package_dir: Path) -> str | None:
    """Commit embedded in a ``git archive`` export, if any."""
    current = package_dir
    for _ in range(4):
        if current.name in _INSTALL_BOUNDARIES:
            return None
        for name in _ARCHIVAL_NAMES:
            path = current / name
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for line in text.splitlines():
                key, _, value = line.partition(":")
                if key.strip().lower() in _ARCHIVAL_KEYS:
                    revision = _valid_revision(value)
                    if revision:
                        return revision
        if current.parent == current:
            break
        current = current.parent
    return None


def _direct_url(package_dir: Path) -> dict | None:
    """PEP 610 metadata of the installed distribution, if present."""
    for dist_info in sorted(package_dir.parent.glob("graphifyy-*.dist-info")):
        try:
            data = json.loads((dist_info / "direct_url.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        return data if isinstance(data, dict) else None
    return None


def producer_identity(
    *,
    package_dir: str | Path | None = None,
    version: str | None = None,
) -> dict:
    """Identify the Graphify implementation that is running.

    Returns ``{"tool": "graphify", "version": ..., "git_revision": ...,
    "source": ...}`` where ``source`` is one of ``checkout``, ``vcs-install``,
    ``archive``, ``installed`` or ``unknown``. The function never receives the
    corpus, so it cannot substitute the corpus revision by construction.
    """
    if package_dir is None:
        import graphify
        package_dir = Path(graphify.__file__).resolve().parent
    package = Path(package_dir).resolve()

    checkout = _checkout_root(package)
    if checkout is not None:
        revision = _git_revision(checkout)
        if revision:
            return {
                "tool": "graphify", "version": version,
                "git_revision": revision, "source": "checkout",
            }

    archival = _archival_revision(package)
    if archival:
        return {
            "tool": "graphify", "version": version,
            "git_revision": archival, "source": "archive",
        }

    direct = _direct_url(package)
    if direct is not None:
        vcs = direct.get("vcs_info")
        if isinstance(vcs, dict) and _valid_revision(vcs.get("commit_id")):
            return {
                "tool": "graphify", "version": version,
                "git_revision": _valid_revision(vcs.get("commit_id")),
                "source": "vcs-install",
            }
        if isinstance(direct.get("archive_info"), dict):
            return {
                "tool": "graphify", "version": version,
                "git_revision": None, "source": "archive",
            }
        if direct.get("dir_info") is not None:
            return {
                "tool": "graphify", "version": version,
                "git_revision": None, "source": "installed",
            }

    # Installed package with no revision metadata: the version is the only
    # producer evidence. NEVER fall back to the corpus revision.
    return {
        "tool": "graphify", "version": version,
        "git_revision": None,
        "source": "installed" if _installed(package) else "unknown",
    }


def _installed(package: Path) -> bool:
    """Heuristic: a package under a ``site-packages``/``dist-packages`` tree."""
    return any(
        part in ("site-packages", "dist-packages")
        for part in package.parts
    )
