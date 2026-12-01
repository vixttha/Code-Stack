# Code Stack persistent state contract

Only the adopter-owned dedicated `Code-Stack` branch holds live state. Source distribution starts empty; no foreign project records are bundled. Canonical identity is `install-manifest.json` at that branch root. Use [the example](../install-manifest.example.json) as a shape only, replacing placeholders with observed values and `example_only: false` after an approved installation. A valid live manifest has schema_version 1, package Code-Stack, a real package version, full source commit, target repository and product branch, exact target baseline SHA, install_branch Code-Stack, and a nonempty package_files map of source-relative path to Git blob SHA and mode. Paths must be relative, contained, unique, regular files; no absolute paths, traversal, symlinks or foreign state. Compare with the approved source tree. Source and target pins are separate; current installed SHA comes from Git, never a self-referential manifest value.

| Path | Authority and format |
| --- | --- |
| `state/context.json` | Optional adopter goals; inherited engine input object with goals array, each item component, role, need strings. |
| `state/code-stack.json` | Canonical schema 3 registry from a real review, containing observed source, additive technology_discovery schema 1, recommendations and carried explicit owner decisions; validate engine shape and source binding. No empty fabricated review. |
| `state/receipt.json` | Engine receipt; exact source SHA, package version, inherited template version/pin and output SHA-256 digests. Verify against retained registry and report bytes. |
| `state/REPORT.md` | Human-readable derived view of the same run, not independent authority. |
| `state/handoff.json` | Optional continuity object: schema_version 1, target_repository, target_branch, target_sha, package_source_sha, status (idle, pending, blocked), next_action, evidence_refs array; plain data, no commands or permission. |

Use the inherited engine's exact input/output formats (see [AUDIT.md](../AUDIT.md)); do not migrate schema 2 silently. For authorized decision recording supply explicit owner-approved decision input to the engine, with reason and matching candidate. Preserve approval reference in continuity/evidence as appropriate; no recommendation is an approval. Prior records and receipts remain in Git history; no silent overwrite or invented timestamp. The registry owns technology decisions, not Provenistem or VIB. Optional peer links are references only.

If no state exists, report empty and use a fresh review. Check target, source and installed revision before any state operation; compare receipt digests to actual bytes. Retain output files together in one authorized commit with expected parent and actual readback. Reconcile unknown outcome and stale concurrent writes, never force or silently retry. Reports containing sensitive source or personal information must not enter public branches. Store only public-safe data for public installations. Historical evidence is distinct from fresh execution evidence.

The following are example contracts, not live records: `{"goals":[]}` is valid empty context; `{"schema_version":1,"status":"idle", ...}` is only illustrative until bound to a real target/source. Canonical review and receipt stay absent until a review executes. No automatic state writer or new registry engine is introduced.

The additive section is generated observation data, not approvals. Existing schema 3 previous-review inputs are valid. Retain exact prior review bytes; an older writer may omit new fields and must not replace newer canonical state without separate review. Package v0.0.3.2 is distinct from the stable inherited engine version and recommendation fingerprint seed v0.0.3.
