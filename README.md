# Code Stack

**Technology and Structure Advisor for software projects.** Stack helps humans and agents understand, decide and evolve technical choices. This v0.0.3.3 review candidate extends the accepted v0.0.3.2 discovery foundation with bounded static component intelligence. The broader frozen product vision includes structure intelligence; this version does not implement it or constitute an accepted release.

| Pillar | Responsibility |
| --- | --- |
| Understand | Discover technologies and map observed component roles. |
| Decide | Compare appropriate alternatives and explain evidence, tradeoffs and limitations. |
| Evolve | Preserve explicit owner decisions and reassess when requirements or evidence change. |

Stack can advise on a new or existing project. Its long-term domain includes languages, frameworks, runtimes, libraries, databases, engines, formats, build systems, protocols, development tools and deployment technologies. The additive discovery inventory covers a bounded subset of that domain; the 13 curated comparison profiles still cover languages only. Do not mistake advisory reasoning for implemented automated coverage.

## Start here

- [Agent entry](AGENTS.md) and [Stack role](STACK.md)
- [Review procedure and gates](WORKFLOW.md)
- [Installation and recovery](LIFECYCLE.md), [manifest example](install-manifest.example.json) and [state contract](state/README.md)
- [Primary portable skill](skills/code-stack/SKILL.md)
- [Original review operations](AUDIT.md), [proposal format](PROPOSAL.md), [legacy migration](MIGRATION.md)
- [License scope](NOTICE.md), [historical MIT grant](LICENSES/MIT-v0.0.3.txt)

Use the dedicated `Code-Stack` branch in a project for a reviewed installation; do not merge that workspace into application source. Read-only reasoning can use an authorized GitHub connector and pinned source without a shell. For mechanical review, use an authorized cloud execution environment with Git and Python 3.11+; no additional Python packages are required. A connector alone cannot execute the engine. No separate CLI product, MCP server, paid service, local installation or companion engineering product is required.

## Review engine

One Git ref produces a language inventory, component-level comparisons, a decision report, and an evidence receipt. The kit uses Git and Python 3.11 or newer with no Python packages to install. It scans a Git tree as data.

## Run the kit

~~~sh
python3 tools/stack.py --repo /path/to/project --ref main --out /path/to/review
~~~

Use any available branch, tag, or commit. Git worktrees and bare clones are supported. A checkout at a different commit and uncommitted files have no effect. The current Git branch is the default when `--ref` is omitted.

| Output | Contents |
| --- | --- |
| `REPORT.md` | Observed stack, additive technology discovery and coverage, language candidates by component, benefits, tradeoffs, evidence, and decisions to revisit |
| `code-stack.json` | Schema 3 inventory, additive discovery schema 1, component and toolchain signals, recommendations, Git blobs, and carried decisions |
| `receipt.json` | Exact source SHA, package and inherited engine versions, optional template pin, and SHA-256 of the report and registry |

Use [AUDIT.md](AUDIT.md) for planned work, approvals, and reruns. [STACK.md](STACK.md) reloads the steward role in a fresh session. [PROPOSAL.md](PROPOSAL.md) records a change that needs a project-specific decision.

The kit supports a broad extension inventory and a smaller curated comparison catalog. Familiar manifests give component and runtime signals. Unrecognized or ambiguous evidence stays visible for review. The report uses committed source and bundled primary references. Benchmarks, live upstream claims and passing application CI need separate proof.

## Provenance and development

Historical v0.0.3 kit: [archived source](https://github.com/vixttha/Code-Stack/tree/61a894a2fe8157a2a23c4e2ea2ecf850a9e700de/v0.0.3); [integrated baseline](https://github.com/vixttha/Code-Stack/commit/802e352157a7e5a25a70f69fca265efbe5dae76d); [historical Graphify receipt](https://github.com/vixttha/Code-Stack/blob/61a894a2fe8157a2a23c4e2ea2ecf850a9e700de/graphify/v0.0.3/receipt.json). Historical evidence is not fresh qualification.

BNAI reference [v0.0.0.3.13](https://github.com/vixttha/BNAI-Branch-native-agent-infrastructure/tree/6a8be841910a2b957907dd969f6ff5c6420dafd1) is methodology, not a dependency. Provenistem and VIB are optional independent maintainer tools; see [issue #1](https://github.com/vixttha/Code-Stack/issues/1) for the actual development checkpoint, not as installation state. No recommendation grants implementation authority.

## v0.0.3.2 — Advanced Technology Discovery (review candidate)

The additive `technology_discovery` section (schema 1 inside registry schema 3) records stable ecosystem-qualified technologies, existing component associations, dependency scopes, and committed path/blob/source evidence. Eleven categories are declared; database and communication protocol have reserved coverage, not detectors. Unknown package classification is null, and runtime/installed versions are unknown. No target code is executed, no package installation, network resolution, transitive resolution or lockfile parsing occurs. The inherited language comparison engine and its approval fingerprints retain v0.0.3 semantics; package_version identifies v0.0.3.2 separately.

Supported content: PEP 621 direct and optional Python dependencies; four package.json dependency scopes; simple Cargo dependency tables; direct go.mod requirements. Runtime constraints and recognized package/build tools, CI and deployment path signals, Godot marker, paired Unity markers and inherited Blender integration signal are bounded static evidence. Unsupported declaration forms (including URLs, aliases, conditionals, workspace/target inheritance, indirect Go dependencies and unsupported manifests), malformed inputs, unknown classifications and conflicting observations are diagnosed; they are not evidence of absence. Content limits: 256 KiB per manifest, 32 nesting levels, 16,384 parsed nodes, 2,048 manifests, 16,384 distinct evidence observations and 2,048 diagnostics. Coverage is explicitly partial when diagnostics or limits apply. Safe bounded name/version/path forms only; no arbitrary configuration snippets or credential-bearing URLs in new fields. Do not place secrets in names, paths or syntactically valid version fields. Existing legacy fields remain unchanged. Do not infer actual deployment, installed versions or runtime use from markers or declarations.

## v0.0.3.3 — Component-Level Technology Intelligence (review candidate)

Additive `component_intelligence` schema 1 inside registry schema 3 derives component profiles, boundary basis, technology associations and conservative role signals from the same pinned inventory and discovery. Existing component ownership and recommendation semantics remain authoritative. Root fallback and goal-influenced ownership are conventions, not established architecture. Planned goals reference the existing component/role key, not implemented source. Static containment and shared identity do not establish runtime dependencies. Category and scope signals are not runtime responsibility; unresolved roles, malformed and conflicting evidence, reserved coverage and limits remain visible. Exact source/path/blob/locator evidence is retained, with output caps of 2048 profiles, 16384 association units and 2048 diagnostics. No target execution or network resolution. See [frozen plan](https://github.com/vixttha/Code-Stack/blob/728d80a7f2439d342d4d1e2e0173dfb6e675c9ce/context/ideas/IDEA-000004.md) and [issue #7](https://github.com/vixttha/Code-Stack/issues/7). All owner decisions and prior registry compatibility remain separate. No runtime, release or installation authorization is asserted.
