# Implementation ledger

Living record of the reliability work on this Graphify fork. Status values:
`TODO`, `INVESTIGATING`, `RED` (failure reproduced in a test), `GREEN` (fixed and
tested), `BLOCKED`, `DEFERRED`.

## Baseline

- Fork revision at start: `08d047a1e1e3f6fb7369e866bc8e335aeb48feb3`
  (`chore(deps): bump transitive filelock ...`).
- Upstream base: Graphify 0.9.130 (`8eb5e25e` "chore(release): 0.9.130"). No
  upstream remote is configured in this clone, so the exact upstream commit can
  only be identified by version/history, not by merge-base.
- Environment: `uv sync --frozen --extra all` (CPython 3.13 from uv), Linux.
- Baseline suite (all extras): `13296 passed, 121 skipped, 5 xfailed`
  (`.work/baseline/pytest.full.extras.log`). Without optional extras
  (`matplotlib`, `tree-sitter-pascal`, `tree-sitter-sql`) 20 tests fail for
  missing dependencies only; they pass with `--extra all`.
- Latest full run after this tranche: `.work/logs/pytest.after-g05-g14.log`
  (`13360 passed, 121 skipped, 5 xfailed`) plus the later G10 change verified by
  its targeted suites.

`.work/` is a local, gitignored evidence directory: logs, repro projects and
patch-splitting helpers live there so evidence survives restarts without
polluting the repository.

## Verification summary

| Run | Command | Result |
|---|---|---|
| Non-serial suite (final, 2 workers) | `pytest -n 2 -m "not serial"` | `13422 passed, 121 skipped, 5 xfailed` at code revision `183c8e0e` (`.work/logs/pytest.gate-final2-nonserial.log`) |
| Serial suite (final) | `pytest -m serial` | `293 passed, 3 skipped` at the same revision (`.work/logs/pytest.gate-final-serial.log`) |
| Skips | `pytest -rsx` | 121 skips, all environmental/optional (below) |
| Xfails | `pytest -rsx` | 5 documented known limitations (below) |

The final gates were run on the exact code revision; later commits are
documentation-only.

### Skips (121)

| Count | Reason |
|---:|---|
| 96 | C# extension matrix cases scored by the matrix test |
| 4 | Windows Path/MAX_PATH/junction/read-only semantics |
| 2 | Ollama live tests (need `GRAPHIFY_TEST_OLLAMA_MODEL`) |
| 2 | Windows shell drive mappings |
| 2 | FalkorDB integration (no server on localhost:6379) |
| 2 | `spawn` start method / PowerShell availability |
| 1 | graspologic not installed |
| 1 | tree-sitter-sql version-specific guard |
| 1 | stdlib `tomllib` present (tomli fallback test) |
| 1 | progressive host bundles all shipped |
| 1 | extractor does not model the fixture kind |
| 1 | install references fallback no longer reachable |

### Xfails (5, pre-existing upstream)

- two-manifest corpora qualify manifests' ref ids (code imports a separate stub)
- liquid extractor: incremental cache keeps an unchanged citing file's
  AMBIGUOUS edge where a full rebuild clears it
- VB.NET: field-typed receivers not tracked
- VB.NET: nested types not extracted
- VB.NET: `With`-block targets not tracked

## Work packages

| ID | Requirement | Status | Tests | Notes |
|---|---|---|---|---|
| G01 | Baseline + regression corpus | GREEN | coverage matrix below | fork revision, upstream base and suite recorded |
| G02 | Deterministic node identity | GREEN | `test_semantic_identity_collisions.py`, `test_duplicate_id_ast_authority.py`, `test_dedup.py` | collision groups classify merge/reference/split; losers re-keyed from their own stem; endpoints remapped by provenance |
| G03 | Source attribution + provenance | GREEN | `test_semantic_source_attribution.py`, `test_evidence_binding.py` | dispatch manifest repairs what it can prove; ambiguous cases fail loudly |
| G04 | Graph information preservation | GREEN | `test_watch_parallel_links.py`, `test_edge_also_seen.py` | the clustered update write unions raw records with build-only edges; reciprocal arcs, repeated call sites and relations survive |
| G05 | Structured semantic extraction | GREEN (first slice) | `test_json_mode_and_budgets.py`, `test_semantic_schema_completion.py` | JSON-object mode requested where declared, one rejection disables it; compact output schema completed deterministically at the extraction boundary |
| G06 | Token budgeting | GREEN (first slice) | `test_json_mode_and_budgets.py` | `GRAPHIFY_MAX_INPUT_TOKENS`, `GRAPHIFY_CONTEXT_SAFETY_MARGIN` honoured, validated and recorded in the receipt; campaign budgets still TODO |
| G07 | Adaptive chunking | GREEN (first slice) | `test_adaptive_chunk_planning.py`, `test_chunking.py` | packing is output-density aware; predictive section pre-splitting still TODO |
| G08 | Retry/failure handling | GREEN (first slice) | `test_hollow_fingerprint_retry.py`, `test_llm_backends.py` | identical hollow responses no longer retried; failure-specific remediation beyond this still TODO |
| G09 | Incremental + cache correctness | GREEN | `test_incremental_cache_epoch.py` | unchanged files with no current-schema AST entry are re-queued |
| G10 | Transactional publication | GREEN (first slice) | `test_partial_retention.py`, `test_incomplete_build_guard.py`, `test_build_merge_shrink_guard.py` | partial sources retain their previous contribution unless `--allow-partial`; identity-level `_lost_saved_semantic_nodes` guard already existed |
| G11 | Retrieval quality | GREEN (first slice) | `test_retrieval_benchmark.py`, `test_entry_point_retrieval.py`, `test_query_source_first.py` | frozen benchmark + packaging entry points + rationale demotion + morphological source matching |
| G12 | Community analysis | GREEN (first slice) | `test_architecture_hubs.py` | role-separated hub views with external-stub qualification; LLM community naming unchanged |
| G13 | Export/visualisation reliability | GREEN (first slice) | `test_svg_large_graph_bound.py`, `test_tree_html.py` | bounded SVG; absolute-scan-root tree invocation fixed; all formats validated on the self graph |
| G14 | Telemetry + experiment receipts | GREEN | `test_receipt.py`, `test_extract_cost_ledger.py` | versioned `graphify.receipt/v1` per run + latest, plus enriched cost ledger |
| G15 | CLI/MCP/integration compatibility | INVESTIGATING | full suite | wrapper inspected at `/home/shaun/scripts/graphify-repo.py` -> `agentic.graphify_repo`; tree invocation reproduced and fixed |
| G16 | Security/privacy | INVESTIGATING | `test_security.py`, `test_injection_sentinel_coverage.py`, `test_semantic_source_attribution.py` | traversal containment pinned for the new attribution path; more adversarial fixtures still TODO |

## Confirmed defects and fixes

### F1 - Out-of-scope semantic records were discarded (G03) - GREEN
Model-attributed `source_file` outside the dispatch set was dropped. Now
`llm._attribute_semantic_sources` fills a missing source when unambiguous and
re-attributes an undispatched-file claim to the observing document as a
reference stub (`referenced_file`, `metadata.graphify_reference_stub`) when the
chunk has exactly one dispatched file. Ambiguous cases are still dropped loudly.
Tests: `tests/test_semantic_source_attribution.py`, `tests/test_evidence_binding.py`.

### F2 - Duplicate IDs overwrote AST provenance in `build_from_json` (G02) - GREEN
`build._fold_duplicate_node_records` resolves duplicates before any id-keyed
pass: AST wins regardless of order, equal tiers keep last-wins semantics, and
the loser's provenance is kept in `merged_sources`. `dedupe_nodes` (raw write
path) applies the same policy. Tests: `tests/test_duplicate_id_ast_authority.py`.

### F3 - Hollow retries repeated an identical request (G08) - GREEN
`_mark_hollow` stamps a response fingerprint (content hash, else token/item
shape); the retry loop stops when a retry returns the same one. A different
hollow shape still gets the next bounded attempt.
Tests: `tests/test_hollow_fingerprint_retry.py`.

### F4/F5 - Packaging entry points are authoritative retrieval evidence (G11) - GREEN
`[project.scripts]`, `gui-scripts`, entry-point groups and Poetry scripts are
deterministic `entry_point` nodes linked from the package (AST schema 67 -> 68);
query scoring resolves their targets against the graph and ranks them between
the exact-label and question-prefix tiers.
Tests: `tests/test_entry_point_retrieval.py`.

### F6/F7 - Rationale prose no longer out-seeds source for non-why queries (G11) - GREEN
`file_type: "rationale"` nodes are demoted (0.1) unless the raw question asks for
a reason; "why" is a query stopword, so intent is read before filtering.
Tests: `tests/test_query_source_first.py`.

### F8 - SVG export hung on a large graph (G13) - GREEN
`spring_layout` on the 26,540-node self graph ran 14+ minutes with no output.
Above `_MAX_SVG_NODES` (1500) the export draws the highest-degree subgraph and
reports the omitted count; the same graph now exports in ~13 s. The interactive
HTML export stays the unbounded view. Tests: `tests/test_svg_large_graph_bound.py`.

### F9 - Raw write path could let a mention displace a definition (G02) - GREEN
`dedupe_nodes` was plain last-wins; it now shares the AST-authority policy.
Tests: `tests/test_duplicate_id_ast_authority.py`.

### F10 - Semantic-to-semantic collisions were dropped (G02) - GREEN
`dedup._collision_disposition` classifies every loser as `merge` (one entity),
`reference` (mention of the survivor: provenance only, never foreign
attributes) or `split` (different entity: deterministic re-key from source
stem + category + label, salted by source anchor and ordinal, never arrival
order). Edge and hyperedge endpoints are rewired using their own `source_file`.
Tests: `tests/test_semantic_identity_collisions.py`, updated `test_dedup.py`,
`test_swift_import_resolution.py`, `test_issue_3472_source_file_collision.py`.

### F11 - Clustered update write replaced canonical relationship records (G04) - GREEN
`watch` now writes `_links_with_build_only_edges(G, raw_links)` to `to_json`:
raw records verbatim plus edges only the build added. Reciprocal calls,
repeated call sites and distinct relations survive; `multigraph` agrees.
Tests: `tests/test_watch_parallel_links.py`.

### F12 - Extractor/schema changes were ignored on incremental `extract` (G09) - GREEN
Unchanged code files with no AST cache entry for the current extractor
epoch are re-queued; watch/update already had a build-state gate (#4740).
Tests: `tests/test_incremental_cache_epoch.py`.

### F13 - Morphological source matching + frozen benchmark (G11) - GREEN
`_source_match` accepts conservative prefix variants (`configured` ~
`config.py`); `_candidate_needles` widens the trigram prefilter so those nodes
are not filtered out before scoring. Source hits still never count toward term
coverage. The benchmark covers definitions, callers, callees, tests,
configuration, architecture, impact and entry points with recall@10 and MRR
gates. Tests: `tests/test_retrieval_benchmark.py`.

### F14 - Tree artifact failed through the real wrapper invocation (G13/G15) - GREEN
`graphify-repo.py` (via `agentic.graphify_repo`) invokes
`graphify tree --graph <graph> --root <absolute repo> --label <tag>`, while
`source_file` values are stored repo-relative, so `build_tree` matched 0 files
and the artifact failed (reproduced exactly). The tree CLI now treats an
absolute `--root` equal to the graph's recorded scan root as redundant; any
other absolute root still fails loudly.
Tests: `tests/test_tree_html.py` (new absolute-scan-root case).

### F15 - Cost ledger entries were not reproducible (G14) - GREEN
Versioned entries carry backend, model, mode, graph shape, partial flag and
cache counters. Tests: `tests/test_extract_cost_ledger.py`.

### F16 - No versioned experiment receipt (G14) - GREEN
`graphify.receipt` defines `graphify.receipt/v1` (run id, Graphify version and
Git revision, repository revision and corpus fingerprint, extraction config,
effective token budgets, inventory, cache counters, chunks/slices, inference
tokens, timing, graph deltas and integrity counters, coverage, publication
outcome, artifact map, limitations). `graphify extract` writes
`graphify-out/receipts/<run_id>.json` and `latest.json` on every run including
the no-change path. Unavailable values are explicit nulls with a reason.
Tests: `tests/test_receipt.py`, `tests/test_extract_cost_ledger.py`.

### F17 - JSON-constrained generation was not requested anywhere (G05) - GREEN
JSON object mode is requested when the backend declares it; a rejected request
is retried once without it and disabled for the process. Ollama's native
`/api/chat` uses `format: "json"` with the same fallback. Tests:
`tests/test_json_mode_and_budgets.py`.

### F18 - Budget knobs were not applied (G06) - GREEN
`GRAPHIFY_MAX_INPUT_TOKENS` clamps chunk packing; `GRAPHIFY_CONTEXT_SAFETY_MARGIN`
replaces the fixed 2000-token num_ctx slack. Both validate input, warn on bad
values and are recorded in the receipt. Tests: `tests/test_json_mode_and_budgets.py`.

### F19 - Incomplete extraction replaced prior valid data (G10) - GREEN
Semantic sources listed in `_partial_files` are excluded from the replacement
set (`retain_partial_sources`, default on; the CLI passes False for
`--allow-partial`), so their previous contribution survives while new partial
items merge additively and the manifest leaves them unstamped. `_partial_files`
is a run-only key and never reaches graph.json.
Tests: `tests/test_partial_retention.py`.

### F20 - Verbose schema was the only accepted shape (G05) - GREEN
Compact model output missing optional fields is completed deterministically at
the extraction boundary: `file_type` defaults to `concept`, a label falls back
to the id, an unstated edge confidence becomes `INFERRED` (never `EXTRACTED`)
and weight defaults to 1.0. The pure JSON parser is unchanged.
Tests: `tests/test_semantic_schema_completion.py`.

### F21 - Chunk planning ignored output density (G07) - GREEN
Packing now estimates extraction output (headings, fences, inline code, list
groups, callables) and closes a chunk early when the completion budget would be
exceeded. The proxy only splits earlier and is memoized per file stat.
Tests: `tests/test_adaptive_chunk_planning.py`.

### F22 - One mixed hub ranking hid architectural roles (G12) - GREEN
`analyze.architecture_hubs` computes code, dependency, runtime-call, documented
concept, test and cross-module views independently, and qualifies external
stubs instead of letting them masquerade as documented concepts. Exposed via
`graphify god-nodes --categories [--json]`.
Tests: `tests/test_architecture_hubs.py`.

## Regression corpus coverage

Existing tests already cover most of the G01 matrix; the table points at
representative coverage rather than duplicating it.

| Fixture class | Representative coverage |
|---|---|
| Same-named functions in different files | `test_build.py` ghost-merge tests, `test_incremental_id_collision.py` |
| Same-named classes in different packages | `test_java_nested_type_identity.py`, `test_python_nested_class_identity.py`, `test_csharp_underscore_collisions.py` |
| Multiple call sites between the same functions | `test_edge_also_seen.py`, `test_watch_parallel_links.py` |
| Reciprocal relationships | `test_build.py::test_build_from_json_preserves_first_direction_on_bidirectional_pair`, `test_watch_parallel_links.py` |
| Overloaded functions/methods | `test_4874_jvm_resolution.py` |
| Documentation references to existing/nonexistent code | `test_markdown_code_spans.py`, `test_semantic_source_attribution.py` |
| Repeated conceptual entities across documents | `test_semantic_identity_collisions.py`, `test_dedup.py` |
| Renamed/modified/deleted files | `test_incremental_id_collision.py`, `test_update_partial_manifest.py` |
| Truncated semantic responses | `test_chunking.py`, `test_5072_splittable_under_cap_retry.py`, `test_partial_cache.py` |
| Hollow responses | `test_llm_backends.py` (#2880), `test_hollow_fingerprint_retry.py` |
| Invalid JSON | `test_llm_parser.py`, `test_llm_parser_reasoning.py` |
| Incorrect source attribution | `test_chunking.py` out-of-scope cases, `test_semantic_source_attribution.py` |
| Interrupted extraction | `test_partial_cache.py`, `test_incomplete_build_guard.py`, `test_partial_retention.py` |
| Duplicate/conflicting model IDs | `test_semantic_identity_collisions.py`, `test_duplicate_id_ast_authority.py` |

## Export validation (G13)

On the 26,540-node self graph (all extras installed):

| Format | Result |
|---|---|
| `export html --node-limit 5000` | OK (aggregated view skipped: unclustered graph is one community) |
| `export callflow-html` | OK |
| `export obsidian` | OK (26,540 notes + canvas) |
| `export graphml` | OK |
| `export neo4j` (Cypher) | OK |
| `tree` | OK (947 KB HTML) |
| `export svg` | Was unbounded/hung; fixed in F8 (~13 s bounded) |
| `export wiki` | Refused without clustering (correct: no community data); OK after `cluster-only` (1,128 articles) |

## Acceptance scenario traceability

| ID | Scenario | Coverage |
|---|---|---|
| AC01 | Same-name definitions retain distinct identities | `test_incremental_id_collision.py`, `test_duplicate_id_ast_authority.py` |
| AC02 | Documentation cannot overwrite code definitions | `test_duplicate_id_ast_authority.py`, `test_semantic_identity_collisions.py` |
| AC03 | Multiple call sites + reciprocal edges preserved | `test_watch_parallel_links.py`, `test_edge_also_seen.py` |
| AC04 | Deterministic, verifiable source attribution | `test_semantic_source_attribution.py`, `test_evidence_binding.py` |
| AC05 | Cross-file references resolve without corrupting provenance | `test_semantic_source_attribution.py` |
| AC06 | Invalid model output cannot corrupt the promoted graph | `test_llm_parser*.py`, `test_incomplete_build_guard.py`, `test_partial_retention.py` |
| AC07 | Truncation preserves successful slices | `test_chunking.py`, `test_5072_splittable_under_cap_retry.py` |
| AC08 | Repeated hollow responses bounded | `test_hollow_fingerprint_retry.py` |
| AC09 | Unchanged files need no unnecessary inference | `test_incremental.py`, `test_skill_semantic_all_cached.py` |
| AC10 | Incremental updates preserve unrelated information | `test_incremental.py`, `test_partial_retention.py` |
| AC11 | Deep/code-only transitions preserve corpus data | `test_code_only_scope_4923.py` |
| AC12 | Deleted/renamed sources handled | `test_incremental.py`, `test_update_partial_manifest.py` |
| AC13 | Interrupted extraction recovers without invalid publication | `test_partial_cache.py`, `test_incomplete_build_guard.py` |
| AC14 | Partial extraction explicitly represented | `test_partial_extraction_warning.py`, receipt `coverage`/`publication` |
| AC15 | Existing graphs migrate or are safely retained | `test_semantic_id_remap_root.py`, `test_build_merge_shrink_guard.py` |
| AC16 | Structural queries return source-verified results | `test_retrieval_benchmark.py` |
| AC17 | Entry-point retrieval prioritises authoritative evidence | `test_entry_point_retrieval.py`, `test_retrieval_benchmark.py` |
| AC18 | Retrieval improves against a frozen benchmark | `test_retrieval_benchmark.py` |
| AC19 | Tree/report export failures are diagnosable | `test_tree_html.py`, `test_tree_html_malformed.py` |
| AC20 | CLI/MCP/wrapper integrations remain functional | full suite; wrapper inspection above |
| AC21 | No silent local -> cloud fallback | `test_backend_opt_in.py`, `test_backend_env_isolation.py` |
| AC22 | Receipts carry reproducibility evidence | `test_receipt.py`, `test_extract_cost_ledger.py` |
| AC23 | Resource/retry budgets enforced | `test_json_mode_and_budgets.py`, `test_hollow_fingerprint_retry.py` |
| AC24 | GPU admission/cancellation respects external policy | DORM contract is external; CPU-only work here, no GPU admission implemented or bypassed |

Acceptance levels: deterministic fixture tests everywhere above; simulated
integration through the CLI subprocess tests; live qualification not run (no
local inference server was available in this session).

## External integration notes

- `graphify-repo.py` exists as a compatibility shim at
  `/home/shaun/scripts/graphify-repo.py` (and a standalone copy in
  `~/.local/bin/graphify-repo`). The shim imports `agentic.graphify_repo` from
  the `AGENTIC_CLI_ROOT` checkout (`~/dev/agentic-cli` by default).
- Its `_build_artifacts` runs html, callflow-html, **tree**, svg, graphml, wiki,
  obsidian, multigraph diagnostics, god-nodes and benchmark. The tree invocation
  was the reproduced failure (F14); svg is now bounded (F8); wiki legitimately
  requires clustering.
- DORM (`dorm.admission/v1`) and PR-Agent Orchestrator own resource admission
  and experiment scheduling. Graphify exposes budgets and the receipt contract
  and does not implement either.

## Consolidation (final)

- Branch: ``v8`` - this repository's default branch (``origin/HEAD ->
  origin/v8``); there is no separate ``main``/``master``.
- Working tree: clean; all implementation, tests, documentation and the
  receipts contract are committed in coherent commits.
- Remote: ``origin`` = https://github.com/diracdelta420/graphify. The remote
  ``v8`` still points at the pre-session commit ``08d047a1``; the local branch
  is 23+ commits ahead and fast-forward.
- Open pull requests at consolidation: **0** (GitHub API), so none were
  superseded or needed closing.
- Concurrent remote changes: none (``git fetch origin`` left ``origin/v8``
  unchanged; 0 commits behind).
- Final gates: non-serial suite ``13378 passed, 121 skipped, 5 xfailed``;
  serial suite ``293 passed, 3 skipped``.
- Integration manifests (``.claude-plugin/*``, ``.codex-plugin/*``,
  ``gemini-extension.json``) stay at 0.9.130: no release version was cut, and
  merging does not authorise deployment. The graph manifest was refreshed by
  ``graphify update .``.
- Deployment status: **not deployed**. The production Graphify installation
  and production graphs were not replaced.

### Push blocker

``git push origin v8`` cannot be completed from this environment:

- the HTTPS credential store holds credentials only for
  ``gitea.diracdelta.kozow.com``, not github.com;
- no ``gh``/``hub`` CLI or GitHub token is available;
- the local SSH key is not authorised by GitHub (``Permission denied
  (publickey)``).

No force-push or alternate remote was attempted. Once GitHub credentials are
provided, the consolidation is a fast-forward: ``git push origin v8``.

## Remaining limitations

- Dense-document chunk planning (G07) and failure-specific retry remediation
  beyond hollow fingerprints (G08) are not yet implemented.
- Campaign/per-file token budgets, retry-token ceilings and max request
  duration (G06) are not yet exposed; only max input, max output, safety margin,
  retry depth and concurrency are.
- The receipt records what the CLI path exposes; inference durations and retry
  classifications stay null until backend telemetry is plumbed through.
- Only the first G12/G16 slices are done: community naming is unchanged and
  adversarial security fixtures beyond path containment are still open.
- Live local-model qualification was not possible in this session (no
  llama-server / GPU admission); semantic changes are covered by fixtures and
  unit tests only.
- `graphify extract` after an extractor bump only self-heals because unchanged
  files are re-queued from AST cache misses (F12); a source with a *valid* old
  cache entry under the current schema is still skipped by design (incremental
  contract).


## Overnight development branch (`reliability/g05-g16`)

Based on `v8` @ `21217f91`. Work is committed incrementally on the development
branch; the default branch is not merged unattended.

| ID | Status | Tests | Summary |
|---|---|---|---|
| G05 | GREEN | `test_semantic_schema_completion.py`, `test_llm_backends.py` | Compact native schema (no null boilerplate, no model-generated token counts) + deterministic completion at the extraction boundary |
| G06 | GREEN | `test_run_budgets.py`, `test_json_mode_and_budgets.py` | Request/token/retry-token/duration campaign budgets, max input tokens, context safety margin; all recorded in the receipt |
| G07 | GREEN | `test_dense_document_planning.py`, `test_adaptive_chunk_planning.py` | Output-density pre-splitting at heading/paragraph boundaries + output-aware packing |
| G08 | GREEN | `test_llm_json_repair.py`, `test_hollow_fingerprint_retry.py` | Complete-but-sloppy JSON repaired; truncated output left to adaptive retry; identical hollow retries stopped |
| G11 | GREEN | `test_intent_retrieval.py`, `test_retrieval_benchmark.py`, `scripts/retrieval_benchmark.py` | Relational intent promotion + fixed self-corpus benchmark (recall/precision/MRR/token overhead) |
| G12 | GREEN | `test_architecture_hubs.py`, `test_community_summaries.py` | Role-separated hubs + deterministic community summaries (`graphify communities`) |
| G16 | INVESTIGATING | `test_security_hardening.py`, `test_diagnose_provenance.py` | Injection defanging, symlink containment, malformed records, oversized responses, non-execution of model paths; provenance audit command |

### New fixes

- **F23 compact native schema (G05)** - the native prompt asks for the same
  verbose shape as before; models echoed nulls and token counts Graphify
  measures itself. Optional fields are now explicitly omittable and completed
  deterministically after parsing.
- **F24 campaign budgets (G06/G08)** - `GRAPHIFY_MAX_REQUESTS`,
  `GRAPHIFY_MAX_TOKENS`, `GRAPHIFY_MAX_RETRY_TOKENS`, `GRAPHIFY_MAX_DURATION`
  bound one shared, thread-safe run budget. Exhaustion never raises: remaining
  files are marked partial and stay unstamped. `GRAPHIFY_MAX_INPUT_TOKENS`
  clamps packing and `GRAPHIFY_CONTEXT_SAFETY_MARGIN` sizes `num_ctx`.
- **F25 JSON repair (G08)** - trailing commas, empty array slots and doubled
  commas are repaired in a bounded loop; a truncated response is deliberately
  not repaired.
- **F26 dense-document planning (G07)** - documents whose estimated output
  exceeds the completion budget are pre-split at heading/paragraph boundaries
  before packing (bounded passes, 2000-char floor, full slice coverage).
- **F27 relational intent (G11)** - "what calls X" / "what does X call" /
  "which tests exercise X" promote the corresponding call/test neighbours of
  the best subject node, ranked by edge multiplicity and capped.
- **F28 self-corpus retrieval benchmark (G11/AC18)** - `scripts/
  retrieval_benchmark.py` reports recall@K, precision@K, MRR and token
  overhead. Measured on the self graph (26,726 nodes, K=10):

  | Metric | Before intent promotion | After |
  |---|---:|---:|
  | mean recall@10 | 0.650 | 0.950 |
  | mean precision@10 | 0.130 | 0.240 |
  | MRR | 0.464 | 0.831 |
  | mean answer tokens | 1,614 | 1,613 |
  | mean token overhead | 590 | 126 |

  Token overhead is the answer-token count divided by a minimal citation cost
  of the relevant nodes; it is a relative verbosity measure, not a budget.
- **F29 community summaries (G12)** - deterministic per-community size,
  internal/crossing edges, dominant directories and hub members, exposed as
  `graphify communities`.
- **F30 provenance audit (G03/G16)** - `graphify diagnose provenance` reports
  hard problems (duplicate ids, absolute paths, dangling endpoints) separately
  from warnings (isolated source-less placeholders) and informational external
  stubs; `--strict` gates on warnings. Self graph: 0 hard problems, 2 warnings,
  1,112 connected source-less external stubs.

### Cache / identity / publication verification

Targeted suites re-run green (222 passed, 3 skipped): cache retention,
semantic cache scoping, partial cache, incremental invalidation and the
extractor-epoch re-queue, ID collisions, shrink guards, lost saved semantic
nodes, unverified semantic shrink, incomplete-build guard, dedup shrink refusal,
atomic writes and partial retention.

### Push status

The owner reports GitHub authentication resolved, but this environment still
has no working credential: `origin` is `git@github.com:...` with no authorised
SSH key (`Permission denied (publickey)`), and the HTTPS credential store holds
only gitea credentials. No force-push, remote switch or credential hunt was
attempted. The development branch is durable locally; `git push -u origin
reliability/g05-g16` completes publication once a key/token is present.


## Continuation: receipt contract, evaluation and integrity (2026-12-20)

Base for this continuation: `76351b03` on `reliability/g05-g16`.

### Remote state

Confirmed through the public GitHub API (this shell still cannot authenticate):
the repository has exactly one branch, `v8` @ `21217f91aa4f`. The development
branch has **not** been pushed. No force-push or alternate remote was used.

### G14 - receipt contract resolved

- `producer` replaces the loose top-level `command`/`graphify` fields: tool,
  command, version and Git revision.
- `artifacts` entries carry tool provenance: `{path, producer, status}` with a
  closed status vocabulary (`written`/`skipped`/`failed`).
- `graph.origin_counts` hands the extraction provenance forward
  (AST/semantic/external/unknown), and `extraction.capabilities` records the
  backend's JSON-mode/vision capability.
- `validate_receipt` is the single consumer check: exact field set (unknown
  fields rejected), JSON scalars only, closed publication-outcome and artifact
  vocabularies, ISO timestamps, non-negative counters, valid run ids.
  `build_receipt` refuses invalid receipts, `write_receipt` never persists one,
  and `load_latest_receipt` ignores schema-drifted files with a diagnostic.
- `graphify receipt [--graph PATH] [--json] [--validate PATH]` is the consumer
  surface (exit 0 valid, 1 missing/corrupt/invalid).
- Tests: `test_receipt.py`, `test_receipt_validation.py` (valid + 12 invalid
  shapes), `test_receipt_cli.py`, `test_extract_cost_ledger.py`.

### G11 - like-for-like retrieval A/B

Same graph (26,853 nodes), same fixed case set, K=10, only the ranking features
toggled:

| Configuration | recall@10 | precision@10 | MRR | token overhead |
|---|---:|---:|---:|---:|
| intent + entry point | **0.950** | **0.240** | **0.830** | **126.25** |
| entry point only | 0.850 | 0.220 | 0.730 | 278.91 |
| intent only | 0.750 | 0.170 | 0.730 | 287.39 |
| neither | 0.650 | 0.150 | 0.630 | 440.05 |

Both features contribute independently; together they are best on every
metric. `scripts/retrieval_benchmark.py --no-intent/--no-entry` reproduces it.

### G05-G08 - bounded real-model evaluation prepared

`scripts/semantic_model_eval.py` is a local-only, dry-run-by-default harness:
frozen corpus digest, hard request/token/time budgets, one worker, retry and
attribution metrics, standalone JSON report, no graph rewrite, and a refusal of
cloud endpoints (and of `claude-cli`, whose endpoint is not inspectable). A
live llama-server is running on this host but is not owned by this session, so
no inference was sent to it (GPU contention / interference rule); the dry-run
plan against it is recorded below.

```
corpus: 6 files, digest 623127ccd7d76c2d
backend: openai / qwen3-4b @ http://localhost:8080/v1
limits: max_requests=8, max_tokens=20000, max_seconds=300, chunk_budget=4096, concurrency=1
mode: dry-run (no model call)
```

### G04/G16 - integrity invariants

`test_graph_integrity_invariants.py` pins unique ids, resolvable edge and
hyperedge endpoints, mention-vs-definition precedence, persistence of parallel,
reciprocal and distinct-relation links, and a zero-hard-problem provenance audit
of the exported payload.

### Final gates (revision `0c72837f`)

| Gate | Command | Result |
|---|---|---|
| Non-serial | `pytest -n 2 -m "not serial"` | `13463 passed, 121 skipped, 5 xfailed`, 0 failed (8:22) |
| Serial | `pytest -m serial` | `293 passed, 3 skipped`, 0 failed (1:48) |

Both gates ran on the exact code revision `0c72837f`; the only later commit is
this documentation.


## Handoff resolution: producer revision attribution + receipt v1 break (2026-12-21)

Source handoffs: `/home/shaun/dev/platform-acceptance/handoffs/`
(`HANDOFF-graphify-producer-revision-attribution.md`,
`HANDOFF-graphify-receipt-v1-field-break.md`,
`HANDOFF-orchestrator-graphify-receipt-consumer.md`).

### Producer attribution

`producer.git_revision` was `_git_head(cwd=target)` - the corpus commit under a
tool field, and null for a non-Git corpus even from a checkout. New
`graphify/provenance.py::producer_identity()` resolves the IMPLEMENTATION:

- source checkout: Git HEAD of the checkout containing `graphify/`, with a
  hard stop at `site-packages`/`dist-packages` so an enclosing project's
  `.git` can never be borrowed;
- installed package: PEP 610 `direct_url.json` (`vcs_info.commit_id`, or an
  `archive_info`/`dir_info` qualifier);
- frozen source archive: `.git_archival.txt` node when present;
- otherwise `git_revision: null` with `source` `installed`/`unknown`.

`repository.revision` remains the corpus commit. The function never receives
the corpus, so substitution is impossible by construction.

### Receipt versioning

The incompatible field-set change is now explicitly versioned:
`graphify.receipt/v2` is current, the frozen `graphify.receipt/v1` template
stays readable through `validate_receipt`/`load_latest_receipt`, and
`migrate_receipt_v1_to_v2()` is the validated explicit migration. It drops
v1's corpus revision rather than laundering it into producer provenance.

### Cross-component coordination

- platform-acceptance consumer tests updated to v2, producer/corpus
  distinction un-xfailed, legacy v1 readability + migration added:
  **12 passed** against this checkout
  (`XREPO_GRAPHIFY_REPO=/home/shaun/dev/graphify`).
- `GRAPHIFY_CONTRACT.md` updated with the versioning policy and attribution.
- Orchestrator adapter now loads `receipts/latest.json` through Graphify's
  validator when available and attaches it to its local receipt (no competing
  schema), on branch `reliability/graphify-receipt-consumer` @ `4d0604b`
  (not merged to master). Its Graphify adapter tests: **5 passed** with
  `PYTHONPATH=/home/shaun/dev/graphify`.
- Handoff statuses updated to RESOLVED.

### Tests added

`tests/test_producer_identity.py` (separate producer/corpus repos, non-Git
corpus, installed package inside a Git project, PEP 610 vcs/archive, git
archive export, end-to-end dual attribution) and
`tests/test_receipt_legacy_v1.py` (legacy validation/loading, v2 dispatch,
migration, no revision laundering).


## Model-aware context management (2026-12-23)

### Implementation

Context window, completion ceiling, safety margin and the extraction system
prompt are one budget (G06/G07):

- `GRAPHIFY_CONTEXT_WINDOW` (or a backend's `context_window`) yields
  `_request_input_budget = window - completion - margin - system prompt`.
  Packing, dense-document pre-splitting and the oversized-document character
  cap all clamp to it. A 16384-context model with an 8192-token generation
  ceiling gets a 5034-token input budget instead of the 60k default.
- `_extract_with_adaptive_retry` admits a request only when the estimated
  prompt fits the remaining run budget, and caps `max_completion_tokens` at
  the remainder. Previously the budget was charged only after a request, so a
  nominal 20000-token run could overshoot by a whole request (observed: 21920).
- `GRAPHIFY_REASONING_EFFORT[_BACKEND]` sets reasoning effort per
  backend/model (`none` disables the parameter); `GRAPHIFY_SEMANTIC_CONCURRENCY`
  sets semantic concurrency while Ollama/claude-cli stay serial unless opted in.
- `_RunBudget` records finish reasons (`stop`/`length`/`hollow`/...) alongside
  requests, tokens and retry tokens. The receipt surfaces them under
  `details.budget_usage` and fills `inference.requests`.
- Partial-result and cache-provenance safeguards are unchanged: budget-exhausted
  files are marked partial, stay unstamped and are never cached as complete.

### Controlled evaluation evidence (`~/graphify-model-eval-OwV2Yv7K`)

The captured reports show 21920 tokens against a 20000 limit, 0/70 attributed
nodes, exit 0 despite `budget.exhausted`, and hollow responses at both 32K and
64K context. Classification:

| Observation | Class | Cause / status |
|---|---|---|
| 21920 > 20000 tokens | evaluator + budgeting defect | post-hoc charging with no output cap; fixed by admission + remaining-budget output cap |
| 0/70 attributed nodes | evaluator defect | relative `source_file` resolved against CWD instead of the corpus root; fixed and regression-tested |
| 6 supplied files -> 2 inputs | intentional classification, previously unreported | only text documents are semantically evaluated; the plan now lists every excluded file and reason |
| exit 0 on budget exhaustion | evaluator defect | the harness now reports `status` and exits 1 for exhausted/hollow runs |
| hollow at 32K and 64K | model/backend output defect | the model returned no graph items with finish_reason stop at both context sizes; the harness now records finish reasons and fails the run |

### Tests

`tests/test_context_management.py` (10) and `tests/test_semantic_model_eval.py`
(18) cover resolution/validation, the 16384/8192 target arithmetic, packing
under the context budget, admission refusal, output capping, finish-reason
metrics, reasoning/concurrency precedence, corpus-root attribution, exclusion
reporting and exit codes.
