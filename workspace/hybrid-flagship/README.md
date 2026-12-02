# Code Stack

**Technology and Structure Advisor**

Understand · Decide · Evolve

Make informed technical decisions throughout the lifetime of your software project.

| Product version | Runtime | Engine | Architecture | Status |
| --- | --- | --- | --- | --- |
| v0.0.3.4 (target) | Python 3.11+ | Git + Python | Standalone | Documentation update pending integration |

[Overview](#what-is-code-stack) · [Capabilities](#technical-intelligence) · [Quickstart](#quickstart) · [For agents](#agent-assisted-development) · [Architecture](#how-code-stack-works) · [Verification](#verification-and-evidence) · [Roadmap](#product-direction) · [BNAI Branch Tools](#bnai-branch-tools)

## What is Code Stack?

Code Stack is an independent technical advisor that helps humans and AI agents discover, evaluate and maintain the technologies behind software projects.

It provides revision-bound analysis, evidence-grounded recommendations and persistent technical decisions without executing the target application's code.

| Understand | Decide | Evolve |
| --- | --- | --- |
| Discover technologies and their component roles. | Compare alternatives and technical tradeoffs. | Maintain decisions as requirements change. |

## Technical intelligence

| Technology intelligence | Structure intelligence |
| --- | --- |
| What technologies belong in your project? | Where should everything belong? |
| Language inventory | Repository layout planning |
| Technology discovery | File placement reasoning |
| Component intelligence | Responsibility mapping |
| Technology comparisons | Structure comparison |
| Technical decision history | Structural evolution |
| Current capability scope varies by version. | Product direction — not yet implemented. |

The [selected source revision](https://github.com/vixttha/Code-Stack/blob/cff996c2aaeead670f0d6dec42a5e386ade12c92/README.md) describes bounded static component intelligence and 13 curated language comparison profiles. The broader product direction is not a claim of shipped functionality.

## How Code Stack works

```mermaid
flowchart TD
    P["Your software project: exact repository revision"] --> C["Code Stack: discovery, analysis, decisions"]
    C --> R["REPORT.md"]
    C --> S["code-stack.json"]
    C --> E["receipt.json"]
```

Code Stack reads a pinned Git tree, evaluates available evidence and generates three complementary output artifacts.

## Choose your starting point

| For humans | For AI agents |
| --- | --- |
| [Explore capabilities](#technical-intelligence) | [Read agent instructions](https://github.com/vixttha/Code-Stack/blob/cff996c2aaeead670f0d6dec42a5e386ade12c92/AGENTS.md) |
| [Run your first review](#quickstart) | [Load the Stack role](https://github.com/vixttha/Code-Stack/blob/cff996c2aaeead670f0d6dec42a5e386ade12c92/STACK.md) |
| [Understand the report](#understand-your-results) | [Inspect persistent state](https://github.com/vixttha/Code-Stack/blob/cff996c2aaeead670f0d6dec42a5e386ade12c92/state/README.md) |
| [Evaluate recommendations](https://github.com/vixttha/Code-Stack/blob/cff996c2aaeead670f0d6dec42a5e386ade12c92/PROPOSAL.md) | [Follow the operating workflow](https://github.com/vixttha/Code-Stack/blob/cff996c2aaeead670f0d6dec42a5e386ade12c92/WORKFLOW.md) |

## Quickstart

Review an existing Git repository using an authorized Code Stack checkout.

**Requirements:** Git, Python 3.11+, and an authorized execution environment.

From the Code Stack package root, substitute your repository and a separate output directory.

```sh
python tools/stack.py --repo /path/to/project --ref main --out /path/to/review
```

**Expected first result**

```text
review/
├── REPORT.md
├── code-stack.json
└── receipt.json
```

Illustrative expected output. Exact walkthrough verification for this README remains pending.

## Understand your results

| Artifact | Responsibility |
| --- | --- |
| `REPORT.md` | Human-readable findings, tradeoffs and recommendations. |
| `code-stack.json` | Structured observations, component intelligence and decisions. |
| `receipt.json` | Source revision, version identity and output digests. |

## Agent-assisted development

Code Stack supports portable agent-assisted reviews while keeping technical decisions under human authority.

| Entry | Responsibility |
| --- | --- |
| [AGENTS.md](https://github.com/vixttha/Code-Stack/blob/cff996c2aaeead670f0d6dec42a5e386ade12c92/AGENTS.md) | Authoritative agent entry |
| [STACK.md](https://github.com/vixttha/Code-Stack/blob/cff996c2aaeead670f0d6dec42a5e386ade12c92/STACK.md) | Technology advisor role |
| [WORKFLOW.md](https://github.com/vixttha/Code-Stack/blob/cff996c2aaeead670f0d6dec42a5e386ade12c92/WORKFLOW.md) | Review procedure and authority gates |
| [LIFECYCLE.md](https://github.com/vixttha/Code-Stack/blob/cff996c2aaeead670f0d6dec42a5e386ade12c92/LIFECYCLE.md) | Installation and recovery |
| [skills/](https://github.com/vixttha/Code-Stack/tree/cff996c2aaeead670f0d6dec42a5e386ade12c92/skills) | Portable agent capabilities |
| [state/](https://github.com/vixttha/Code-Stack/tree/cff996c2aaeead670f0d6dec42a5e386ade12c92/state) | Persistent project context contract |
| [tools/](https://github.com/vixttha/Code-Stack/tree/cff996c2aaeead670f0d6dec42a5e386ade12c92/tools) | Mechanical review engine |

```mermaid
flowchart LR
    H["Head"] --> W["Worker"] --> V["Validate"] --> A["Internal Auditor"] --> R["Head"]
```

Single agent · Sequential phases · Human authority

[Agent instructions](https://github.com/vixttha/Code-Stack/blob/cff996c2aaeead670f0d6dec42a5e386ade12c92/AGENTS.md) · [State contract](https://github.com/vixttha/Code-Stack/blob/cff996c2aaeead670f0d6dec42a5e386ade12c92/state/README.md) · [Operating procedure](https://github.com/vixttha/Code-Stack/blob/cff996c2aaeead670f0d6dec42a5e386ade12c92/WORKFLOW.md)

## Portable installation

```mermaid
flowchart TD
    P["Your repository"] --> M["main: application source"]
    P --> C["Code-Stack: dedicated advisor workspace"]
```

Adopt an approved package in its own branch without merging the advisor workspace into application source.

[Installation guide](https://github.com/vixttha/Code-Stack/blob/cff996c2aaeead670f0d6dec42a5e386ade12c92/LIFECYCLE.md) · [Recovery](https://github.com/vixttha/Code-Stack/blob/cff996c2aaeead670f0d6dec42a5e386ade12c92/LIFECYCLE.md#discover-and-resume) · [Persistent state](https://github.com/vixttha/Code-Stack/blob/cff996c2aaeead670f0d6dec42a5e386ade12c92/state/README.md)

## Verification and evidence

Engineering claims should be tied to the exact source and execution evidence that support them.

| Evidence | Meaning |
| --- | --- |
| Source identity | Exact committed revision |
| Executed checks | Actual platform-specific outcomes |
| Evidence integrity | Revision and artifact digests |
| Permanent references | Retained receipts and source links |

[Review and verification guide](https://github.com/vixttha/Code-Stack/blob/cff996c2aaeead670f0d6dec42a5e386ade12c92/AUDIT.md) · [Version history](https://github.com/vixttha/Code-Stack/branches) · [Selected source and development evidence](https://github.com/vixttha/Code-Stack/blob/cff996c2aaeead670f0d6dec42a5e386ade12c92/README.md#provenance-and-development)

## Independent by design

No mandatory companion engineering products, paid execution services or AI providers.

### BNAI Branch Tools

These are the dedicated workspaces used to develop and maintain Code Stack. The [production source](https://github.com/vixttha/Code-Stack/tree/main) remains separate.

| Tool | Responsibility | Branch |
| --- | --- | --- |
| **Version Issues Hub** | Development checkpoints and version evidence | [Open branch](https://github.com/vixttha/Code-Stack/tree/Version-Issues-Hub) |
| **Provenistem** | Product ideas, features and design context | [Open branch](https://github.com/vixttha/Code-Stack/tree/Provenistem) |
| **Dogfood Code Stack** | Technical reviews and approved state | [Open branch](https://github.com/vixttha/Code-Stack/tree/Code-Stack) |
| **Veraphify** | Historical source and architecture references | [Open branch](https://github.com/vixttha/Code-Stack/tree/Veraphify) |
| **Lydite** | Test definitions and execution receipts | [Open branch](https://github.com/vixttha/Code-Stack/tree/Lydite-Test-Vault) |
| **README HQ** | README drafts and documentation records | [Open branch](https://github.com/vixttha/Code-Stack/tree/readme-hq) |
| **Brand Identity** | Planning only; no approved identity or logo | [Open branch](https://github.com/vixttha/Code-Stack/tree/Brand-Identity) |

These links are navigation only. Each workspace is independently maintained and optional for Code Stack operation. Resolve the exact branch revision and its authoritative entry instructions before acting. Navigation does not authorize writes, integrations or releases.

## Product direction

| Direction | Purpose |
| --- | --- |
| Technology architecture foundation | Portable technical advisor |
| Advanced technology discovery | Evidence-grounded static inventory |
| Component-level intelligence | Bounded component and role analysis |
| Future intelligence | Technology comparisons, compatibility, migration and repository structure |

Development direction, not a release schedule or implementation authorization.

## Documentation

| Guide | Guide |
| --- | --- |
| [Getting started](#quickstart) | [Engine reference](https://github.com/vixttha/Code-Stack/blob/cff996c2aaeead670f0d6dec42a5e386ade12c92/AUDIT.md) |
| [Agent guide](https://github.com/vixttha/Code-Stack/blob/cff996c2aaeead670f0d6dec42a5e386ade12c92/AGENTS.md) | [Data contracts](https://github.com/vixttha/Code-Stack/blob/cff996c2aaeead670f0d6dec42a5e386ade12c92/state/README.md) |
| [Verification](#verification-and-evidence) | [Version history](https://github.com/vixttha/Code-Stack/branches) |
| [Roadmap](#product-direction) | [License and reuse](https://github.com/vixttha/Code-Stack/blob/cff996c2aaeead670f0d6dec42a5e386ade12c92/NOTICE.md) |

---

**Code Stack**

Understand the technology. Make informed decisions.

Evolve with evidence.
