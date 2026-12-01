# Future version synchronization — owner-controlled

The frozen four-version batch is immutable. The [original one-shot workflow](history/workflows/veraphify-archive.yml) is preserved verbatim as historical evidence, not an active workflow.

1. **Head:** resolve the requested version and exact product commit/tree; record owner authorization to archive and actual product status. VIB and other tools may supply evidence but confer no authority.
2. **Worker:** prepare a uniquely named manifest with pinned source, inventory, specific anchors and coverage limitations. Same version/source is a read-only no-op. Same version/different source is a conflict: preserve observations and obtain separate owner disposition or approved snapshot identity. Never replace an existing archive.
3. **Validate:** use ordinary free public hosted runners, exact installed Veraphify and pinned Graphify producer. Verify source, unique anchors, MCP, deterministic rebuild, native import, verify and all implementation lookups. Retain archive/graph digests and run/attempt receipts. Failures block publication and remain recorded.
4. **Internal Auditor:** same agent sequentially compares candidate against current Veraphify head; verify frozen files, native pins, new source/receipt identity and append-only scope. No force, overwrite, or automatic cross-branch writes.
5. **Head:** obtain separate owner approval of exact publication candidate and expected parent, then non-force update Veraphify alone. Read back branch, tree, archive and pins. Append a new batch pins file and derived catalog row, never rewrite the old pins or freeze record. Re-run preservation checks. Product acceptance/release is separate.

No scheduled ingestion or automatic publication. No mandatory dependency on VIB, Provenistem or Lydite. The existing freeze check verifies the original batch only; future batches require separately pinned validation. Source inventory and curated evidence are not exhaustive semantic graphs or actual product test executions. Never publish private source. Stop on concurrency or mismatched pins. No advanced qualification without owner approval.
