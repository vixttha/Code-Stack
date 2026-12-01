# Standard VIB — safe lifecycle

## Upgrade and retirement contract

Use the owner-approved source pin and exact current installed branch SHA. Both operations are read-only plans by default. No product branch or protection settings are changed. Only apply after explicit owner approval and a reviewed plan. Do not run while a worker is active, closure is pending, or hard enforcement is enabled. By default, a staged issue awaiting reconciliation blocks upgrade and retirement. The explicit closure-capability upgrade below is an exception for package-only compatibility; it is never a retirement or integration exception.

```sh
python -m tools.lifecycle --target OWNER/REPO --expected-sha STATE_SHA upgrade --source-sha NEW_SOURCE_SHA
python -m tools.lifecycle --target OWNER/REPO --expected-sha STATE_SHA prepare-retirement
```

Add --apply --owner-approved to the selected subcommand only after review. Run from the new reviewed package checkout for upgrades. Upgrade checks that the new source descends from the old source, refuses removed package paths and collisions with adopter files, preserves all existing state and unrelated leaf objects byte-for-byte, and checks the proposed tree before a non-force ref update. Re-read after any ambiguous failure. The expected SHA is a cooperative stale-write guard; serialize owner lifecycle work with other writers and do not force-update refs. The new installation pin is recorded in the manifest, while older pins and states remain in Git history.

Retirement preparation creates a durable archive/vib/STATE_SHA ref at the exact validated installation state and verifies it. It **never deletes** the dedicated branch. If the owner later chooses to remove the installation, freeze all writers, recheck the archive and current SHA, retain evidence and external artifact backups, and delete only the exact dedicated branch via a separately authorized operation. Never delete a product or other template branch. If anything advanced, repeat archival preparation at the new SHA. Archiving Git history does not preserve expiring Actions artifacts automatically.

Phase 4 evidence: unit tests exercise real disposable Git repositories through a simulated GitHub API on public runners. This proves tree/commit/ref preservation under the tested conditions, not live GitHub retirement or an independent agent trial. No live adopter upgrade or deletion is implied.

### Alternative transport after a ref-update failure

If the GitHub REST ref mutation is unavailable, a separately owner-approved `upgrade --source-sha NEW --apply --owner-approved --prepare-only` creates and checks only the new tree and child commit. It does not move a ref. Inspect the returned exact expected old SHA, prepared SHA and tree; recheck repo identity, active work, product and installed refs. An authorized GitHub connector can advance only the dedicated ref with the exact old SHA as its lease and force disabled. Independently verify the prepared commit parent, full tree and unchanged adopter-state blobs after readback. Never automatically retry a failed mutation or fall back to a different transport without checking the actual state. This is a supported alternative path, not a claim that GitHub's REST PATCH outage has been fixed.

### Staged-preserving closure capability upgrade (reviewed opt-in)

For singleton installations whose staged PRs remain open and unmerged, an owner may review a package-only closure-capability upgrade without falsely integrating staged issues. Use the new reviewed source and exact installed SHA:

```sh
python -m tools.lifecycle --target OWNER/REPO --expected-sha STATE_SHA upgrade --source-sha NEW_SOURCE_SHA --preserve-staged
```

The read-only plan binds the source, installed SHA, product SHA, every staged issue/version, latest archive digest, original fix/candidate, PR identity and observed current head. Historical candidates must be ancestors of the current same-repository, same-product-target open PR. Old evidence is not refreshed or promoted. If the owner reviews the plan, pass `--staged-scope-sha256 DIGEST --apply --owner-approved`; prefer `--prepare-only` for independent tree review before any authorized ref movement. A changed scope, unsupported package, active work, pending closure, closed or foreign PR, non-descendant head, or changed product/installed ref refuses. The default guard and retirement refusal remain intact. Package-only upgrade preserves staged ledger and handoff bytes exactly; staged integration still needs new exact evidence and owner approval. Recheck the scope and product/installed refs before publication. This is a cooperative, non-atomic cross-API guard, not a production merge or issue closure authorization.

Integration integrity candidate: upgrades preserve existing product target designation and all debt records. A target with an explicit alternate designation requires a package pin supporting that manifest policy. An upgrade is not product integration; report unresolved staged/deferred history. Do not retarget an existing installation by editing the manifest. Separate reviewed migration and owner decision are required.

### Bounded VIB self-use deferred package preservation

After separately verified product delivery, an idle singleton VIB self-installation may inspect an exact package-only plan with `upgrade --preserve-deferred --source-sha SOURCE`. The source must be in the current product history and contain the reviewed capability. The plan returns an unsigned `deferred_package_binding` covering the exact installed commit/tree, manifest, ledger, handoff, old/new package bytes, product revision and every outstanding deferred archive occurrence/fix. The owner must independently review each retained obligation and provide `--deferred-policy FILE` containing the exact binding as `binding`, `owner_decision`, ordered `reasons` (archive_index/reason for each obligation), `approved_at` and `expires_at` (UTC integer seconds; maximum 24 hours). Apply also requires explicit owner approval and current lease. Prepare-only remains available for independent object review. No active Worker/Head, pending closure, staged or terminal debt, adopter, ordinary claim, retirement, hold release, or historical integration exemption is authorized. Existing tree checks preserve every state and unrelated file byte. The policy is not a claim clearance or a substitute for independent qualification. A failed idle transition requires a separately reviewed solution, never a generic active-work override.

The current product package bytes must also match the reviewed source, not merely contain its ancestor. The prepared/upgraded commit message records the exact approved policy SHA-256; retain the separately approved policy as durable evidence. The exact incident snapshot regression checks the present refusal and preservation boundary; it does not manufacture a product merge or qualify an active-state migration.

For a connector publication of a prepared deferred package upgrade, immediately before the ref update re-read the exact installed/product refs, package source and reviewed tree; regenerate the binding and validate the full retained policy and its expiry. Stop on any mismatch or expiry and obtain renewed exact owner approval; the prepared object alone is not authority. The only retained staged occurrence permitted under a deferred row is the explicit parked self-use #34 timing fix (original PR2 archive and matching later deferred fix); both records remain individually bound and unresolved. Other mixed staged histories refuse. No currently staged issue is eligible for this exception.

Compare the validated policy SHA-256 to the prepared commit's `VIB-Deferred-Package-Policy` trailer before publication; if the digest differs, prepare a new reviewed commit. Never publish an object carrying a different policy. The parked #34 exception is bound to original archive occurrences 11 and 39 and their digests, not later duplicate records.
