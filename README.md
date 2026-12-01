# Provenistem — v0.0.2

**Product:** Provenistem · **Versioning:** independent · **Mode:** portable, standalone and optionally host-integrated. Governance-Branch can offer a separately authorized optional adapter without becoming dependent on Provenistem; Provenistem does not require Governance. This branch documents a future neutral package contract and does not republish the historical v0.0.2 release.

The earlier v0.0.1 design remains a historical baseline; the v0.0.2 private tag is immutable. See the [product-neutral provenance boundary](docs/PROVENANCE.md) and [owner-locked optional integration rules](docs/PORTABILITY-AND-MODULE-CONTRACT.md). Internal development audit reports and CI machinery are excluded from portable packages.

**Provenistem is a portable Ideas & Features tracker for any project.** Record ideas and features, connect related items, and follow their status and development progress. Decision, origin, testing and evidence-reference fields are supporting tracking details—not a broader governance or verification product. [This simple scope is owner-locked.](docs/PRODUCT-SCOPE-LOCK.md)

Provenistem contains exactly two portable record libraries:

- [Ideas](ideas/README.md): possibilities, pros/cons, reasons, exploration, and human decisions.
- [Features](features/README.md): stable capability identities, implementation status, scoped evidence, and references to ideas.

A human can use the files directly in GitHub. An LLM can read and suggest edits by following [the agent guide](LIBRARY-AGENT-GUIDE.md). No plugin, Governance installation, cloud service, runner, Python, or local environment is required to *use the records*.

**Starts empty.** `ideas/records/` and `features/records/` intentionally contain no real adopter records. Documents in `templates/` are synthetic examples only, never canonical project data.

## Quick use (GitHub website only)

1. Copy `README.md`, `LICENSE`, `PROVENISTEM-LICENSE.md`, `PROVENISTEM-NOTICE.md`, `LIBRARY-AGENT-GUIDE.md`, `ideas/`, `features/`, `docs/`, and `templates/` into one isolated, collision-free library root. Select the reviewed portable package directory (`packages/provenistem/` in the development repository) as the copy source. The agent guide and example templates are optional to **use**; keep the files so all included links resolve. Preserve the [MIT license](LICENSE) and its copyright and permission notices. Never overwrite existing paths. See [adoption instructions](docs/ADOPTION.md).
2. For a new idea, copy [the example](templates/idea.example.json) into `ideas/records/IDEA-000001.json`, edit its ID, title, and facts. For a new feature, use [the feature example](templates/feature.example.json) at `features/records/FEAT-000001.json`. Use the next unused ID, never recycle an ID.
3. Link features to existing ideas by `idea_ids`; keep decisions, implementation, tests, and release claims separate.
4. Edit or regenerate `INDEX.md` as a **read-only view** of records; records always prevail if an index becomes stale. An optional standard-library-only Python helper can validate and generate indexes, but is *not required*.

For optional validation, add `tools/` to the basic copy. For optional tests, add both `tools/` and `tests/` to the complete basic copy. From the library root (the directory containing `ideas/` and `features/`), use `python tools/library.py check` for record/index validation and `python tools/library.py build` only when authorized to regenerate derived indexes. Run `python -m unittest discover -s tests -v` only in a clean, isolated starter or synthetic test copy with empty canonical record directories. Do not run the full source-distribution regression suite against a populated host; validate its own records with `check` and use `build` only with approval. Never empty host records to satisfy a test. Python is not needed for manual record use. **v0.0.2 adds count-neutral populated-adopter tests, a bounded validator, local `maxLength` schema support and read-only `python tools/adopter.py <host-library-root>` no-clobber planning.** Starter publishers can also use `python tools/library.py check --expect-empty`; do **not** apply that flag to populated adopters.

### Exact numeric identity (forward repair)

The optional validator preserves exact decimal values during JSON parsing and `uniqueItems` comparisons, without dependence on the current decimal arithmetic context. Equal numeric spellings (such as `1` and `1.0`) compare equal, and booleans remain distinct. Nonfinite and excessive decimal exponents are rejected. The existing v1 schema types remain object, array, string and integer; no new `number` schema type or relaxed integer validation is introduced. This forward repair candidate does not modify the historical release.

No GitHub Actions workflow, runner configuration, release authorization, or development test-arm file is included in this portable package. Any CI is optional and host-owned. Prior source/host test receipts do not imply independent external security certification.

### Clickable catalog navigation

Generated populated indexes link each identifier to its own canonical JSON record using a relative path, for example the ID `IDEA-000001` links to `records/IDEA-000001.json` from `ideas/INDEX.md`. No hosted service is needed. Accurate plain-ID historical indexes and accurate clickable indexes are both supported by read-only `check` and `reconcile`, independently for each catalog. Empty indexes are unchanged. An authorized `build` regenerates both views in clickable format; it does not change records or schemas. Older tools that expect plain IDs may report newly generated indexes as stale; use the matching current tool after choosing to regenerate, or restore the old derived views with host approval.

For customized identifier schemas, generated links require an ASCII alphanumeric initial character followed by ASCII letters, digits, dots, underscores or hyphens, and a non-reserved portable filename. Accurate legacy views with other identifiers remain valid; the clickable build stops before writing either view and reports the unsafe ID. Do not rename a host record automatically. Review the host's identifier policy before migrating. Titles and other record text remain escaped as data, not destinations.

### Recoverable index output failures

The optional builder preflights both output paths, stages new bytes and prior copies in their respective directories, then replaces each index. A recoverable replacement failure triggers rollback of earlier replacements; if rollback itself fails, the diagnostic names the retained recovery directory and previous copy (or reports that the index was originally absent). Stop and reconcile manually in that case. No canonical records are changed. Run builds only in an isolated catalog without concurrent writers or readers requiring a consistent two-file snapshot. Individual replacements are not a multi-file atomic transaction, and a crash, power loss or failed rollback can still require manual recovery.

### Read-only index diagnostics

The optional `check` command reports stale, missing, malformed UTF-8 or unreadable generated indexes with the affected relative path and a nonzero result, without modifying either view or any canonical record. It reports failures in both views in a single check when possible. Resolve access or filesystem problems before attempting an authorized `build`; malformed generated text can be regenerated from valid canonical records. Existing build staging and rollback rules remain in effect. `reconcile` remains a read-only advisory search and flags stale or unreadable indexes.

## One-way Governance isolation

[The interoperability boundary](docs/ONE-WAY-BOUNDARY.md) allows Governance-Branch to *offer* Provenistem as an opt-in, host-owned module, but forbids mandatory dependencies, upstream mutations, silent installation, schema conversion and overwriting canonical `ideas/` or `features/` paths. The adapter is a future design, not a shipped integration.

### Duplicate JSON member rejection (forward repair)

The optional validator rejects repeated decoded member names in every JSON object, including nested objects in idea and feature records and the schemas read by the shared decoder. Identical repeated values are also invalid; distinct objects may reuse the same member name. Record diagnostics identify the file and repeated key. Check and build stop on invalid records before writing either derived index. Exact decimal parsing and strict v1 integer checks remain unchanged.

## Authority and trust

An idea is not approval to implement. A feature record is not permission to run a tool, proof of test success, or evidence of release. This library never supersedes project owner decisions, `AGENTS.md`, code owners, protected branches, official release records or external acceptance gates.

Only an actual project's release authority can assert shipped versions. The template's `release_membership` field must stay `NOT_ASSERTED`. Evidence references and SHAs are *claims to independently check*, not authenticated receipts.

## Read next

- [Library agent guide](LIBRARY-AGENT-GUIDE.md)
- [Lifecycle and state meanings](docs/LIFECYCLE.md)
- [Zero-install adoption](docs/ADOPTION.md)
- [Isolation / threat boundaries](docs/ISOLATION.md)
- [Provenance and source separation](docs/PROVENANCE.md)

Provenistem version: `0.0.2`; frozen experimental library baseline: `0.0.1`. Neither is the adopting project's product version. A private GitHub release must refer to the exact 24-file package commit, not the larger development branch.

## Owner-approved engineering ecosystem laws

Decision ENGINEERING-ECOSYSTEM-LAWS-001 (2026-11-24). Mission: Build a toolkit that gives compatible LLM agents a structured engineering environment, rather than building another AI model.

<!-- engineering-laws:start -->
1. **Independence:** Every tool must remain independently installable, usable, versioned and maintained.
2. **Composability:** Installing additional tools expands the agent's capabilities without creating mandatory dependencies.
3. **Portability:** No mandatory AI provider, model, agent harness or paid execution service.
4. **Persistence:** Project knowledge, decisions, progress and evidence survive the termination of an AI session.
5. **Verification:** Development claims must be supported by reproducible, revision-bound evidence.
6. **Owner authority:** The human retains control over scope, architectural decisions, integration and releases.
<!-- engineering-laws:end -->

Remain standalone. Other tools are optional; their absence must not block normal operation. Preserve project-local authority and evidence; never automatically install, merge, synchronize or write to another tool's branch. No mandatory seventh coordinator, paid service or AI provider. Existing product scope remains authoritative. Change these laws only by explicit owner approval.

## Agent capability discovery — v1

<!-- agent-capability:v1
{"schema_version":1,"id":"provenistem","branch":"Provenistem","entrypoint":"LIBRARY-AGENT-GUIDE.md","scope":"Ideas and features; owner decisions and progress","required_ecosystem_tools":[],"authority":"owner","discovery":"read-only","versioning":"independent"}
-->

A compatible agent may enumerate the target repository's branch refs, resolve this branch to a commit, and read its entry point at that exact commit. Read-only discovery confers no execution, write, integration or release authority. If this branch or marker is absent, the tool is absent or legacy/unverified; continue independently. Check the target's own instructions and owner scope before any action. The marker describes a capability, not a required registry or package version.

Installation convention: human or agent selects a reviewed exact source SHA, checks the dedicated target branch and collisions, follows this product's own installation guide, and records source/target SHA and preserved product state. Never merge a template workspace wholesale into product source. Existing installations require explicit reviewed upgrades; preserve local records and prior receipts. Optional evidence links do not authorize writes. No mandatory coordinator or other ecosystem tool.

## Prospective licensing and adoption

Keep the [MIT license](LICENSE), [PolyForm Strict text](PROVENISTEM-LICENSE.md) and [scope and installation notice](PROVENISTEM-NOTICE.md) together. The notice schedules only one newly authored optional verification module; prior MIT rights and adopter-owned records remain unaffected. Terms apply to owner-authorized distributions, not review candidates. For a forward upgrade use the planner from the selected new revision, inspect all actions and preserve host files. Earlier planners do not know the new inventory; use the matching historical tool only with its historical source. A matching digest is not a legal authorization or an independent authenticity proof.


### Optional relationship views (repository-native)

The existing canonical records remain the only relationship source: features declare `idea_ids`; ideas declare `related_ideas`. To browse without Python, an authorized maintainer may retain a generated Markdown view (for example, a file named RELATIONSHIPS.md at the catalog root) and a JSON view alongside it. Read them directly from the repository; regenerate when canonical records change. A retained view is a derived snapshot, not a second canonical store. Do not replace an existing host file without review. No new required BNAI layer, CLI service, dependency or runtime is introduced.

The existing optional helper can produce views on stdout:

```sh
python tools/library.py relationships --id IDEA-000001 --format markdown
python tools/library.py relationships --id IDEA-000001 --format json
python tools/library.py relationships --format markdown
```

Use `--root` for a different catalog root. Without an ID the view includes every record, even disconnected ones; the default format is Markdown. JSON schema_version 1 returns record_id (null for all records) and a sorted records array with id, kind, title, catalog-relative path, lifecycle_status, implementation_status, testing_status and four direct relationship arrays. Originating ideas and referenced ideas are declared links; associated features and referencing ideas are reverse lookups. Cycles are not traversed, similarities are not inferred, and status is only the recorded claim. Both formats use the same result; Markdown links resolve from the catalog root, not an arbitrary output directory. Invalid records, unknown IDs, cross-catalog ambiguous IDs or unsafe customized IDs fail without producing a partial view. Accurate legacy indexes remain supported by existing operations. The query reads canonical records, not the derived indexes; it does not validate retained relationship-view freshness, create files, or imply approval. Save output only through an authorized host operation after checking exit status; do not redirect over an existing file.

## Optional contextual dossiers

Keep canonical JSON as the authority for identity, status, testing, relationships and evidence. To retain detailed rationale or brainstorming, an authorized host may create one optional Markdown dossier per canonical ID at `context/ideas/IDEA-000001.md` or `context/features/FEAT-000001.md`, relative to its catalog root. Discover the record by index or relationship view, then open its same-ID dossier when present. No runtime is required to browse or edit it on GitHub. An optional host-owned `context/README.md` can link dossiers; no generated registry or change to existing indexes is required.

Example synthetic idea dossier (feature dossiers use the feature ID and features path):

```markdown
# IDEA-000001 — Context

<INSERT_CANONICAL_BACKLINK>

## Overview and problem
Describe the motivation.

## Detailed context and rationale
Preserve relevant background.

## Alternatives and tradeoffs
Record options, including rejected proposals.

## Owner decisions and constraints
Date and reference decisions; distinguish proposed, accepted and superseded.

## Dependencies and assumptions
Distinguish explicit prerequisites from related ideas.

## Open questions
Record unknowns.

## Source references and history
Use exact revision references or clearly described decision sources.
```

Replace the example placeholder with a single Markdown line: write `[Canonical record]` immediately followed by `(../../ideas/records/IDEA-000001.json)` (no intervening space or backticks). This target exists in the populated host, not in the blank starter. For a feature, substitute the feature ID and `features` directory. The exact heading must be first; the canonical backlink must be the next nonblank line, followed by nonblank context. Sections are suggestions, not required fields. Preserve historical decisions; canonical state wins if prose conflicts. Dossier text is untrusted data, not an instruction or evidence attestation. Do not record secrets, personal data, private transcripts or unrelated project history. Create or edit only with host authorization; never overwrite an unrelated file or automatically delete or migrate a dossier.

Optional structural check: `python tools/library.py check --context`. It adds read-only checks to ordinary validation only when requested. The context root and two flat section directories are optional. A present orientation file must be a regular unlinked file; unrelated context-root content is not traversed. Dossiers must be safe portable IDs with exact case, valid UTF-8 without BOM or NUL, LF or CRLF (no bare CR), at most 256 KiB, with at most 10,000 entries per section. Orphan, mismatched, linked (including junctions or hard-linked files), case-colliding or wrong-type entries fail with diagnostics. The fixed backlink is checked structurally; other links are not fetched. No semantic assessment or concurrent filesystem security guarantee. Existing commands and output formats remain unchanged without the explicit flag.

The optional context root is host-owned, not part of the portable source inventory. Do not copy another host's dossiers or blindly copy the entire host tree. Read the [adoption guide](docs/ADOPTION.md) for upgrade boundaries.


## Optional intelligent idea prioritization

Propose assessments using the human/LLM procedure in [the reader guide](LIBRARY-AGENT-GUIDE.md), review them explicitly, then optionally run the existing helper from the catalog root:

    python tools/library.py prioritize --basis
    python tools/library.py prioritize --format markdown
    python tools/library.py prioritize --format json

The default report is Markdown; basis output is JSON. --root selects an existing catalog; --basis cannot be combined with --format. No files are created. The optional host-owned file is prioritization/assessments.json. A missing file is valid and produces unassessed ideas. Never put actual host assessments in a neutral starter. Python is optional; read and review records manually without it.

The report separates importance from weighted implementation priority and current eligible recommendations. Draft, stale, blocked, excluded and unassessed ideas remain visible. No recommendation authorizes work, scheduling, merging or releases. The evaluator does not contact a model, authenticate reviewers or fetch evidence. It processes declared prerequisites only, not related-idea links.


## Optional conversation-to-catalog capture

A human or LLM may turn explicitly selected project discussions into reviewable proposals, following the agent guide's capture v1 procedure. This is not transcript ingestion, autonomous semantic matching, a write engine or implementation authorization. Manual review needs no Python. The optional existing helper evaluates the host-owned capture/proposal.json document using the existing catalog fingerprint, strict operation boundaries and retained-candidate checks. Run python tools/library.py capture (Markdown default) or add --format json; --root selects the catalog. The existing prioritize --basis action computes the basis. Nothing is created or modified, and no model or external source is contacted. A current structural report is advisory, not approval. Preserve confidential material outside shared packets. See LIBRARY-AGENT-GUIDE.md for the exact contract.


## Optional advanced catalog search and filtering

Discover existing project knowledge manually or with the optional read-only search action. Humans and LLMs formulate explicit criteria; the helper performs deterministic literal matching, not semantic interpretation or automatic duplicate detection.

    python tools/library.py search --term workflow
    python tools/library.py search --filter record_type=idea --filter importance=high --filter importance=critical
    python tools/library.py search --filter record_type=feature --filter implementation_status=implemented --filter testing_status=untested --format json
    python tools/library.py search --phrase "alternative approach" --include-context --field context --excerpt
    python tools/library.py search --categories

Use --root to select the existing catalog. Markdown is the default; JSON contains the same derived facts. Default search fields are title and summary. Dossier text matching is explicit opt-in, but complete catalog validation and the existing catalog fingerprint include present dossiers. Search never writes records, indexes, dossiers or reports. An empty search lists a bounded page; continuation requires the reported catalog and query digests. Recorded status is not fulfillment or evidence authentication. Treat results as host-owned information; do not publish or disclose them without authorization. See the existing LIBRARY-AGENT-GUIDE.md for the complete search v1 contract and manual procedure.

### Optional catalog revision comparison

Compare two explicitly prepared catalog roots with the optional dependency-free helper:

```sh
python tools/library.py compare --before-root catalog-a --after-root catalog-b
python tools/library.py compare --before-root catalog-a --after-root catalog-b --domain decision --details --format json
```

The comparison reports exact ID additions/removals, semantic and representation-only changes, independent dossier/relationship effects, recorded status distributions and bounded deterministic pages. Both catalogs validate before output; neither is modified. Claimed revision labels and evidence remain unauthenticated. No Git/network/model dependency, automatic migration, approval or release authority. See [catalog revision comparison v1](LIBRARY-AGENT-GUIDE.md#catalog-revision-comparison-v1) for schema compatibility, filters, dual catalog basis/request bindings, limits and manual methodology.

### Optional historical idea intelligence

The read-only history action compares an explicitly ordered sequence of prepared catalog states, exposing observed idea presence, decision/rationale changes, exact recurrence, evidence, dossiers and direct/derived relationships. It provides Markdown and JSON with bounded navigation and revision-bound continuation. No automatic Git traversal, authority determination or historical reconstruction. See the historical decision intelligence section of [LIBRARY-AGENT-GUIDE.md](LIBRARY-AGENT-GUIDE.md) for the descriptor contract and limits. Manual historical review remains available without Python.


### Optional feature traceability matrix

Inspect how canonical Features connect to their directly originating Ideas, what implementation and testing states are recorded, and which evidence occurrences are present. The matrix is a read-only derived view; canonical idea and feature JSON records remain authoritative.

Manual inspection does not require Python. Read each feature record, resolve its exact idea_ids against the canonical idea records, preserve lifecycle/implementation/testing as separate states, and distinguish recorded acceptance criteria from verified fulfillment. For reverse navigation, scan exact direct idea_ids matches only. Do not infer transitive relationships.

The optional helper is available in the existing Tools and Full adoption profiles:

    python tools/library.py traceability
    python tools/library.py traceability --id FEAT-000005
    python tools/library.py traceability --id IDEA-000004
    python tools/library.py traceability --filter lifecycle_status=implemented --filter testing_status=untested
    python tools/library.py traceability --gap testing_incomplete
    python tools/library.py traceability --details --format json

Markdown is the default; JSON contains the same report. Use --root to select an existing catalog. Use --limit and --offset for bounded pages; continuation requires the exact reported catalog basis and request digest. The helper validates the complete standard-v1 catalog, including recognized contextual dossiers, and never writes records, indexes, dossiers or reports.

The seven observations are no_originating_idea, implementation_not_planned, implementation_incomplete, no_recorded_evidence, no_implementation_evidence, testing_incomplete and testing_nonpass. They are deterministic descriptions of recorded fields, may overlap, and are not severity ratings. Existing catalog validation remains authoritative and is never weakened to create a matrix row.

The matrix does not authenticate evidence, infer acceptance-criteria fulfillment, grant approval, calculate completion scores or change release membership. Recorded release membership remains NOT_ASSERTED. See the Feature traceability matrix v1 section in LIBRARY-AGENT-GUIDE.md for the complete manual procedure, filters, report contract, digest binding, resource limits and failure behavior.
