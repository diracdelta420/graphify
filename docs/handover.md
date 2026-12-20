# Handover

## Revisions

- Base: `v8` @ `21217f91aa4f5fe5db3acc7074403d15f20cffb7` (the repository's
  default branch; there is no separate `main`/`master`).
- Development branch: `reliability/g05-g16`.
- Tested code revision: `0c72837f` (both gates ran here; later commits are
  documentation only).
- Remote (verified through the public GitHub API): only `v8` @
  `21217f91aa4f` exists; the development branch is not pushed because this
  environment has no working GitHub credential (see blocker below).

## Test evidence

- Non-serial gate (`pytest -n 2 -m "not serial"`): 13463 passed, 121 skipped,
  5 xfailed, 0 failed (502 s).
- Serial gate (`pytest -m serial`): 293 passed, 3 skipped, 0 failed (108 s).
- Skips are platform/optional-dependency (Windows-only paths, live Ollama,
  FalkorDB server, graspologic, PowerShell, C# matrix cases).
- Xfails are five pre-existing upstream limitations (two-manifest ref ids,
  liquid incremental ambiguity, three VB.NET receiver gaps).
- Self-corpus retrieval benchmark (26,853 nodes, K=10): recall@10 0.95,
  precision@10 0.24, MRR 0.83, token overhead 126 (A/B without either ranking
  feature: 0.65 / 0.15 / 0.63 / 440).
- Bounded model-evaluation plan: `.work/eval-corpus` (6 files, digest
  `623127ccd7d76c2d`), local-only, dry-run, hard request/token/time caps.
- Artifact validation on the self graph: html, callflow, obsidian, wiki, svg
  (bounded), graphml, neo4j, tree with an absolute root, multigraph diagnostics,
  god-nodes, communities and benchmark all exit 0. Multigraph diagnostics show
  64,623 canonical raw links projected to a 62,317-edge simple graph with zero
  dangling endpoints.

## Blocker

`git push` cannot authenticate: no GitHub credential in this environment
(no token, `gh`/`hub` absent, SSH key not authorised; the HTTPS credential store
holds only gitea credentials). The branch is durable locally. No force-push or
remote switch was attempted.

## Restart instructions

1. `cd /home/shaun/dev/graphify && git switch reliability/g05-g16`
2. `git log --oneline 21217f91..HEAD` for the change list;
   `docs/implementation-ledger.md` for requirement traceability.
3. `uv sync --frozen --extra all`
4. Gates: `nice -n 10 uv run pytest -q -n 2 -m "not serial"` and
   `nice -n 10 uv run pytest -q -m serial`.
5. With GitHub credentials available: `git push -u origin reliability/g05-g16`
   (development branch only; no unattended default-branch merge).
6. Optional checks: `uv run python scripts/retrieval_benchmark.py` and
   `uv run python -m graphify diagnose provenance --graph graphify-out/graph.json`.

## Deployment

Not deployed. The production Graphify installation and production graphs were
not touched, and no GPU/resource admission was used.
