# Code Stack

**Technology stewardship for software projects.** Stack helps humans and agents understand, decide and evolve technology choices. This v0.0.3.1 foundation candidate establishes BNAI Layers 1–3 around the existing v0.0.3 language review engine. It is not an accepted release.

| Pillar | Responsibility |
| --- | --- |
| Understand | Discover technologies and map observed component roles. |
| Decide | Compare appropriate alternatives and explain evidence, tradeoffs and limitations. |
| Evolve | Preserve explicit owner decisions and reassess when requirements or evidence change. |

Stack can advise on a new or existing project. Its long-term domain includes languages, frameworks, runtimes, libraries, databases, engines, formats, build systems, protocols, development tools and deployment technologies. The inherited mechanical inventory and 13 curated language profiles cover only part of that domain. Do not mistake advisory reasoning for implemented automated coverage.

## Start here

- [Agent entry](AGENTS.md) and [Stack role](STACK.md)
- [Review procedure and gates](WORKFLOW.md)
- [Installation and recovery](LIFECYCLE.md), [manifest example](install-manifest.example.json) and [state contract](state/README.md)
- [Primary portable skill](skills/code-stack/SKILL.md)
- [Original review operations](AUDIT.md), [proposal format](PROPOSAL.md), [legacy migration](MIGRATION.md)
- [License scope](NOTICE.md), [historical MIT grant](LICENSES/MIT-v0.0.3.txt)

Use the dedicated `Code-Stack` branch in a project for a reviewed installation; do not merge that workspace into application source. Read-only reasoning can use an authorized GitHub connector and pinned source without a shell. For mechanical review, use an authorized cloud execution environment with Git and Python 3.11+; no additional Python packages are required. A connector alone cannot execute the engine. No separate CLI product, MCP server, paid service, local installation or companion engineering product is required.

## Inherited review engine

One Git ref produces a language inventory, component-level comparisons, a decision report, and an evidence receipt. The kit uses Git and Python 3.11 or newer with no Python packages to install. It scans a Git tree as data.

## Run the kit

~~~sh
python3 tools/stack.py --repo /path/to/project --ref main --out /path/to/review
~~~

Use any available branch, tag, or commit. Git worktrees and bare clones are supported. A checkout at a different commit and uncommitted files have no effect. The current Git branch is the default when `--ref` is omitted.

| Output | Contents |
| --- | --- |
| `REPORT.md` | Observed stack, language candidates by component, benefits, tradeoffs, evidence, and decisions to revisit |
| `code-stack.json` | Schema 3 inventory, component and toolchain signals, recommendations, Git blobs, and carried decisions |
| `receipt.json` | Exact source SHA, template version, optional template pin, and SHA-256 of the report and registry |

Use [AUDIT.md](AUDIT.md) for planned work, approvals, and reruns. [STACK.md](STACK.md) reloads the steward role in a fresh session. [PROPOSAL.md](PROPOSAL.md) records a change that needs a project-specific decision.

The kit supports a broad extension inventory and a smaller curated comparison catalog. Familiar manifests give component and runtime signals. Unrecognized or ambiguous evidence stays visible for review. The report uses committed source and bundled primary references. Benchmarks, live upstream claims and passing application CI need separate proof.

## Provenance and development

Historical v0.0.3 kit: [archived source](https://github.com/vixttha/Code-Stack/tree/61a894a2fe8157a2a23c4e2ea2ecf850a9e700de/v0.0.3); [integrated baseline](https://github.com/vixttha/Code-Stack/commit/802e352157a7e5a25a70f69fca265efbe5dae76d); [historical Graphify receipt](https://github.com/vixttha/Code-Stack/blob/61a894a2fe8157a2a23c4e2ea2ecf850a9e700de/graphify/v0.0.3/receipt.json). Historical evidence is not fresh qualification.

BNAI reference [v0.0.0.3.13](https://github.com/vixttha/BNAI-Branch-native-agent-infrastructure/tree/6a8be841910a2b957907dd969f6ff5c6420dafd1) is methodology, not a dependency. Provenistem and VIB are optional independent maintainer tools; see [issue #1](https://github.com/vixttha/Code-Stack/issues/1) for the actual development checkpoint, not as installation state. No recommendation grants implementation authority.
