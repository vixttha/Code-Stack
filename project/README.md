# Code Stack project test records

- [Native case catalog](cases.md) (validated using the installed Lydite catalog validator)
- [Exact revision case plan](case-plan.json)
- [Coverage boundaries](COVERAGE.md)
- Execution receipts are appended under `receipts/run-<id>-attempt-<attempt>/` by the isolated public-runner workflow after actual native unittest execution.

31 distinct native case identities; 65 version-specific occurrences across four source snapshots. The synthetic starter and 14 language example packages remain unchanged and are not Code Stack results. The adapter records actual Python unittest outcomes against separately fetched product commits; it does not represent the upstream Lydite shared-observation receipt schema or replace product acceptance. The native Lydite catalog validator checks the actual project catalog, not just the starter. No product files or other branches are written.

Current status: [post-closure evidence reconciliation](COVERAGE.md#v0031-completion-synchronization). Existing case catalog and test receipts remain authoritative for execution outcomes.
