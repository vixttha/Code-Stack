# Host-managed installation profiles

Code-Stack supports three host-managed homes for the operations below. This is an additive adoption route. Legacy package and dedicated branch instructions continue to govern their original formats. Choose one home explicitly. A host can implement this interface independently. No peer agent or particular model is required.

| Home | Installation | Supported operation |
| --- | --- | --- |
| dedicated | Separate `refs/heads/Code-Stack`, state under `agents/Code-Stack/` | Generate and recover a full Git technology review |
| default | Resolve the current GitHub default branch, state under `agents/Code-Stack/` | Generate and recover a full Git technology review |
| local | Selected Windows, Linux or macOS folder, `.bnai/instances/stack.json` | Classify bounded source files and recover language counts by folder digest |

## Install and resume

1. Obtain an authorized 0.0.3.4-dev payload at `b125b99f7327752d0e71faa945ce1993cad9b6fd` with the applicable notices. Review the package hashes and host permissions. Keep host policy and executable code outside untrusted project data. Pin [host_profiles.py](host_profiles.py) from this support revision separately. It uses Python 3.12 and the standard library.
2. Preview the project, scope, source, entry, instance ID and intended writes. Require owner authorization. Refuse occupied paths, aliases, escaping links, mismatched state or an unknown prior operation. Preserve unrelated files and instructions.
3. For GitHub, bind the numeric repository ID, owner/name, target ref and exact project commit before installation. Keep the installation head independently pinned. For an embedded home check that subsequent installation changes touch only authorized agent paths. For local, bind a stable project ID to the canonical folder and filesystem identity. Verify the embedded package digests, state checksum and revision. Local mode also works in a checkout and requires no remote.
4. Call `supported_operation(identity, mode=..., instance=..., target=..., home=..., default_ref=...)` with independently verified observations. For GitHub use the installation.json object, target tuple (repository ID, owner/name, full target ref, commit), home tuple (full installation ref, relative path with trailing slash) and observed default ref. For local use the identity object extended with the snapshot instance, project ID as target and relative file path as home. Reject errors. This function checks product compatibility. The host still checks trust, containment, live heads and action authority.
5. For Git use tools/stack.py with the exact target and template commits. Check the receipt, report and registry. For a folder use tools/audit.py classify with the approved inventory and recheck the folder digest. Full component discovery and decision recording require separate Git evidence. Use an expected revision and exclusive write, stage and read back the result. For GitHub use `verify_outputs(identity, files)` on the complete result filename-to-bytes mapping against the trusted manifest. Reopen in a new session and validate again. Stop on drift. Reconcile interrupted publication before retry. Preserve records and prior pins across authorized upgrade, rollback and detach. Never synchronize automatically.

Run `python -B test_host_profiles.py` from this repository. The [reference host](https://github.com/vixttha/Kelzorithen/tree/1e1bfd410c1920f9320622509f08368b5cbac5ee) demonstrates both public layouts and the local snapshot format. Follow its worker commands for local installation, operation and recovery. The GitHub fixtures are read-only examples. Each adopter supplies its own authorization and pins. No redistribution rights or automatic upgrades arise from profile support.
