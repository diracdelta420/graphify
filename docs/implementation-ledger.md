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
- Python environment: `uv sync --frozen --extra all` (CPython 3.13 from uv),
  Linux.
- Baseline suite: `13296 passed, 121 skipped, 5 xfailed` (see
  `.work/baseline/pytest.full.extras.log`; `.work/` is a local, gitignored
  evidence directory).
- Final suite after this work (2026-12-17): `13327 passed, 121 skipped,
  5 xfailed, 0 failed` (`.work/logs/pytest.final3.log`). Without the optional extras (`matplotlib`,
  `tree-sitter-pascal`, `tree-sitter-sql`) 20 tests fail only because their
  dependencies are missing; they pass with `--extra all`.

## Work packages

| ID | Requirement | Status | Evidence | Notes |
|---|---|---|---|---|
| G01 | Baseline assessment + regression corpus | GREEN (baseline) | `.work/baseline/` | Fork revision and upstream base recorded; each fix below ships with a regression test file |
| G02 | Deterministic node identity | GREEN (first slice) | F2 | Duplicate-ID records now keep AST authority at assembly; cross-file semantic concept collisions still follow the existing isolated-drop policy |
| G03 | Source attribution + provenance | GREEN (first slice) | F1 | Dispatch-manifest attribution repair; ambiguous cases still fail loudly |
| G04 | Graph information preservation | INVESTIGATING | graph.json keeps parallel links (`multigraph: true`), reciprocal calls survive | In-memory analysis graph is a projection; producer-side dedup audited for nodes only |
| G05 | Structured semantic extraction | TODO | | Existing parser distinguishes many failure shapes; constrained generation not yet evaluated |
| G06 | Token budgeting | TODO | | `GRAPHIFY_*` env audit pending |
| G07 | Adaptive chunking | TODO | | Existing slice/bisect logic reviewed, bounded |
| G08 | Retry/failure handling | GREEN (first slice) | F3 | Identical hollow responses are no longer retried |
| G09 | Incremental + cache correctness | INVESTIGATING | F5 | AST schema bumped for entry-point nodes; incremental `extract` on an unchanged tree does not re-extract after a schema bump (see limitations) |
| G10 | Transactional publication | TODO | | Existing shrink guards + backups; coverage-based policy pending |
| G11 | Retrieval quality | GREEN (first slice) | F5 | Packaging entry points now rank above same-named `main()` decoys and question-prefix prose |
| G12 | Community analysis | TODO | | |
| G13 | Export/visualisation reliability | TODO | | Tree build handles empty/malformed graphs; failure diagnostics to audit |
| G14 | Telemetry + experiment receipts | TODO | | No run receipt contract yet |
| G15 | CLI/MCP/integration compatibility | INVESTIGATING | | `graphify-repo.py` wrapper is not in this repository (external integration; recorded as limitation) |
| G16 | Security/privacy | TODO | | Existing untrusted-source wrapping and path guards reviewed |

## Confirmed defects and fixes

### F1 — Out-of-scope semantic records were discarded (G03) — GREEN

Observed: a semantic node attributed to an existing corpus file that was not
dispatched in its chunk was dropped (`extract_corpus_parallel`, "dropped N
out-of-scope node(s)"). The specification requires a documentation reference to
be preserved as a reference originating from the dispatched document.

Fix: `llm._attribute_semantic_sources` repairs attribution from the dispatch
manifest before evidence binding:
- missing `source_file` → filled when the dispatch is unambiguous (one file, or
  an id stem matching exactly one dispatched file);
- attribution to a real, undispatched corpus file → re-attributed to the
  observing document when the chunk has exactly one dispatched file, keeping the
  original path in `referenced_file` and `metadata.graphify_reference_stub`;
- ambiguous cases are untouched and still dropped loudly by the #1895 filter.

Tests: `tests/test_semantic_source_attribution.py` (6), updated contracts in
`tests/test_evidence_binding.py`.

### F2 — Duplicate IDs overwrote AST provenance in `build_from_json` (G02) — GREEN

Observed: an AST node and a semantic node sharing an id left the semantic
record's `source_file`/`_origin`/`label` on the survivor when passed directly to
`build_from_json` (the `build()` path runs dedup first, direct callers do not).
The semantic rekey pass could also rename the AST node because a non-AST twin
shared its id.

Fix: `build._fold_duplicate_node_records` resolves duplicate-ID records before
any id-keyed pass. AST records always win, whatever the arrival order; the
loser's provenance is preserved in `merged_sources`; equal-tier duplicates keep
the historical last-wins attributes. Survivors keep object identity where the
old behaviour relied on in-place rekeying (the `build_merge` shrink guard).

Tests: `tests/test_duplicate_id_ast_authority.py` (6).

### F3 — Hollow retries repeated an identical request (G08) — GREEN

Observed: `_extract_with_adaptive_retry` retried a hollow response with backoff
without comparing responses, so a deterministic hollow failure was billed for
every configured attempt (identical output-token counts in the field run).

Fix: `_mark_hollow` stamps `_hollow_fingerprint` (sha256 of non-empty content,
else input/output token counts + item counts). The retry loop stops as soon as a
retry returns the same fingerprint; a *different* hollow shape still gets the
next bounded attempt.

Tests: `tests/test_hollow_fingerprint_retry.py` (4).

### F4/F5 — Packaging entry points are authoritative retrieval evidence (G11/AC17) — GREEN

Observed (reproduced in `.work/repro/entrypoint`): for "what is the application
entry point", `[project.scripts] demo = "pkg.cli:main"` was ignored; the query
seeded on rationale prose and listed the test-helper `main()` next to the real
one.

Fix:
- `manifest_ingest` parses `[project.scripts]`, `[project.gui-scripts]`,
  `[project.entry-points.*]` and `[tool.poetry.scripts]` into deterministic
  `type: "entry_point"` nodes with `metadata.entry_point_target`, linked from the
  package by `declares_entry_point`. AST cache schema 67 → 68.
- `serve._entry_point_priority` detects entry-point intent, resolves each target
  against the loaded graph by module-path suffix + callable name (fail closed),
  and `_score_query` adds the bonus between the exact-label and question-prefix
  tiers, scaled by the same IDF weight so ordering is corpus-independent.

Tests: `tests/test_entry_point_retrieval.py` (7).

### F6/F7 — Rationale prose no longer out-seeds source for non-why queries (G11) — GREEN

Observed on a 26,540-node graph of this repository: "where is the semantic cache
implemented" seeded on a rationale node from a test file ahead of
`graphify/cache.py`, and "what is the application entry point" mixed declared
entry points with generic `entry`/`Point` substring collisions.

Fix:
- `serve._query_path_weight` demotes `file_type: "rationale"` nodes by
  `_QUERY_RATIONALE_DEMOTE_WEIGHT` (0.1) unless the RAW question asks for a
  reason ("why" is a query stopword, so intent is read from the question, not
  the filtered terms). Rationale is the least authoritative seed class, checked
  before the test/doc demotions.
- Entry-point priority (F4/F5) lifts `[project.scripts]` declarations and their
  resolved targets above same-named decoys and question-prefix prose.

Tests: `tests/test_query_source_first.py` (2 new), `tests/test_entry_point_retrieval.py`.

### F8 — SVG export hung on a large graph (G13) — GREEN

Observed: `graphify export svg` on the 26,540-node self graph ran 14+ minutes in
`spring_layout` without output and was killed; graphml and neo4j exports of the
same graph succeeded, and the tree export produced a 947 KB HTML file.

Fix: `export.to_svg` bounds the drawn graph above `_MAX_SVG_NODES` (1500) to the
highest-degree subgraph (deterministic tie-break), still draws the edges among
those nodes and reports the omitted count on stderr. The interactive HTML
export remains the unbounded view. The same graph now exports in ~13 s.

Tests: `tests/test_svg_large_graph_bound.py` (2).

### F9 — Raw write path could still let a mention displace a definition (G02) — GREEN

Observed: `dedupe_nodes`, used by the `--no-cluster` dump and the watch raw path
before `build_from_json`, was plain last-wins, so the AC02 protection did not
hold on those paths.

Fix: `dedupe_nodes` now applies the same tier-aware policy (AST wins; equal
tiers keep last-wins) and preserves the loser's provenance in
`merged_sources`.

Tests: `tests/test_duplicate_id_ast_authority.py` (2 new).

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

The reported "tree artifact failed" could not be reproduced: `graphify tree`
succeeded on both the unclustered and clustered self graph and on malformed
inputs covered by `test_tree_html_malformed.py`. The wrapper that reported it
lives outside this repository.

One diagnosability gap was found and fixed: the `tree` CLI converted only
`ValueError` into a clean `error:` line, so an unwritable output path (or any
other I/O failure) surfaced as a traceback. It now reports `OSError` the same
way and exits 1 (`tests/test_tree_html.py::test_tree_cli_unwritable_output_exits_1_with_diagnostics`).

## Regression corpus coverage

Existing tests already cover most of the G01 matrix; the table points at
representative coverage rather than duplicating it.

| Fixture class | Representative coverage |
|---|---|
| Same-named functions in different files | `test_build.py` ghost-merge tests, `test_incremental_id_collision.py` |
| Same-named classes in different packages | `test_java_nested_type_identity.py`, `test_python_nested_class_identity.py`, `test_csharp_underscore_collisions.py` |
| Multiple call sites between the same functions | `test_edge_also_seen.py`, `test_build.py::test_dedupe_edges_retains_unique_locations_and_existing_also_seen` |
| Reciprocal relationships | `test_build.py::test_build_from_json_preserves_first_direction_on_bidirectional_pair` |
| Overloaded functions/methods | `test_4874_jvm_resolution.py` (JVM overloads) |
| Documentation references to existing/nonexistent code | `test_markdown_code_spans.py`, `test_semantic_source_attribution.py` |
| Repeated conceptual entities across documents | `test_dedup.py` cross-file collision cases |
| Renamed/modified/deleted files | `test_incremental_id_collision.py`, `test_update_partial_manifest.py`, watch/update tests |
| Truncated semantic responses | `test_chunking.py`, `test_5072_splittable_under_cap_retry.py`, `test_partial_cache.py` |
| Hollow responses | `test_llm_backends.py` (#2880), `test_hollow_fingerprint_retry.py` |
| Invalid JSON | `test_llm_parser.py`, `test_llm_parser_reasoning.py` |
| Incorrect source attribution | `test_chunking.py` out-of-scope cases, `test_semantic_source_attribution.py` |
| Interrupted extraction | `test_partial_cache.py`, `test_incomplete_build_guard.py` |
| Duplicate/conflicting model IDs | `test_duplicate_id_ast_authority.py`, `test_dedup.py` |

## Remaining limitations

- `graphify-repo.py` (the repository extraction wrapper) lives outside this
  repository; its snapshot/sanitisation behaviour could not be inspected here.
- After an AST cache schema bump, `graphify extract` on an existing graph does
  not re-extract unchanged files (the manifest-gated incremental path skips
  them); the `watch`/`update` path has a build-state epoch gate, `extract` does
  not. A forced/full extract picks up new extractor output. Recorded as G09
  follow-up rather than changed here.
- Semantic cross-file concept collisions that neither file "defines" are still
  resolved by keeping one node and warning (existing #1504 policy); the loser's
  provenance is not yet folded into the survivor at the dedup layer.
- No live local-model qualification was run in this session (no llama-server
  available); semantic extraction changes are covered by recorded-response
  fixtures and unit tests.
