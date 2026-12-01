# Veraphify — Code Stack
Version-specific evidence workspace using Veraphify v0.0.9 ([installation source](https://github.com/vixttha/Veraphify/tree/add4a029312c958a5e126990fc49e802c0112c27)). See [installation pin](installation.json), [engineering laws](ENGINEERING-LAWS.md), and [upstream reuse terms](https://github.com/vixttha/Veraphify/blob/add4a029312c958a5e126990fc49e802c0112c27/docs/reuse.md).

| Version | Exact Code Stack source | Evidence scope |
| --- | --- | --- |
| v0.0.1 | [historical source](https://github.com/vixttha/Code-Stack/tree/1d9c7142599193c43f70769e0f8388761c7d1bd5) | [manifest](manifests/v0.0.1.json) |
| v0.0.2 | [historical source](https://github.com/vixttha/Code-Stack/tree/0d291a47f5ab8f6ea3f9b64aecc82aa3617be052) | [manifest](manifests/v0.0.2.json) |
| v0.0.3 | [historical source](https://github.com/vixttha/Code-Stack/tree/61a894a2fe8157a2a23c4e2ea2ecf850a9e700de) | [manifest](manifests/v0.0.3.json) |
| v0.0.3.1 | [integrated snapshot](https://github.com/vixttha/Code-Stack/tree/da61fb92b41f024481b739709757954bdd56ded1) | [manifest](manifests/v0.0.3.1.json); acceptance pending at observation |

[Catalog](catalog.json) describes the inputs and historical status. All four archives are published and verified in [archive pins](archive-pins.json) and [successful public run](https://github.com/vixttha/Code-Stack/actions/runs/46564834036). [Freeze record](freeze.json) and [future synchronization procedure](SYNCHRONIZATION.md) preserve the authorized batch. The original historical Graphify pairs are preserved unchanged in `historical/`; they name Blender-Agent as their original source, and are not native Veraphify imports. Fresh maps use Code Stack's own commits and the pinned Graphify v0.0.8 producer.

The [historical archive workflow](history/workflows/veraphify-archive.yml) is preserved but no longer active. The [read-only preservation workflow](.github/workflows/verify-frozen-archive.yml) replays the frozen batch on a free public Ubuntu runner. Future publication requires separate owner approval. Native tests of the Code Stack product are not part of this graph run. Feature maps are curated, not exhaustive semantic graphs; source inventories cover each pinned version's files. Foundation documentation is structural evidence, not behavioral proof. No product release or integration is authorized.

To retrieve a citation, read the version's source and archive SHA-256 pins, then run `node veraphifiy.mjs lookup --archive archives --project vixttha/Code-Stack --version VERSION --source SHA --archive-sha256 DIGEST --feature feature:ID` in an authorized cloud checkout. See the [upstream walkthrough](https://github.com/vixttha/Veraphify/blob/add4a029312c958a5e126990fc49e802c0112c27/docs/adopter-walkthrough.md).

<!-- agent-capability:v1
{"schema_version":1,"id":"veraphify","branch":"Veraphify","entrypoint":"README.md","scope":"Version archive and exact-source citations","required_ecosystem_tools":[],"authority":"owner","discovery":"read-only","versioning":"independent"}
-->

Current status: [post-closure synchronization receipt](SYNCHRONIZATION.md#v0031-completion-synchronization). Frozen original observations and archive pins remain unchanged.

Candidate v0.0.3.2: [manifest](manifests/v0.0.3.2.json), [batch pins](archive-pins-v0.0.3.2.json), [verification](evidence/v0.0.3.2/verification.json). Native verified candidate; publication to Veraphify requires separate owner approval.
