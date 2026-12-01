"""Bootstrap VIB from an installed branch; serialize cooperative handoffs on GitHub."""
import argparse
import ast
import copy
import hashlib
import json
import os
import re
import random
import sys
import time
import uuid
from tools import checkpoint, install

PHASES = ("Worker", "Validate", "Internal Auditor", "Head")
ACTIVE_KEYS = {"issue", "version", "phase", "next_action", "fix_sha",
               "candidate_sha", "pull_request", "evidence"}
PIN_KEYS = {"integration_base_sha", "integration_merge_sha"}
PARALLEL_HANDOFF_SCHEMA = 2
# Historical reader capability is not production activation authority.
EXPERIMENTAL_PARALLEL_ENABLED = False
SELF_USE_HELD_ISSUES = (37, 40, 53)
HANDOFF = "ledger/handoff.json"
LEDGER = "ledger/issue-versions.json"

def text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing {label}")
    return value

def issue_number(value):
    if type(value) is not int or value <= 0:
        raise ValueError("Invalid GitHub issue or PR number")
    return value

def evidence_run(repo, link):
    pattern = re.compile(r"https://github\.com/" + re.escape(repo) +
                         r"/actions/runs/([1-9][0-9]*)/attempts/([1-9][0-9]*)", re.I)
    match = pattern.fullmatch(link) if isinstance(link, str) else None
    if match is None:
        raise ValueError("Use exact repository GitHub Actions run-attempt URLs")
    return tuple(map(int, match.groups()))


def evidence_links(repo, links):
    if not isinstance(links, list):
        raise ValueError("Use exact repository GitHub Actions run-attempt URLs")
    identities = [evidence_run(repo, link) for link in links]
    if len(set(identities)) != len(identities):
        raise ValueError("Duplicate evidence link")
    return links

def validate_active(active, ledger):
    if not isinstance(active, dict) or set(active) not in (ACTIVE_KEYS, ACTIVE_KEYS | PIN_KEYS):
        raise ValueError("Invalid active handoff schema")
    issue_number(active["issue"])
    if checkpoint.bindings(ledger).get(active["issue"]) != active["version"]:
        raise ValueError("Active issue mapping does not match ledger")
    if active["phase"] not in PHASES:
        raise ValueError("Invalid handoff phase")
    text(active["next_action"], "next action")
    fields = [active["fix_sha"], active["candidate_sha"], active["pull_request"]]
    if any(v is not None for v in fields):
        install.require(install.SHA, fields[0], "fix revision")
        install.require(install.SHA, fields[1], "candidate revision")
        issue_number(fields[2])
    if active["phase"] in ("Validate", "Internal Auditor") and any(v is None for v in fields):
        raise ValueError("Verification handoff requires a fix, candidate and PR")
    if PIN_KEYS <= set(active):
        if active["phase"] == "Worker" or any(v is None for v in fields):
            raise ValueError("Integration pins require a candidate")
        for key in PIN_KEYS:
            install.require(install.SHA, active[key], key)
    evidence_links(ledger["repository"], active["evidence"])
    if active["phase"] == "Internal Auditor" and not active["evidence"]:
        raise ValueError("Auditor handoff requires evidence references")
    if active["phase"] == "Worker" and (any(v is not None for v in fields) or active["evidence"]):
        raise ValueError("Worker handoff must not carry stale verification")
    if active["evidence"] and any(v is None for v in fields):
        raise ValueError("Evidence requires a candidate")

def supports_parallel_package(files):
    """Capability declaration in the already verified, owner-pinned reader."""
    try:
        tree = ast.parse(files.get("tools/session.py", ""))
    except (SyntaxError, TypeError, ValueError):
        return False
    declarations = [node for node in tree.body if isinstance(node, ast.Assign)
                    and any(isinstance(target, ast.Name) and target.id == "PARALLEL_HANDOFF_SCHEMA"
                            for target in node.targets)]
    return (len(declarations) == 1 and isinstance(declarations[0].value, ast.Constant)
            and type(declarations[0].value.value) is int
            and declarations[0].value.value == PARALLEL_HANDOFF_SCHEMA)


def require_experimental_parallel():
    if EXPERIMENTAL_PARALLEL_ENABLED is not True:
        raise ValueError("Experimental parallel mode suspended; separate owner-reviewed source authorization required")


def require_unheld_scope(state, numbers):
    if (state["ledger"]["repository"].lower() == install.SOURCE.lower()
            and set(numbers).intersection(SELF_USE_HELD_ISSUES)):
        raise ValueError("Owner-held or experimental self-use issue requires separate reviewed authorization")


def require_parallel_package(state):
    if state.get("parallel_supported") is not True:
        raise ValueError("Installed package lacks parallel handoff support; upgrade the pinned reader first")
    if state["manifest"].get("enforcement") != "disabled":
        raise ValueError("Parallel mode requires disabled optional enforcement")


def active_rows(handoff):
    """Read the legacy singleton or the explicitly enabled parallel collection."""
    if type(handoff.get("schema_version")) is not int:
        raise ValueError("Invalid handoff version")
    if handoff["schema_version"] == 1:
        active = handoff["active"]
        if active is not None and not isinstance(active, dict):
            raise ValueError("Invalid legacy active handoff")
        return [] if active is None else [active]
    if handoff["schema_version"] == 2 and isinstance(handoff["active"], list):
        return handoff["active"]
    raise ValueError("Invalid handoff version or active collection")


def select_active(handoff, number=None):
    rows = active_rows(handoff)
    if number is None:
        if handoff["schema_version"] == 2:
            raise ValueError("Parallel handoff requires explicit --issue")
        if not rows:
            raise ValueError("No active handoff")
        return rows[0]
    number = issue_number(number)
    selected = next((a for a in rows if a["issue"] == number), None)
    if selected is None:
        raise ValueError("Requested issue does not own an active handoff")
    return selected


def put_active(handoff, number, active):
    if handoff["schema_version"] == 1:
        handoff["active"] = active
    else:
        rows = [a for a in active_rows(handoff) if a["issue"] != number]
        if active is not None:
            rows.append(active)
        handoff["active"] = sorted(rows, key=lambda a: a["issue"])


# HCR-001: immutable self-use archive occurrences approved during .43 recovery.
# These records retain pilot evidence for history only, not operational authority.
_HISTORICAL_ARCHIVE_DIGESTS = {
    76: "a67c676a27929bcc95359b5e3257adb37a20e3f66b3ece0e0844aed6709a0dc4",
    77: "9908540f437a08d69815682eeef58aaa7b9dddc3a5ad8c2cfc0673467e736d73",
    78: "131134e3f8577732cd5dd653f277463702cc8866be9bd7c275955eb54f863b2e",
    80: "81576e11242eed6a108c55af6fec584e7c1bdbecd604aecb8d23c4620b4ec5fc",
}

# Final Head acceptance was appended as archive occurrence 99. Its additional
# metadata and mixed evidence references are accepted only for this exact,
# immutable record. This is a read-compatibility projection, not a new writer
# schema or a relaxation of active handoff validation.
_FINAL_HEAD_ARCHIVE_DIGESTS = {
    99: "8113a3744aff4d263800619b792aca139f56b84228236f0bb5a9483994ba7100",
}
_FINAL_HEAD_ARCHIVE_METADATA = {
    "archive_index": 99,
    "canonical_candidate_sha": "091ced289f90b9784cc087f24104d337cad987ff",
    "canonical_parent_sha": "f159ade0c40350e0db88fce1216c3eb2c66e554b",
    "canonical_tree_sha": "fc884551208c7c4274c41c02ca91210e2fade50d",
    "closure_event_id": 37586012361,
    "closure_event_commit": "824c13ac7a8970c887a0d31a0640c694715973cf",
    "strict_validation": "BLOCKED",
}


def _final_head_evidence_kind(repo, link):
    """Classify only the typed evidence references in the pinned final Head receipt."""
    if not isinstance(link, str):
        raise ValueError("Invalid final Head evidence URL")
    try:
        evidence_run(repo, link)
        return "run"
    except ValueError:
        pass
    prefix = r"https://github\.com/" + re.escape(repo)
    patterns = (
        ("commit", prefix + r"/commit/[0-9a-f]{40}"),
        ("pull", prefix + r"/pull/107"),
        ("review_comment", prefix + r"/pull/107#issuecomment-7269578795"),
        ("issue", prefix + r"/issues/96"),
    )
    for kind, pattern in patterns:
        if re.fullmatch(pattern, link):
            return kind
    raise ValueError("Unsupported final Head evidence URL")


def _final_head_archive_projection(repo, index, record):
    """Return the strict operational view of the one pinned final Head archive."""
    digest = _FINAL_HEAD_ARCHIVE_DIGESTS.get(index)
    if repo != install.SOURCE or digest is None or closure_digest(record) != digest:
        return None
    archived = record["handoff"]
    expected_keys = ACTIVE_KEYS | PIN_KEYS | set(_FINAL_HEAD_ARCHIVE_METADATA)
    if set(archived) != expected_keys:
        raise ValueError("Invalid final Head archive metadata schema")
    if any(archived.get(key) != value for key, value in _FINAL_HEAD_ARCHIVE_METADATA.items()):
        raise ValueError("Invalid final Head archive metadata")
    evidence = archived["evidence"]
    if (not isinstance(evidence, list) or len(evidence) != 9
            or any(not isinstance(link, str) for link in evidence)
            or len(set(evidence)) != 9):
        raise ValueError("Invalid final Head evidence set")
    kinds = [_final_head_evidence_kind(repo, link) for link in evidence]
    expected_counts = {"run": 4, "commit": 2, "pull": 1, "review_comment": 1, "issue": 1}
    if any(kinds.count(kind) != count for kind, count in expected_counts.items()):
        raise ValueError("Invalid final Head evidence types")
    operational = {key: archived[key] for key in ACTIVE_KEYS | PIN_KEYS}
    operational["evidence"] = [
        link for link, kind in zip(evidence, kinds) if kind == "run"
    ]
    return operational


def _archive_operational_handoff(repo, index, record):
    """Project only exact historical occurrences onto repository-local evidence.

    Never mutate the archive, recognize a new foreign run, or relax the active
    handoff validator. A changed or relocated record follows the ordinary
    strict path. Retain local evidence for all existing stale-run safeguards.
    """
    archived = record["handoff"]
    final_head = _final_head_archive_projection(repo, index, record)
    if final_head is not None:
        return final_head
    digest = _HISTORICAL_ARCHIVE_DIGESTS.get(index)
    if repo != install.SOURCE or digest is None or closure_digest(record) != digest:
        return archived
    local = []
    for link in archived["evidence"]:
        try:
            evidence_run(repo, link)
        except ValueError:
            # Only the exact immutable record above can reach this path.
            continue
        local.append(link)
    if not local:
        raise ValueError("Historical archive requires repository-local evidence")
    return {**archived, "evidence": local}


def _archive_run_ids(repo, index, record):
    links = _archive_operational_handoff(repo, index, record)["evidence"]
    return {evidence_run(repo, link)[0] for link in evidence_links(repo, links)}


def validate_handoff(handoff, ledger):
    if not isinstance(handoff, dict) or set(handoff) != {"schema_version", "active", "history"}:
        raise ValueError("Invalid handoff schema")
    if not isinstance(handoff["history"], list):
        raise ValueError("Invalid handoff history")
    checkpoint.bindings(ledger)
    in_progress = {row["issue"] for row in ledger["issues"] if row["state"] == "in_progress"}
    rows = active_rows(handoff)
    for active in rows:
        validate_active(active, ledger)
    numbers = [active["issue"] for active in rows]
    if len(set(numbers)) != len(numbers):
        raise ValueError("Duplicate active issue")
    if handoff["schema_version"] == 2 and numbers != sorted(numbers):
        raise ValueError("Parallel active collection must be sorted by issue")
    if in_progress != set(numbers):
        if handoff["schema_version"] == 1 and numbers:
            raise ValueError("Active issue must be the sole in-progress row; owner reconciliation required")
        raise ValueError("Orphan or unmatched in-progress issue without active handoff; owner reconciliation required")
    for index, record in enumerate(handoff["history"]):
        if not isinstance(record, dict) or set(record) != {"handoff", "disposition", "decision", "merged_sha"}:
            raise ValueError("Invalid archived handoff")
        validate_active(_archive_operational_handoff(ledger["repository"], index, record), ledger)
        if record["disposition"] not in ("blocked", "deferred", "staged", "integrated", "rework") or (record["disposition"] != "rework" and record["handoff"]["phase"] != "Head"):
            raise ValueError("Invalid archived disposition")
        text(record["decision"], "owner decision")
        if record["disposition"] in ("staged", "integrated"):
            archived = record["handoff"]
            if any(archived[key] is None for key in ("fix_sha", "candidate_sha", "pull_request")) or not archived["evidence"]:
                raise ValueError("Archived staged/integrated handoff requires a fix, candidate, PR and evidence")
        if record["disposition"] == "integrated":
            install.require(install.SHA, record["merged_sha"], "merged revision")
        elif record["merged_sha"] is not None:
            raise ValueError("Non-integrated handoff has merged revision")
        engineering_receipt(record, ledger)
    validate_closure_history(handoff, ledger)


ENGINEERING_DECISION = "VIB-ENGINEERING-COMPLETE-1: "


def engineering_policy(policy, ledger, number):
    """Validate an explicit engineering-only envelope around Standard evidence."""
    from tools import standard
    if (not isinstance(policy, dict)
            or set(policy) != {"schema_version", "outcome", "production_branch", "engineering_branch", "review"}
            or type(policy["schema_version"]) is not int or policy["schema_version"] != 1
            or policy["outcome"] != "engineering_complete"):
        raise ValueError("Invalid engineering completion policy")
    production = text(policy["production_branch"], "production branch")
    branch = text(policy["engineering_branch"], "engineering branch")
    if branch in (production, install.BRANCH) or production == install.BRANCH:
        raise ValueError("Engineering destination must differ from production and installed branch")
    review = policy["review"]
    standard.validate_policy(review)
    row = next((r for r in ledger["issues"] if r["issue"] == issue_number(number)), None)
    scope = review["issues"]
    if (row is None or review["repository"] != ledger["repository"]
            or review["product_branch"] != branch or len(scope) != 1
            or scope[0]["issue"] != number or scope[0]["version"] != row["version"]
            or [c["text"] for c in scope[0]["criteria"]] != row["acceptance"]):
        raise ValueError("Engineering policy scope or destination mismatch")
    return review


def engineering_receipt(record, ledger):
    """Recognize only the reserved decision format, preserving legacy archives."""
    decision = record["decision"]
    if not decision.startswith(ENGINEERING_DECISION):
        return None
    receipt = checkpoint.parse_json(decision[len(ENGINEERING_DECISION):])
    if (not isinstance(receipt, dict) or set(receipt) != {"owner_decision", "policy"}
            or record["disposition"] != "deferred" or record["merged_sha"] is not None):
        raise ValueError("Invalid engineering-only archive")
    text(receipt["owner_decision"], "owner decision")
    active = record["handoff"]
    if (active["phase"] != "Head" or any(active[k] is not None for k in
            ("fix_sha", "candidate_sha", "pull_request")) or active["evidence"] or PIN_KEYS & set(active)):
        raise ValueError("Engineering-only archive must not contain production candidate pins")
    engineering_policy(receipt["policy"], ledger, active["issue"])
    return receipt


def finish_engineering(api, state, decision, *, policy, owner_approved=False, issue=None):
    """Plan engineering completion without publishing or asserting production integration."""
    from tools import standard
    if owner_approved is not True:
        raise ValueError("Explicit owner approval is required")
    validate_handoff(state["handoff"], state["ledger"])
    active = select_active(state["handoff"], issue)
    require_unheld_scope(state, [active["issue"]])
    if state["handoff"]["schema_version"] == 2:
        require_experimental_parallel()
    if (active["phase"] != "Head" or any(active[k] is not None for k in
            ("fix_sha", "candidate_sha", "pull_request")) or active["evidence"] or PIN_KEYS & set(active)):
        raise ValueError("Engineering completion requires Head without production candidate pins")
    review = engineering_policy(policy, state["ledger"], active["issue"])
    if policy["production_branch"] != state["manifest"]["product_branch"]:
        raise ValueError("Production branch does not match installed target")
    if get_issue(api, state, active["issue"]).get("state") != "open":
        raise ValueError("Issue is not open; owner reconciliation required")
    scoped = {**active, "fix_sha": review["issues"][0]["fix_sha"],
              "candidate_sha": review["head_sha"], "pull_request": review["pull_request"]}
    def read_pr():
        pr = pr_response(api.request("GET", state["prefix"] + "/pulls/" + str(review["pull_request"])))
        repo_id = state["manifest"]["target_repository_id"]
        if (not install.same_id(pr.get("number"), review["pull_request"])
                or pr["base"].get("ref") != policy["engineering_branch"]
                or not install.same_id(pr["base"]["repo"].get("id"), repo_id)
                or not install.same_id((pr["head"].get("repo") or {}).get("id"), repo_id)
                or pr["head"].get("sha") != review["head_sha"]):
            raise ValueError("Engineering PR candidate or destination changed")
        return pr
    standard.verify_merged_destination(api, state, scoped, read_pr(), review,
                                      policy["engineering_branch"], read_pr)
    if get_issue(api, state, active["issue"]).get("state") != "open":
        raise ValueError("Issue changed during engineering review")
    ledger, handoff = copy.deepcopy(state["ledger"]), copy.deepcopy(state["handoff"])
    archived = copy.deepcopy(active)
    receipt = {"owner_decision": text(decision, "owner decision"), "policy": policy}
    handoff["history"].append({"handoff": archived, "disposition": "deferred",
        "decision": ENGINEERING_DECISION + json.dumps(receipt, sort_keys=True, separators=(",", ":"), allow_nan=False),
        "merged_sha": None})
    next(row for row in ledger["issues"] if row["issue"] == active["issue"])["state"] = "deferred"
    put_active(handoff, active["issue"], None)
    validate_handoff(handoff, ledger)
    return ledger, handoff



CLOSURE_DECISION = "VIB-ISSUE-CLOSURE-1: "
CLOSURE_EXECUTION_V1 = True
CLOSURE_ARCHIVE_OCCURRENCE_V2 = True
CLOSURE_UNRESOLVED = ("pending", "executing")


def closure_digest(record):
    return hashlib.sha256(install.render(record).encode("utf-8")).hexdigest()


def closure_receipt(record):
    if not record["decision"].startswith(CLOSURE_DECISION):
        return None
    value = checkpoint.parse_json(record["decision"][len(CLOSURE_DECISION):])
    if (not isinstance(value, dict) or value.get("status") not in ("pending", "executing", "confirmed", "cancelled")
            or not isinstance(value.get("policy"), dict)):
        raise ValueError("Invalid issue closure receipt")
    if value["status"] == "executing":
        if set(value) != {"status", "policy", "execution_id"}:
            raise ValueError("Invalid closure execution receipt")
        validate_execution_id(value["execution_id"])
    elif value["status"] == "cancelled":
        if set(value) not in ({"status", "policy", "cancellation"},
                              {"status", "policy", "cancellation", "execution_id"}):
            raise ValueError("Invalid closure cancellation receipt")
        cancel = value["cancellation"]
        if (not isinstance(cancel, dict) or set(cancel) != {"owner_decision", "state", "state_reason"}
                or cancel["state"] not in ("open", "closed")
                or (cancel["state_reason"] is not None and not isinstance(cancel["state_reason"], str))):
            raise ValueError("Invalid cancellation observation")
        text(cancel["owner_decision"], "closure cancellation owner decision")
        if "execution_id" in value:
            validate_execution_id(value["execution_id"])
    elif value["status"] == "confirmed" and "execution_id" in value:
        if set(value) != {"status", "policy", "execution_id"}:
            raise ValueError("Invalid closure confirmation receipt")
        validate_execution_id(value["execution_id"])
    elif set(value) != {"status", "policy"}:
        raise ValueError("Invalid issue closure receipt")
    return value


def validate_execution_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{32}", value):
        raise ValueError("Invalid closure execution identity")
    return value


def supports_closure_execution(files):
    # Pin a reviewed capability marker; this is a compatibility check, not
    # an independent authorization or code-trust guarantee.
    code = files.get("tools/session.py", "")
    try:
        module = ast.parse(code)
    except (SyntaxError, TypeError, ValueError):
        return False
    return any(isinstance(node, ast.Assign)
               and any(isinstance(target, ast.Name) and target.id == "CLOSURE_ARCHIVE_OCCURRENCE_V2"
                       for target in node.targets)
               and isinstance(node.value, ast.Constant) and node.value.value is True
               for node in module.body) and CLOSURE_DECISION in code


def require_closure_compatible_history(handoff, supported):
    # This guard runs before the full handoff validator during load.
    if not isinstance(handoff, dict) or not isinstance(handoff.get("history"), list):
        raise ValueError("Invalid handoff history")
    for record in handoff["history"]:
        if not isinstance(record, dict):
            raise ValueError("Invalid archived handoff")
        text(record.get("decision"), "owner decision")
    if not supported and any(record["decision"].startswith(CLOSURE_DECISION)
                             for record in handoff["history"]):
        raise ValueError("Reserved closure receipt prefix requires explicit history compatibility review")


def closure_records(handoff, number):
    return [closure_receipt(r) for r in handoff["history"]
            if r["handoff"]["issue"] == number and closure_receipt(r) is not None]


def closure_archive_index(handoff, number):
    """Zero-based absolute occurrence in the immutable append-only history."""
    return next((i for i in range(len(handoff["history"]) - 1, -1, -1)
                 if handoff["history"][i]["handoff"]["issue"] == number
                 and closure_receipt(handoff["history"][i]) is None), None)


def closure_archive(handoff, number):
    index = closure_archive_index(handoff, number)
    return handoff["history"][index] if index is not None else None


def matches_closure_archive(handoff, number, policy):
    index = closure_archive_index(handoff, number)
    return (index is not None and index == policy["archive_index"]
            and closure_digest(handoff["history"][index]) == policy["archive_digest"])


def legacy_approval_statement(review):
    # Whole-string grammar, not keyword searching or natural-language inference.
    return (f"Owner-approved engineering completion: PR #{review['pull_request']}; "
            f"fix {review['issues'][0]['fix_sha']}; candidate {review['head_sha']}; "
            f"merge {review['merge_sha']}.")


def legacy_engineering_approval(archive):
    """Recognize the exact positive legacy grammar, not arbitrary prose."""
    return re.fullmatch(
        r"Owner-approved engineering completion: PR #([1-9][0-9]*); "
        r"fix ([0-9a-f]{40}); candidate ([0-9a-f]{40}); merge ([0-9a-f]{40})\.",
        archive["decision"])


def archive_has_engineering_approval(archive, ledger):
    return (engineering_receipt(archive, ledger) is not None
            or legacy_engineering_approval(archive) is not None)


def closure_policy(policy, ledger, number):
    binding = checkpoint.bindings(ledger).get(issue_number(number))
    if (binding is None or not isinstance(policy, dict) or set(policy) != {
            "schema_version", "repository", "issue", "version", "archive_ref",
            "archive_digest", "archive_index", "reason", "owner_decision", "engineering"}
            or type(policy["schema_version"]) is not int or policy["schema_version"] != 2
            or policy["repository"] != ledger["repository"]
            or issue_number(policy["issue"]) != number
            or binding != policy["version"]):
        raise ValueError("Issue closure policy identity mismatch")
    install.require(install.SHA, policy["archive_ref"], "historical archive revision")
    if type(policy["archive_index"]) is not int or policy["archive_index"] < 0:
        raise ValueError("Invalid closure archive occurrence")
    if not isinstance(policy["archive_digest"], str) or not re.fullmatch(r"[0-9a-f]{64}", policy["archive_digest"]):
        raise ValueError("Invalid closure archive digest")
    text(policy["owner_decision"], "issue-specific owner decision")
    if policy["reason"] == "completed":
        engineering_policy(policy["engineering"], ledger, number)
    elif policy["reason"] != "not_planned" or policy["engineering"] is not None:
        raise ValueError("Unsupported closure reason or engineering evidence")
    return policy


def validate_closure_approval(archive, ledger, number, policy):
    """Check immutable local approval for both loading and publication."""
    stored = engineering_receipt(archive, ledger)
    if policy["reason"] == "not_planned":
        if archive_has_engineering_approval(archive, ledger):
            raise ValueError("Engineering-complete work cannot be recorded as not planned")
        return None
    envelope = policy["engineering"]
    review = engineering_policy(envelope, ledger, number)
    if archive["disposition"] != "deferred" or (stored is not None and stored["policy"] != envelope):
        raise ValueError("Engineering closure evidence conflicts with the archive")
    expected_pins = {"fix_sha": review["issues"][0]["fix_sha"],
                     "candidate_sha": review["head_sha"], "pull_request": review["pull_request"]}
    for key, expected in expected_pins.items():
        recorded = archive["handoff"][key]
        if recorded is not None and recorded != expected:
            raise ValueError("Closure evidence conflicts with archived handoff pin: " + key)
    if stored is None and archive["decision"] != legacy_approval_statement(review):
        raise ValueError("Legacy closure requires an unambiguous approved archived PR/fix/candidate/merge tuple; owner reconciliation required")
    return review


def validate_closure_history(handoff, ledger):
    # The original archived record stays byte-for-byte intact; closure never
    # supersedes its engineering or production disposition.
    prior = {}
    pending = {}
    used = set()
    executions = set()
    confirmed_occurrences = set()
    for index, record in enumerate(handoff["history"]):
        number = record["handoff"]["issue"]
        receipt = closure_receipt(record)
        if receipt is None:
            if pending:
                raise ValueError("Issue history changed during pending closure")
            prior[number] = index
            continue
        policy = closure_policy(receipt["policy"], ledger, number)
        basis_index = prior.get(number)
        basis = handoff["history"][basis_index] if basis_index is not None else None
        if (basis is None or basis_index != policy["archive_index"]
                or closure_digest(basis) != policy["archive_digest"]
                or record["handoff"] != basis["handoff"]
                or record["disposition"] != basis["disposition"]
                or record["merged_sha"] != basis["merged_sha"]
                or basis["disposition"] not in ("deferred", "blocked")
                or (policy["reason"] == "completed" and basis["disposition"] != "deferred")):
            raise ValueError("Closure receipt changed its historical disposition")
        validate_closure_approval(basis, ledger, number, policy)
        if receipt["status"] == "pending":
            identity = closure_digest(policy)
            if pending:
                raise ValueError("Overlapping pending issue closure")
            if identity in used or basis_index in confirmed_occurrences:
                raise ValueError("Duplicate pending issue closure for confirmed archive occurrence")
            used.add(identity)
            pending[number] = receipt
        elif receipt["status"] == "executing":
            earlier = pending.get(number)
            execution = receipt["execution_id"]
            if (earlier is None or earlier["status"] != "pending" or earlier["policy"] != policy
                    or execution in executions):
                raise ValueError("Unmatched or duplicate closure execution")
            executions.add(execution)
            pending[number] = receipt
        else:
            earlier = pending.pop(number, None)
            if (earlier is None or earlier["policy"] != policy
                    or earlier.get("execution_id") != receipt.get("execution_id")
                    or (receipt["status"] == "confirmed" and earlier["status"] != "executing")):
                raise ValueError("Unmatched closure terminal receipt")
            if receipt["status"] == "confirmed":
                confirmed_occurrences.add(basis_index)
    if len(pending) > 1:
        raise ValueError("Only one pending issue closure is permitted")
    if pending and active_rows(handoff):
        raise ValueError("Pending closure must be reconciled before claiming work")
    for number in pending:
        row = next(r for r in ledger["issues"] if r["issue"] == number)
        if row["state"] != handoff["history"][prior[number]]["disposition"]:
            raise ValueError("Pending closure disposition changed")


def pending_closure(handoff):
    """Discover the single unresolved intent without needing an issue number."""
    for record in reversed(handoff["history"]):
        receipt = closure_receipt(record)
        if receipt is not None:
            number = record["handoff"]["issue"]
            records = closure_records(handoff, number)
            if records[-1]["status"] in CLOSURE_UNRESOLVED:
                last = records[-1]
                return {"issue": number, "version": last["policy"]["version"],
                        "status": last["status"],
                        "execution_id": last.get("execution_id"),
                        "policy_digest": closure_digest(last["policy"]),
                        "archive_digest": last["policy"]["archive_digest"],
                        "archive_index": last["policy"]["archive_index"]}
    return None


def closure_status(state, item):
    number = issue_number(item["number"])
    row = next((r for r in state["ledger"]["issues"] if r["issue"] == number), None)
    archive = closure_archive(state["handoff"], number)
    archive_index = closure_archive_index(state["handoff"], number)
    all_records = closure_records(state["handoff"], number)
    records = [r for r in all_records if r["policy"]["archive_index"] == archive_index]
    last = records[-1] if records else None
    reason = item.get("state_reason")
    github_state = item.get("state")
    if github_state not in ("open", "closed"):
        raise ValueError("Unverified GitHub issue state")
    matching = last and github_state == "closed" and reason == last["policy"]["reason"]
    current_basis = last and matches_closure_archive(state["handoff"], number, last["policy"])
    active = any(a["issue"] == number for a in active_rows(state["handoff"]))
    consistent = bool(row and archive and not active and row["state"] == archive["disposition"]
                      and row["state"] in ("deferred", "blocked"))
    confirmed = bool(matching and current_basis and consistent and last["status"] == "confirmed")
    engineering = "unverified"
    approved = bool(archive and archive_has_engineering_approval(archive, state["ledger"]))
    legacy = legacy_engineering_approval(archive) if archive else None
    legacy_pins_match = bool(legacy and all(
        archive["handoff"][key] is None or str(archive["handoff"][key]) == value
        for key, value in zip(("pull_request", "fix_sha", "candidate_sha"), legacy.groups()[:3])))
    if consistent and row["state"] == "deferred" and (
            engineering_receipt(archive, state["ledger"]) or legacy_pins_match):
        engineering = "recorded"
    disposition_conflict = bool(consistent and approved
                                and github_state == "closed" and reason == "not_planned")
    if confirmed and last["policy"]["reason"] == "completed" and row and row["state"] == "deferred":
        engineering = "recorded"
    if last and last["status"] == "executing":
        synchronization = "execution_reconciliation_required"
    elif last and last["status"] == "pending":
        synchronization = ("pending_confirmation" if matching else
                           ("pending_issue_close" if github_state == "open" else "conflict"))
        if not consistent or not current_basis:
            synchronization = "conflict"
    elif last and last["status"] == "cancelled":
        synchronization = "cancelled" if consistent and current_basis else "conflict"
    elif last:
        synchronization = "state_matches_historical_receipt" if confirmed else "conflict"
    else:
        synchronization = ("conflict" if github_state == "closed" and active else
                           ("historical_unverified" if github_state == "closed" else "not_recorded"))
    # Preserve an observed cancellation or the durable execution-recovery
    # warning; disposition conflict is a separate dimension.
    if disposition_conflict and synchronization not in ("cancelled", "execution_reconciliation_required"):
        synchronization = "conflict"
    return {"issue": number, "version": row["version"] if row else None,
            "engineering_completion": engineering, "github_state": github_state,
            "disposition_conflict": disposition_conflict,
            "github_state_reason": reason, "production_integrated": bool(row and row["state"] == "integrated"),
            "ledger_state": row["state"] if row else None, "closure_synchronization": synchronization,
            "archive_digest": closure_digest(archive) if archive else None,
            "archive_index": archive_index,
            "closure_receipt": last, "closure_event_verified": False,
            "historical_confirmation_recorded": bool(last and last["status"] == "confirmed"),
            "prior_archive_confirmation_recorded": any(r["status"] == "confirmed"
                and r["policy"]["archive_index"] != archive_index for r in all_records),
            "live_evidence_verified": False}


def verify_closure_basis(api, state, number, policy):
    from tools import gate, standard
    ledger, handoff = state["ledger"], state["handoff"]
    validate_handoff(handoff, ledger)
    closure_policy(policy, ledger, number)
    if state.get("closure_supported") is not True:
        raise ValueError("Installed package does not support issue closure; reviewed upgrade required")
    if active_rows(handoff):
        raise ValueError("Closure requires an empty active lane")
    # Self-use roadmap explicitly retains these unresolved gates.
    if ledger["repository"] == "vixttha/Version-Issues-Hub" and number in (37, 40, 53):
        raise ValueError("Owner-held or experimental self-use issue is not eligible")
    archive = closure_archive(handoff, number)
    row = next(r for r in ledger["issues"] if r["issue"] == number)
    if (archive is None or row["state"] != archive["disposition"]
            or row["state"] not in ("blocked", "deferred")
            or not matches_closure_archive(handoff, number, policy)):
        raise ValueError("Closure requires the current exact inactive archived disposition occurrence")
    prefix, historical = state["prefix"], policy["archive_ref"]
    if install.read_ref(api, prefix, install.BRANCH) != state["ref"]:
        raise ValueError("Installed state advanced; reload")
    gate.check_ancestry(api, prefix, historical, state["ref"])
    old_handoff = checkpoint.parse_json(install.read_text(api, prefix, HANDOFF, historical))
    old_ledger = checkpoint.parse_json(install.read_text(api, prefix, LEDGER, historical))
    old_manifest = checkpoint.parse_json(install.read_text(api, prefix, "vib-install.json", historical))
    validate_handoff(old_handoff, old_ledger)
    checkpoint.check_history(ledger, old_ledger)
    if (not matches_closure_archive(old_handoff, number, policy)
            or closure_archive(old_handoff, number) != archive
            or old_ledger["repository"] != ledger["repository"]
            or old_manifest["target_repository"] != ledger["repository"]
            or old_manifest["target_repository_id"] != state["manifest"]["target_repository_id"]
            or old_manifest["product_branch"] != state["manifest"]["product_branch"]
            or old_handoff["history"] != handoff["history"][:len(old_handoff["history"])]):
        raise ValueError("Historical closure archive or repository identity mismatch")
    review = validate_closure_approval(archive, ledger, number, policy)
    if policy["reason"] == "not_planned":
        # Reconciliation only; never create a new not-planned closure.
        item = get_issue(api, state, number)
        if item.get("state") != "closed" or item.get("state_reason") != "not_planned":
            raise ValueError("Not-planned closure requires an existing matching GitHub disposition")
        return archive
    envelope = policy["engineering"]
    if (row["state"] != "deferred" or envelope["production_branch"] != state["manifest"]["product_branch"]
            or review["source_sha"] != old_manifest["source_sha"]):
        raise ValueError("Engineering closure evidence conflicts with the archive")
    gate.check_ancestry(api, prefix, review["installed_sha"], historical)
    # Keep the reviewed historical policy immutable. Only the transient proof
    # view binds Standard's freshness check to the current mutation lease.
    proof = {**review, "installed_sha": state["ref"]}
    proof_state = {**state, "manifest": {**state["manifest"], "source_sha": old_manifest["source_sha"]}}
    active = {**archive["handoff"], "fix_sha": review["issues"][0]["fix_sha"],
              "candidate_sha": review["head_sha"], "pull_request": review["pull_request"]}
    def read_pr():
        pr = pr_response(api.request("GET", prefix + "/pulls/" + str(review["pull_request"])))
        repo_id = state["manifest"]["target_repository_id"]
        if (not install.same_id(pr.get("number"), review["pull_request"])
                or pr["base"].get("ref") != envelope["engineering_branch"]
                or not install.same_id(pr["base"]["repo"].get("id"), repo_id)
                or not install.same_id((pr["head"].get("repo") or {}).get("id"), repo_id)
                or pr["head"].get("sha") != review["head_sha"]):
            raise ValueError("Closure PR identity changed")
        return pr
    standard.verify_merged_destination(api, proof_state, active, read_pr(), proof,
                                      envelope["engineering_branch"], read_pr)
    return archive


def closure_plan(api, state, number, policy, stage, *, owner_approved=False, execution_id=None):
    if owner_approved is not True:
        raise ValueError("Explicit owner-approved issue closure required")
    if stage not in ("pending", "executing", "confirmed"):
        raise ValueError("Invalid closure stage")
    if stage == "pending":
        if execution_id is not None:
            raise ValueError("Pending intent cannot contain an execution identity")
    else:
        validate_execution_id(execution_id)
    archive = verify_closure_basis(api, state, number, policy)
    item = get_issue(api, state, number)
    status = item.get("state")
    if status not in ("open", "closed") or (status == "closed" and item.get("state_reason") != policy["reason"]):
        raise ValueError("GitHub issue state conflicts with reviewed closure")
    if stage == "confirmed" and status != "closed":
        raise ValueError("Cannot confirm closure before matching GitHub readback")
    records = closure_records(state["handoff"], number)
    last = records[-1] if records else None
    if stage == "pending" and last and last["policy"] == policy and last["status"] == "pending":
        return state["ledger"], state["handoff"]
    if (stage == "executing" and (last is None or last["status"] != "pending" or last["policy"] != policy)
            or stage == "confirmed" and (last is None or last["status"] != "executing"
                or last["policy"] != policy or last.get("execution_id") != execution_id)
            or (stage == "pending" and last and
                (last["status"] in CLOSURE_UNRESOLVED or any(
                    record["policy"] == policy or
                    (record["status"] == "confirmed" and
                     record["policy"]["archive_index"] == policy["archive_index"])
                    for record in records)))):
        raise ValueError("Conflicting or missing durable closure intent or execution")
    ledger, handoff = copy.deepcopy(state["ledger"]), copy.deepcopy(state["handoff"])
    receipt = {"status": stage, "policy": policy}
    if execution_id is not None:
        receipt["execution_id"] = execution_id
    handoff["history"].append({**archive, "decision": CLOSURE_DECISION + json.dumps(
        receipt, sort_keys=True, separators=(",", ":"), allow_nan=False)})
    validate_handoff(handoff, ledger)
    return ledger, handoff


def cancel_closure_plan(api, state, number, policy, decision, *, owner_approved=False, recovery_execution=None):
    """Retire the exact pending intent without asserting closure or replaying an issue write."""
    if owner_approved is not True:
        raise ValueError("Explicit owner-approved closure cancellation required")
    text(decision, "closure cancellation owner decision")
    ledger, handoff = state["ledger"], state["handoff"]
    validate_handoff(handoff, ledger)
    closure_policy(policy, ledger, number)
    if state.get("closure_supported") is not True or active_rows(handoff):
        raise ValueError("Cancellation requires a compatible installed package and empty lane")
    if install.read_ref(api, state["prefix"], install.BRANCH) != state["ref"]:
        raise ValueError("Installed state advanced before cancellation")
    records = closure_records(handoff, number)
    last = records[-1] if records else None
    if last is None or last["policy"] != policy:
        raise ValueError("Cancellation requires the exact durable pending intent")
    if last["status"] == "cancelled":
        if (last["cancellation"]["owner_decision"] != decision
                or last.get("execution_id") != recovery_execution):
            raise ValueError("Cancellation was already recorded with different recovery evidence")
        return ledger, handoff
    if last["status"] == "executing":
        if recovery_execution is None or validate_execution_id(recovery_execution) != last["execution_id"]:
            raise ValueError("Executing closure requires exact owner recovery identity and stopped executor")
    elif last["status"] != "pending" or recovery_execution is not None:
        raise ValueError("Only a pending closure or explicitly recovered execution may be cancelled")
    archive = closure_archive(handoff, number)
    row = next(r for r in ledger["issues"] if r["issue"] == number)
    if (archive is None or row["state"] != archive["disposition"]
            or not matches_closure_archive(handoff, number, policy)):
        raise ValueError("Pending closure archive occurrence changed")
    # A failed or superseded workflow proof is precisely why cancellation is
    # needed. Do not reverify that proof or make any GitHub issue mutation.
    item = get_issue(api, state, number)
    observed = {"owner_decision": decision, "state": item.get("state"),
                "state_reason": item.get("state_reason")}
    if (observed["state"] not in ("open", "closed")
            or (observed["state_reason"] is not None and not isinstance(observed["state_reason"], str))):
        raise ValueError("Unverified issue state for cancellation")
    if install.read_ref(api, state["prefix"], install.BRANCH) != state["ref"]:
        raise ValueError("Installed state advanced during cancellation")
    ledger, handoff = copy.deepcopy(ledger), copy.deepcopy(handoff)
    receipt = {"status": "cancelled", "policy": policy, "cancellation": observed}
    if recovery_execution is not None:
        receipt["execution_id"] = recovery_execution
    handoff["history"].append({**archive, "decision": CLOSURE_DECISION + json.dumps(
        receipt, sort_keys=True, separators=(",", ":"), allow_nan=False)})
    validate_handoff(handoff, ledger)
    return ledger, handoff


def save_closure(api, state, ledger, handoff, number, *, apply=False, owner_approved=False):
    """Publish via the existing issue-local lease and verify serialized state."""
    result = save(api, state, ledger, handoff, apply, issue=number, closure_approved=owner_approved)
    if apply:
        pin = install.require(install.SHA, result["installed_sha"], "closure publication revision")
        for path, expected in ((LEDGER, ledger), (HANDOFF, handoff)):
            actual = checkpoint.parse_json(install.read_text(api, state["prefix"], path, pin))
            if actual != expected:
                raise ValueError("Closure ledger publication readback mismatch; reload before replay")
    return result


def complete_closure(api, state, number, policy, *, owner_approved=False, apply=False):
    if owner_approved is not True:
        raise ValueError("Explicit owner-approved issue closure required")
    verify_closure_basis(api, state, number, policy)
    records = closure_records(state["handoff"], number)
    last = records[-1] if records else None
    if last is None or last["policy"] != policy or last["status"] == "cancelled":
        raise ValueError("Publish a new exact closure intent; cancelled intent cannot be replayed")
    if last["status"] == "executing":
        raise ValueError("Closure execution already acquired; owner reconciliation required; never replay PATCH")
    item = get_issue(api, state, number)
    if last["status"] == "confirmed":
        if item.get("state") != "closed" or item.get("state_reason") != policy["reason"]:
            raise ValueError("Historical closure receipt conflicts with live issue state")
        if install.read_ref(api, state["prefix"], install.BRANCH) != state["ref"]:
            raise ValueError("Installed state advanced during closure observation")
        return {"status": "historical_receipt_matches_state", "installed_sha": state["ref"],
                "closure_event_verified": False}
    if item.get("state") not in ("open", "closed") or (item["state"] == "closed" and item.get("state_reason") != policy["reason"]):
        raise ValueError("GitHub issue state conflicts with closure intent")
    if not apply:
        return {"status": "planned", "issue": number, "issue_patch_required": item["state"] == "open",
                "installed_sha": state["ref"], "production_integrated": False}
    # Each invocation acquires a unique durable claim via fast-forward CAS.
    # Competing completions/cancellation from the old parent cannot both win.
    # No issue mutation is permitted on ambiguous acquisition or stale lease.
    execution_id = uuid.uuid4().hex
    ledger, handoff = closure_plan(api, state, number, policy, "executing",
                                   owner_approved=True, execution_id=execution_id)
    try:
        acquired = save_closure(api, state, ledger, handoff, number, apply=True, owner_approved=True)
        pin = install.require(install.SHA, acquired["installed_sha"], "closure execution revision")
        if (acquired.get("status") != "saved" or acquired.get("recovered_response") is True
                or install.read_ref(api, state["prefix"], install.BRANCH) != pin):
            raise ValueError("Closure execution acquisition ambiguous or not current")
        state = {**state, "ref": pin, "ledger": ledger, "handoff": handoff}
        verify_closure_basis(api, state, number, policy)
        item = get_issue(api, state, number)
        if install.read_ref(api, state["prefix"], install.BRANCH) != pin:
            raise ValueError("Closure execution lease changed")
        if item.get("state") == "open" and policy["reason"] == "completed":
            api.request("PATCH", state["prefix"] + "/issues/" + str(number),
                        {"state": "closed", "state_reason": "completed"})
        elif item.get("state") != "closed" or item.get("state_reason") != policy["reason"]:
            raise ValueError("Issue changed before closure")
        ledger, handoff = closure_plan(api, state, number, policy, "confirmed",
                                       owner_approved=True, execution_id=execution_id)
        return save_closure(api, state, ledger, handoff, number, apply=True, owner_approved=True)
    except (ValueError, KeyError, TypeError, OSError, install.ApiError) as exc:
        raise ValueError("Closure outcome may be partial; reload durable intent/execution and live issue. "
                         "Do not replay PATCH. Stop executor before owner recovery. " + str(exc)) from exc


def load(api, target, expected_sha=None, *, _source_cache=None):
    prefix = install.repo_path(target)
    meta = api.request("GET", prefix)
    if meta.get("full_name", "").lower() != target.lower() or type(meta.get("id")) is not int:
        raise ValueError("Target repository identity mismatch")
    ref = install.read_ref(api, prefix, install.BRANCH)
    if ref is None:
        raise ValueError("VIB is not installed")
    if expected_sha is not None and ref != install.require(install.SHA, expected_sha, "expected installed SHA"):
        raise ValueError("Installed branch has advanced; reload before acting")
    def read(path):
        return install.read_text(api, prefix, path, ref)
    manifest = checkpoint.parse_json(read("vib-install.json"))
    if (manifest.get("schema_version") != 1 or manifest.get("package") != install.BRANCH
            or manifest.get("source_repository") != install.SOURCE
            or manifest.get("target_repository") != meta["full_name"]
            or manifest.get("target_repository_id") != meta["id"]
            or manifest.get("install_branch") != install.BRANCH):
        raise ValueError("Installed manifest does not match target identity or product branch")
    product_branch = install.product_target(meta, manifest)
    baseline = install.require(install.BASELINE, manifest["baseline_version"], "baseline")
    major, minor, patch = checkpoint.version_number(baseline)
    if manifest["target_version"] != f"v{major}.{minor}.{patch + 1}":
        raise ValueError("Manifest target version does not match baseline")
    install.require(install.SHA, manifest["product_baseline_sha"], "starting product revision")
    source = install.require(install.SHA, manifest["source_sha"], "source revision")
    # Reuse only immutable source content within one recovery invocation.
    # Manifest, installed bytes, live refs and ledger are still read on every load.
    if _source_cache is not None and source in _source_cache:
        expected_files = _source_cache[source]
    else:
        expected_files = install.source_files(api, source)
        if _source_cache is not None:
            _source_cache[source] = dict(expected_files)
    if manifest.get("product_target_approval") is not None and not install.supports_designated_target(expected_files):
        raise ValueError("Installed package lacks designated-target support")
    digests = {p: hashlib.sha256(s.encode()).hexdigest() for p, s in expected_files.items()}
    if manifest["package_files_sha256"] != digests or any(read(p) != s for p, s in expected_files.items()):
        raise ValueError("Installed package does not match pinned source")
    ledger = checkpoint.parse_json(read(LEDGER))
    checkpoint.bindings(ledger)
    if ledger["repository"] != meta["full_name"]:
        raise ValueError("Ledger belongs to another repository")
    handoff = checkpoint.parse_json(read(HANDOFF))
    closure_supported = supports_closure_execution(expected_files)
    require_closure_compatible_history(handoff, closure_supported)
    validate_handoff(handoff, ledger)
    parallel_supported = supports_parallel_package(expected_files)
    if handoff["schema_version"] == 2 and not parallel_supported:
        raise ValueError("Installed package lacks parallel handoff support")
    product = install.read_ref(api, prefix, product_branch)
    if product is None:
        raise ValueError("Product branch is missing")
    return {"prefix": prefix, "ref": ref, "manifest": manifest,
            "ledger": ledger, "handoff": handoff, "product_sha": product,
            "parallel_supported": parallel_supported,
            "closure_supported": closure_supported}

def get_issue(api, state, number):
    value = api.request("GET", state["prefix"] + "/issues/" + str(issue_number(number)))
    value = install.response_object(value, "issue")
    if not install.same_id(value.get("number"), number) or "pull_request" in value:
        raise ValueError("Expected an actual GitHub issue, not a PR")
    return value

def pr_response(pr):
    pr = install.response_object(pr, "PR")
    base = install.response_object(pr.get("base"), "PR base")
    install.response_object(base.get("repo"), "PR base repository")
    head = install.response_object(pr.get("head"), "PR head")
    if head.get("repo") is not None:
        install.response_object(head["repo"], "PR head repository")
    return pr


def get_pr(api, state, active):
    pr = pr_response(api.request("GET", state["prefix"] + "/pulls/" + str(issue_number(active["pull_request"]))))
    if (not install.same_id(pr.get("number"), active["pull_request"])
            or pr["base"].get("ref") != state["manifest"]["product_branch"]
            or not install.same_id(pr["base"]["repo"].get("id"), state["manifest"]["target_repository_id"])
            or pr["head"].get("sha") != active["candidate_sha"]):
        raise ValueError("PR candidate or target changed; return to Worker and reverify")
    return pr

def require_open_pr(api, state, active):
    pr = get_pr(api, state, active)
    if pr.get("merged") is True:
        raise ValueError("PR is merged; return to Head for owner reconciliation")
    if pr.get("state") != "open" or pr.get("merged") is not False:
        raise ValueError("PR is not open and unmerged; return to Head or rework")
    return pr


def integration_snapshot(api, state, active):
    """Read the current ordinary PR test merge, including its actual parents."""
    pr = require_open_pr(api, state, active)
    prefix = state["prefix"]
    if not install.same_id((pr.get("head", {}).get("repo") or {}).get("id"), state["manifest"]["target_repository_id"]):
        raise ValueError("PR head repository changed or unsupported")
    base = install.require(install.SHA, pr["base"].get("sha"), "PR base")
    merged = install.require(install.SHA, pr.get("merge_commit_sha"), "proposed merge")
    if install.read_ref(api, prefix, state["manifest"]["product_branch"]) != base:
        raise ValueError("Product base changed; refresh integration evidence")
    commit = install.response_object(api.request("GET", prefix + "/git/commits/" + merged), "merge commit")
    if (commit.get("sha") != merged or [p.get("sha") for p in install.response_rows(commit.get("parents"), "commit parents")] !=
            [base, active["candidate_sha"]] or base == active["candidate_sha"]):
        raise ValueError("Proposed merge parents changed or unsupported")
    observed = require_open_pr(api, state, active)
    if (observed["base"].get("sha") != base or observed.get("merge_commit_sha") != merged
            or not install.same_id((observed.get("head", {}).get("repo") or {}).get("id"), state["manifest"]["target_repository_id"])
            or install.read_ref(api, prefix, state["manifest"]["product_branch"]) != base):
        raise ValueError("Product base or proposed merge changed during inspection")
    return {"integration_base_sha": base, "integration_merge_sha": merged}

def require_fresh_snapshot(api, state, active):
    current = integration_snapshot(api, state, active)
    if any(active.get(key) != value for key, value in current.items()):
        raise ValueError("Stale or unpinned integration evidence; refresh and revalidate")
    return current

def refresh_candidate(api, state, active, note):
    """Keep the original fix only when the current PR still contains it."""
    from tools import gate
    if get_issue(api, state, active["issue"]).get("state") != "open":
        raise ValueError("Issue is not open; owner reconciliation required")
    pr = pr_response(api.request("GET", state["prefix"] + "/pulls/" + str(issue_number(active["pull_request"]))))
    candidate = install.require(install.SHA, pr["head"].get("sha"), "current PR head")
    refreshed = {**active, "candidate_sha": candidate, "phase": "Validate",
                 "next_action": text(note, "next action"), "evidence": []}
    refreshed.update(integration_snapshot(api, state, refreshed))
    gate.check_ancestry(api, state["prefix"], active["fix_sha"], candidate)
    require_fresh_snapshot(api, state, refreshed)
    return refreshed

def verify_candidate_runs(api, state, active, links):
    from tools import standard
    require_fresh_snapshot(api, state, active)
    policy = {"repository_id": state["manifest"]["target_repository_id"],
              "pull_request": active["pull_request"], "head_sha": active["candidate_sha"],
              "base_sha": active["integration_base_sha"], "merge_sha": active["integration_merge_sha"]}
    invalidated = invalidated_archive_runs(state, active)
    for link in links:
        run, attempt = evidence_run(state["ledger"]["repository"], link)
        if run in invalidated:
            raise ValueError("Archived run belongs to stale integration evidence; use a new run")
        root = state["prefix"] + "/actions/runs/" + str(run)
        for item in (api.request("GET", root), api.request("GET", root + "/attempts/" + str(attempt))):
            standard.check_pr_run(item, policy, run, attempt, api=api, prefix=state["prefix"])
    # Re-read every earlier run after all links were inspected.
    for link in links:
        run, attempt = evidence_run(state["ledger"]["repository"], link)
        standard.check_pr_run(api.request("GET", state["prefix"] + "/actions/runs/" + str(run)),
                              policy, run, attempt, api=api, prefix=state["prefix"])
    require_fresh_snapshot(api, state, active)


def invalidated_archive_runs(state, active, *, legacy_index=None):
    # Never relabel an archived run as fresh for different candidate or preview pins.
    # Only the specifically selected legacy archive may have absent preview pins.
    invalidated = set()
    for index, record in enumerate(state["handoff"]["history"]):
        old = record["handoff"]
        if (old["issue"] == active["issue"] and
                any(old.get(k) != active.get(k) for k in PIN_KEYS | {"candidate_sha", "pull_request"})):
            if (legacy_index == index and record["disposition"] == "staged"
                    and all(old[k] == active[k] for k in ("fix_sha", "candidate_sha", "pull_request"))
                    and all(old.get(k) in (None, active.get(k)) for k in PIN_KEYS)):
                continue
            invalidated.update(_archive_run_ids(state["ledger"]["repository"], index, record))
    return invalidated

def inspect(api, state, requested=None):
    handoff = state["handoff"]
    validate_handoff(handoff, state["ledger"])
    rows = active_rows(handoff)
    issue = requested if requested is not None else (rows[0]["issue"] if len(rows) == 1 else None)
    active = next((a for a in rows if a["issue"] == issue), None)
    if handoff["schema_version"] == 1 and rows:
        active = rows[0]
    info = None
    if issue is not None:
        item = get_issue(api, state, issue)
        info = {"number": issue, "title": item.get("title"), "state": item.get("state"),
                "version": checkpoint.bindings(state["ledger"]).get(issue)}
    staged = None
    if issue is not None and any(r["issue"] == issue and r["state"] == "staged" for r in state["ledger"]["issues"]):
        prior = next((r for r in reversed(state["handoff"]["history"]) if r["handoff"]["issue"] == issue), None)
        if prior is None or prior["disposition"] != "staged":
            raise ValueError("Missing latest staged handoff")
        staged = prior["handoff"]
    inspected = staged if staged is not None else active
    status = "staged" if staged is not None else ("head_scope_required" if active is None else "resume")
    if active and issue != active["issue"] and staged is None:
        status = "blocked_other_active_issue"
    if issue is None and len(rows) > 1:
        status = "issue_selection_required"
    if inspected and status in ("resume", "staged"):
        if inspected["pull_request"] is not None:
            try:
                if staged is not None:
                    pr = pr_response(api.request("GET",state["prefix"]+"/pulls/"+
                                                  str(issue_number(inspected["pull_request"]))))
                    if (not install.same_id(pr.get("number"),inspected["pull_request"])
                            or pr["base"].get("ref") != state["manifest"]["product_branch"]
                            or not install.same_id(pr["base"]["repo"].get("id"),
                                                   state["manifest"]["target_repository_id"])):
                        raise ValueError("Staged PR identity or target changed")
                    if pr.get("state") == "open" and pr["head"].get("sha") != inspected["candidate_sha"]:
                        raise ValueError("Open staged PR candidate changed")
                else:
                    pr = get_pr(api, state, inspected)
            except ValueError:
                status = "stale_candidate"
            else:
                if pr.get("merged") is True and pr.get("state") == "closed":
                    status = "merged_reconciliation_required"
                elif pr.get("state") == "closed" and pr.get("merged") is False:
                    status = "closed_pr_rework_required"
                elif pr.get("state") != "open" or pr.get("merged") is not False:
                    status = "pr_state_unverified"
                else:
                    try:
                        require_fresh_snapshot(api, state, inspected)
                    except (ValueError, KeyError, TypeError):
                        status = "stale_integration_evidence"
        if status in ("resume", "staged") and info["state"] != "open":
            status = "issue_reconciliation_required"
    engineering = None
    if issue is not None and any(r["issue"] == issue and r["state"] == "deferred" for r in state["ledger"]["issues"]):
        prior = closure_archive(handoff, issue)
        if prior is not None:
            engineering = engineering_receipt(prior, state["ledger"])
        if engineering is not None:
            status = "engineering_complete"
    pending = pending_closure(handoff)
    if pending is not None and requested is None:
        status = "closure_reconciliation_required"
    return {"status": status, "installed_sha": state["ref"], "product_sha": state["product_sha"],
            **({"pending_closure": pending} if pending is not None else {}),
            "repository": state["ledger"]["repository"], "baseline": state["manifest"]["baseline_version"],
            "installed_source_sha": state["manifest"]["source_sha"],
            "product_branch": state["manifest"]["product_branch"],
            "canonical_active_phases": {str(a["issue"]): a["phase"] for a in rows},
            "target": state["manifest"]["target_version"], "issue": info, "active": active,
            "owner_merge_required": True, "evidence_verified": False,
            "staged": staged, **({"lifecycle": closure_status(state, item)} if info is not None else {}),
            **({"engineering_completion": engineering, "production_integrated": False}
                                  if engineering is not None else {}),
            **({"active_issues": [a["issue"] for a in rows]}
                                  if handoff["schema_version"] == 2 else {})}

def debt_first_plan(api, state, debt):
    """Rank existing obligations for Head review, never grant claim authority."""
    if not debt:
        return {"status": "clear", "queue": [], "recommended_issue": None}
    if (state["handoff"]["schema_version"] != 1 or active_rows(state["handoff"])
            or pending_closure(state["handoff"]) is not None):
        return {"status": "existing_lane_or_closure", "queue": [], "recommended_issue": None}
    archives = outstanding_integration_records(state)
    first = {id(record): index for index, record in enumerate(state["handoff"]["history"])}
    queue = []
    for row in sorted(debt, key=lambda r: (
            min((first[id(a)] for a in archives.get(r["issue"], [])),
                default=len(first)), r["issue"])):
        number = row["issue"]
        entry = {"issue": number, "version": row["version"], "state": row["state"],
                 "outstanding_archives": len(archives.get(number, [])),
                 "recovery_claim_binding": None, "action": "owner_reconciliation"}
        try:
            require_unheld_scope(state, [number])
        except ValueError:
            entry["action"] = "owner_hold"
        else:
            if (row["state"] == "staged"
                    and row["version"].rsplit(".", 1)[0] != state["manifest"]["baseline_version"]):
                entry["action"] = "owner_reconcile_prior_line_staged"
            elif (row["state"] in ("staged", "deferred", "blocked", "assigned")
                    and archives.get(number)):
                try:
                    item = get_issue(api, state, number)
                    if item.get("state") == "open":
                        if len(debt) > 1:
                            entry["recovery_claim_binding"] = recovery_claim_binding(state, number)
                            entry["action"] = "review_recovery_only_claim"
                        else:
                            entry["action"] = "review_ordinary_recovery"
                    elif item.get("state") == "closed":
                        entry["action"] = "owner_reconcile_closed_issue"
                    else:
                        entry["action"] = "issue_state_unverified"
                except (ValueError, KeyError, TypeError, install.ApiError, OSError) as exc:
                    if isinstance(exc, install.ApiError) and exc.retry_after is not None:
                        raise
                    entry["action"] = "issue_state_unverified"
        queue.append(entry)
    # Advice is an unsigned proposal, not a feasibility proof. The normal
    # claim/reconciliation planners still validate criteria, PR and lineage.
    candidate = next((x["issue"] for x in queue if x["action"] in
                      ("review_recovery_only_claim", "review_ordinary_recovery")), None)
    return {"status": "debt_review_required", "queue": queue,
            "recommended_issue": candidate}


def recovery_plan(api, state, requested=None):
    """Read-only, lease-bound next step and same-issue evidence reuse advisory."""
    from tools import gate
    def require_lease():
        if install.read_ref(api, state["prefix"], install.BRANCH) != state["ref"]:
            raise ValueError("Installed state advanced; reload recovery plan")
    require_lease()
    observed = inspect(api, state, requested)
    info = observed["issue"]
    number = info["number"] if info is not None else None
    status = observed["status"]
    active = observed["staged"] or observed["active"]
    lifecycle = observed.get("lifecycle") or {}
    pending = pending_closure(state["handoff"])
    if pending is not None:
        status = "closure_reconciliation_required"
    elif state["handoff"]["schema_version"] == PARALLEL_HANDOFF_SCHEMA:
        status = "experimental_history_only"
    elif (state["ledger"]["repository"] == "vixttha/Version-Issues-Hub"
          and number in SELF_USE_HELD_ISSUES):
        status = "owner_hold"
    elif lifecycle.get("closure_synchronization") == "state_matches_historical_receipt":
        status = "closure_recorded"
    elif lifecycle.get("engineering_completion") == "recorded" and status == "head_scope_required":
        status = "engineering_complete"
    actions = {
        "closure_reconciliation_required": "Reconcile durable closure with owner; never replay issue mutation.",
        "experimental_history_only": "Inspect historical state only; experimental activation remains suspended.",
        "owner_hold": "Retain owner hold; do not claim or promote this issue.",
        "closure_recorded": "Retain historical closure receipt; never replay closure. Later verified product reconciliation remains possible with exact evidence and owner approval.",
        "engineering_complete": "Retain engineering receipt; production and issue closure remain separate decisions.",
        "head_scope_required": "Head must select and authorize scope before claim.",
        "blocked_other_active_issue": "Resume the existing active issue or obtain a Head disposition.",
        "issue_selection_required": "Select the exact issue for read-only inspection.",
        "stale_candidate": "Review changed PR; refresh or return to Head without reusing stale evidence.",
        "stale_integration_evidence": "Refresh integration pins and revalidate at the current merge.",
        "merged_reconciliation_required": "Return to Head; verify actual merge and owner disposition.",
        "closed_pr_rework_required": "Return to Head for rework decision; preserve prior evidence.",
        "pr_state_unverified": "Stop and verify the actual PR state.",
        "issue_reconciliation_required": "Return to Head; reconcile the live issue and archived state.",
        "staged": "Review staged evidence; owner decides whether to revalidate or reconcile.",
    }
    phases = {
        "Worker": "Implement only approved scope; record fix and exact candidate before Validate.",
        "Validate": "Validate exact candidate and run attempts before Internal Auditor.",
        "Internal Auditor": "Audit exact scope, pins and evidence before returning to Head.",
        "Head": "Owner decides disposition; no automatic merge, closure or release.",
    }
    action = (phases[active["phase"]] if status == "resume" and active is not None
              else actions.get(status, "Stop and reconcile unknown state with Head."))
    reuse = {"status": "not_available", "links": []}
    if status in ("resume", "staged") and active is not None and active["issue"] == number:
        links = evidence_links(state["ledger"]["repository"], active["evidence"])
        if links:
            reuse["status"] = "revalidation_required"
            try:
                if (not active["fix_sha"] or not active["candidate_sha"]
                        or not active["pull_request"] or any(not active.get(k) for k in PIN_KEYS)):
                    raise ValueError("Missing exact evidence pins")
                # Only links recorded on this exact issue handoff are considered.
                # A run once recorded against another fix on this issue is stale.
                for index, record in enumerate(state["handoff"]["history"]):
                    previous = record["handoff"]
                    if previous["issue"] == number and previous["fix_sha"] != active["fix_sha"]:
                        old_runs = _archive_run_ids(state["ledger"]["repository"], index, record)
                        if any(evidence_run(state["ledger"]["repository"], link)[0] in old_runs
                               for link in links):
                            raise ValueError("Archived run belongs to another fix")
                gate.check_ancestry(api, state["prefix"], active["fix_sha"], active["candidate_sha"])
                verify_candidate_runs(api, state, active, links)
            except (ValueError, KeyError, TypeError, install.ApiError, OSError):
                reuse["status"] = "refused"
            else:
                reuse = {"status": "exact_run_revalidated", "links": links,
                         "issue": number, "fix_sha": active["fix_sha"],
                         "candidate_sha": active["candidate_sha"], "pull_request": active["pull_request"],
                         **{key: active[key] for key in sorted(PIN_KEYS)}}
            # Evidence checks may observe a PR or issue change after the initial
            # inspection. Never return the earlier phase action on that basis.
            try:
                latest = inspect(api, state, requested)
            except (ValueError, KeyError, TypeError, install.ApiError, OSError):
                status = "pr_state_unverified"
                action = actions[status]
                reuse = {"status": "refused", "links": []}
            else:
                observed = latest
                status = latest["status"]
                if status not in ("resume", "staged"):
                    action = actions.get(status, "Stop and reconcile unknown state with Head.")
                    reuse = {"status": "refused", "links": []}
                elif reuse["status"] == "refused":
                    status = "evidence_revalidation_required"
                    action = "Revalidate exact recorded evidence or return to Head; do not advance."
    debt = unresolved_integration_debt(state)
    if status == "head_scope_required":
        try:
            require_product_lineage(api, state)
        except (ValueError, KeyError, TypeError, install.ApiError, OSError) as exc:
            if isinstance(exc, install.ApiError) and exc.retry_after is not None:
                raise
            status = "product_lineage_reconciliation_required"
            action = "Verify target identity, baseline and historical product merge ancestry before claiming work."
    if status == "head_scope_required" and info is not None:
        terminal = any(row["issue"] == number and row["state"] in ("integrated", "retired")
                       for row in state["ledger"]["issues"])
        if terminal or info["state"] != "open":
            status = "issue_reconciliation_required"
            action = actions[status]
    if status == "head_scope_required" and debt:
        try:
            if number is None:
                raise ValueError("No exact proposed issue for deferral review")
            require_integration_debt_clear(api, state, number)
        except (ValueError, KeyError, TypeError, install.ApiError, OSError) as exc:
            if isinstance(exc, install.ApiError) and exc.retry_after is not None:
                raise
            status = "integration_debt_reconciliation_required"
            action = "Review outstanding production integration debt and exact bounded owner deferrals before unrelated claim."
        else:
            if any(row["issue"] == number for row in debt):
                action = "Owner may authorize scoped recovery of this existing issue; preserve its version and history."
    recovery_binding = None
    if status in ("head_scope_required", "integration_debt_reconciliation_required", "staged",
                  "closed_pr_rework_required") and info is not None and info["state"] == "open":
        try:
            recovery_binding = recovery_claim_binding(state, number)
        except ValueError:
            pass
    # Preserve explicit bounded continuation and the existing active lane.
    # A blocked or unspecified claim gets a deterministic debt-first advisory.
    scheduling = None
    if status == "integration_debt_reconciliation_required":
        scheduling = debt_first_plan(api, state, debt)
        if scheduling["status"] == "debt_review_required":
            status = "integration_debt_reconciliation_required"
            action = ("Head reviews outstanding debt in oldest-archive order; "
                      "select an existing obligation for recovery or reconciliation. "
                      "No automatic claim or authority.")
    if scheduling is not None or recovery_binding is not None:
        # Queue issue lookups can outlast the earlier product-lineage check.
        # Refuse the entire advisory, including unsigned recovery bindings.
        if install.read_ref(api, state["prefix"], state["manifest"]["product_branch"]) != state["product_sha"]:
            raise ValueError("Product state advanced; reload recovery plan")
    require_lease()
    return {**observed, "debt_first": scheduling, "recovery_claim_binding": recovery_binding, "integration_debt": [{"issue": row["issue"], "version": row["version"],
                  "state": row["state"]} for row in debt],
            "recovery_status": status, "recommended_next_action": action,
            "evidence_reuse": reuse, "read_only": True,
            "owner_decision_required": True, "evidence_verified": False}


def verify_closed_staged_pr(api, state, previous):
    """Require the same archived PR to remain closed and unmerged."""
    pr = pr_response(api.request("GET", state["prefix"] + "/pulls/" +
                                 str(issue_number(previous["pull_request"]))))
    if (not install.same_id(pr.get("number"), previous["pull_request"])
            or pr.get("state") != "closed" or pr.get("merged") is not False
            or pr["base"].get("ref") != state["manifest"]["product_branch"]
            or not install.same_id(pr["base"]["repo"].get("id"), state["manifest"]["target_repository_id"])):
        raise ValueError("Staged rework requires a verified closed unmerged PR")


# Preserve the historical archive envelope. Explicit owner evidence remains
# cooperative; this does not claim authenticated owner signatures.
DEFERRAL_DECISION = "VIB-INTEGRATION-DEFERRAL-1: "
DEFERRAL_MAX_SECONDS = 30 * 24 * 60 * 60
DEFERRAL_KEYS = {"schema_version", "repository", "repository_id", "product_branch",
                 "product_sha", "issue", "version", "criteria", "fix_sha",
                 "candidate_sha", "pull_request", "approved_at", "expires_at",
                 "authorized_next_issue", "reason", "review_trigger", "next_action"}


def deferral_record(record, *, historical=False):
    decision = record["decision"]
    if not decision.startswith(DEFERRAL_DECISION):
        return None
    try:
        policy = checkpoint.parse_json(decision[len(DEFERRAL_DECISION):])
    except ValueError as exc:
        if historical:
            return None
        raise ValueError("Invalid integration debt deferral record") from exc
    if (not isinstance(policy, dict) or set(policy) != DEFERRAL_KEYS
            or type(policy["schema_version"]) is not int or policy["schema_version"] != 1
            or record["disposition"] not in ("staged", "deferred")
            or record["merged_sha"] is not None):
        if historical:
            return None
        raise ValueError("Invalid integration debt deferral record")
    return policy


def check_deferral(api, state, record, next_issue=None):
    policy = deferral_record(record)
    if policy is None:
        raise ValueError("Unbounded integration debt; owner reconciliation required")
    active = record["handoff"]
    row = next(r for r in state["ledger"]["issues"] if r["issue"] == active["issue"])
    manifest = state["manifest"]
    for key in ("issue", "version", "fix_sha", "candidate_sha", "pull_request"):
        if policy[key] != active[key] or type(policy[key]) is not type(active[key]):
            raise ValueError("Integration debt deferral scope differs from archive")
    issue_number(policy["authorized_next_issue"])
    if (policy["authorized_next_issue"] == active["issue"]
            or (next_issue is not None and policy["authorized_next_issue"] != next_issue)
            or policy["criteria"] != row["acceptance"]
            or policy["repository"] != state["ledger"]["repository"]
            or not install.same_id(policy["repository_id"], manifest["target_repository_id"])
            or policy["product_branch"] != manifest["product_branch"]):
        raise ValueError("Integration debt deferral scope or target differs")
    for key in ("reason", "review_trigger", "next_action"):
        text(policy[key], "integration debt " + key)
    approved, expires = policy["approved_at"], policy["expires_at"]
    if (type(approved) is not int or type(expires) is not int
            or not 0 < expires - approved <= DEFERRAL_MAX_SECONDS
            or not approved <= time.time() < expires):
        raise ValueError("Integration debt deferral expired or invalid")
    prefix = state["prefix"]
    if install.read_ref(api, prefix, install.BRANCH) != state["ref"]:
        raise ValueError("Installed state advanced; reload integration debt review")
    meta = install.response_object(api.request("GET", prefix), "target repository")
    if (meta.get("full_name") != policy["repository"]
            or not install.same_id(meta.get("id"), policy["repository_id"])
            or install.product_target(meta, manifest) != policy["product_branch"]
            or policy["product_branch"] == install.BRANCH):
        raise ValueError("Integration debt target identity changed")
    target = install.require(install.SHA, policy["product_sha"], "deferral product revision")
    if (target != state["product_sha"]
            or install.read_ref(api, prefix, policy["product_branch"]) != target):
        raise ValueError("Integration debt deferral target is stale")
    if active["pull_request"] is not None:
        from tools import gate
        gate.check_ancestry(api, prefix, active["fix_sha"], active["candidate_sha"])
        require_fresh_snapshot(api, state, active)
        if active["evidence"]:
            verify_candidate_runs(api, state, active, active["evidence"])
    if install.read_ref(api, prefix, install.BRANCH) != state["ref"]:
        raise ValueError("Installed state advanced during integration debt review")
    if install.read_ref(api, prefix, policy["product_branch"]) != target:
        raise ValueError("Integration debt target changed during review")
    return policy


def integration_record_fix(state, prior):
    engineering = engineering_receipt(prior, state["ledger"])
    legacy = legacy_engineering_approval(prior)
    if engineering is not None:
        return engineering["policy"]["review"]["issues"][0]["fix_sha"]
    if legacy is not None:
        # A conflicting legacy pin cannot be silently resolved.
        if prior["handoff"]["fix_sha"] not in (None, legacy.group(2)):
            return ("conflicting", prior["handoff"]["fix_sha"], legacy.group(2))
        return legacy.group(2)
    return prior["handoff"]["fix_sha"]


def eligible_product_proof_basis(record):
    active = record["handoff"]
    return (record["disposition"] == "staged" and active["fix_sha"] is not None
            or record["disposition"] == "deferred" and active["fix_sha"] is not None
            and bool(active["candidate_sha"]) and bool(active["pull_request"])
            and all(active.get(key) for key in PIN_KEYS))


def outstanding_integration_records(state, *, proof_basis=False):
    # An obligation follows its original fix, not merely the issue number.
    # Renew only bounded ordinary decisions for the exact same issue and
    # original fix (or both pinless). Preserve all archives.
    outstanding = {}
    for record in state["handoff"]["history"]:
        if closure_receipt(record) is not None:
            continue
        active = record["handoff"]
        records = outstanding.setdefault(active["issue"], [])
        if record["disposition"] in ("staged", "deferred"):
            # Unreadable authorization preserves the obligation without allowing renewal.
            if deferral_record(record, historical=True) is not None:
                fix = integration_record_fix(state, record)
                records[:] = [prior for prior in records
                              if not (engineering_receipt(prior, state["ledger"]) is None
                                      and legacy_engineering_approval(prior) is None
                                      and integration_record_fix(state, prior) == fix
                                      and not (proof_basis and eligible_product_proof_basis(prior)))]
            records.append(record)
        elif record["disposition"] == "integrated":
            records[:] = [prior for prior in records
                          if integration_record_fix(state, prior) not in (None, active["fix_sha"])]
    return {number: records for number, records in outstanding.items() if records}


def renewed_staged_basis(state, number, index):
    """Keep an exact staged or product-deferred proof after renewal or pinless deferral."""
    history = state["handoff"]["history"]
    latest = closure_archive_index(state["handoff"], number)
    if latest is None or not 0 <= index < latest:
        return False
    prior, current = history[index], history[latest]
    fix = current["handoff"]["fix_sha"]
    pinless = current["disposition"] == "deferred" and fix is None
    renewal = (current["disposition"] in ("staged", "deferred")
               and fix == prior["handoff"]["fix_sha"]
               and (current["disposition"] == "deferred"
                    or deferral_record(current, historical=True) is not None))
    return (prior["handoff"]["issue"] == number and eligible_product_proof_basis(prior)
            and prior["handoff"]["fix_sha"] is not None and (pinless or renewal)
            and any(prior is r for r in outstanding_integration_records(
                state, proof_basis=True).get(number, [])))


def unresolved_integration_debt(state):
    outstanding = outstanding_integration_records(state)
    return [r for r in state["ledger"]["issues"]
            if r["state"] in ("staged", "deferred") or r["issue"] in outstanding]


def require_all_fixes_resolved(state, ledger, handoff, number):
    proposed = {**state, "ledger": ledger, "handoff": handoff}
    if outstanding_integration_records(proposed).get(number):
        raise ValueError("Integration proof leaves a different historical fix unresolved; owner reconciliation required")


def require_product_lineage(api, state, *, allow_stale_plan=False):
    """Check baseline and recorded product merges, never infer content from closure."""
    from tools import gate
    manifest, prefix = state["manifest"], state["prefix"]
    # Direct legacy fixture callers can omit install metadata. Every state
    # loaded from an actual installation validates this mandatory field.
    if "product_baseline_sha" not in manifest:
        return
    baseline = install.require(install.SHA, manifest["product_baseline_sha"], "product baseline")
    meta = install.response_object(api.request("GET", prefix), "target repository")
    if (meta.get("full_name") != state["ledger"]["repository"]
            or not install.same_id(meta.get("id"), manifest["target_repository_id"])):
        raise ValueError("Product lineage repository identity changed")
    branch = install.product_target(meta, manifest)
    current = install.require(install.SHA, state["product_sha"], "observed product revision")
    def lease():
        if install.read_ref(api, prefix, install.BRANCH) != state["ref"]:
            # Only an already-active experimental parallel planner may retain
            # an immutable stale intent. Publication still requires a fresh
            # lease and the existing bounded retry_scope ancestry proof.
            if allow_stale_plan and state["handoff"]["schema_version"] == 2:
                return False
            raise HandoffStale("Installed state advanced; reload product lineage")
        if install.read_ref(api, prefix, branch) != current:
            raise ValueError("Product lineage target advanced; reload")
        return True
    if not lease():
        return
    revisions = {baseline}
    archives = {}
    for record in state["handoff"]["history"]:
        if record["disposition"] == "integrated":
            archives.setdefault(record["handoff"]["issue"], []).append(record)
    for row in state["ledger"]["issues"]:
        if row["state"] == "integrated":
            prior = archives.get(row["issue"])
            if prior is None:
                raise ValueError("Product lineage lacks historical integration archive")
            revisions.update(install.require(install.SHA, record["merged_sha"], "historical product merge")
                             for record in prior)
    for revision in sorted(revisions):
        if revision != current:
            try:
                gate.check_ancestry(api, prefix, revision, current)
            except ValueError as exc:
                raise ValueError("Product lineage no longer contains a reviewed baseline or merge") from exc
    lease()


def require_integration_debt_clear(api, state, number):
    # Same-issue recovery remains available through normal owner claim.
    # Experimental parallel state remains frozen by its independent gate.
    if state["handoff"]["schema_version"] != 1:
        return
    debt = unresolved_integration_debt(state)
    archives = outstanding_integration_records(state)
    policies = []
    for row in debt:
        if row["issue"] == number:
            continue
        outstanding = archives.get(row["issue"], [])
        latest = next((record for record in reversed(state["handoff"]["history"])
                       if record["handoff"]["issue"] == row["issue"]
                       and closure_receipt(record) is None), None)
        if (not outstanding or row["state"] not in ("staged", "deferred")
                or latest is not outstanding[-1] or latest["disposition"] != row["state"]):
            raise ValueError("Missing current integration debt archive; owner reconciliation required")
        # A new pinless deferral cannot replace earlier outstanding authority.
        for prior in outstanding:
            policies.append(check_deferral(api, state, prior, number))
    return policies


RECOVERY_CLAIM = "recovery_only_claim"
RECOVERY_CLAIM_PREFIX = "VIB-RECOVERY-CLAIM-1: "
RECOVERY_CLAIM_MAX_SECONDS = 24 * 60 * 60


def recovery_claim_binding(state, number):
    """Return a proposed exact scope, never an approval or a debt discharge."""
    number = issue_number(number)
    require_unheld_scope(state, [number])
    if (state["handoff"]["schema_version"] != 1 or active_rows(state["handoff"])
            or pending_closure(state["handoff"]) is not None):
        raise ValueError("Recovery-only claim requires an idle singleton and no pending closure")
    debt = unresolved_integration_debt(state)
    row = next((r for r in debt if r["issue"] == number), None)
    if (len(debt) < 2 or row is None or row["state"] not in ("staged", "deferred", "blocked", "assigned")
            or not outstanding_integration_records(state).get(number)):
        raise ValueError("Recovery-only claim requires an existing reclaimable indebted issue")
    if (row["state"] == "staged"
            and row["version"].rsplit(".", 1)[0] != state["manifest"]["baseline_version"]):
        raise ValueError("Staged prior-line issue requires owner reconciliation")
    return {"schema_version": 1, "outcome": RECOVERY_CLAIM,
            "repository": state["ledger"]["repository"],
            "repository_id": state["manifest"]["target_repository_id"],
            "product_branch": state["manifest"]["product_branch"],
            "product_sha": install.require(install.SHA, state["product_sha"], "recovery product revision"),
            "installed_sha": install.require(install.SHA, state["ref"], "recovery installed revision"),
            "issue": number, "version": row["version"],
            "state_sha256": closure_digest({"ledger": state["ledger"], "handoff": state["handoff"]})}


def check_recovery_claim(api, state, number, policy, owner_approved):
    if owner_approved is not True:
        raise ValueError("Explicit owner approval of recovery-only claim required")
    binding = recovery_claim_binding(state, number)
    if (not isinstance(policy, dict) or set(policy) != set(binding) | {"approved_at", "expires_at", "reason"}
            or any(type(policy[k]) is not type(v) or policy[k] != v for k, v in binding.items())):
        raise ValueError("Recovery-only claim scope or exact state changed")
    text(policy["reason"], "recovery-only owner reason")
    approved, expires = policy["approved_at"], policy["expires_at"]
    if (type(approved) is not int or type(expires) is not int
            or not 0 < expires - approved <= RECOVERY_CLAIM_MAX_SECONDS
            or not approved <= time.time() < expires):
        raise ValueError("Recovery-only claim authorization expired or invalid")
    prefix, manifest = state["prefix"], state["manifest"]
    meta = install.response_object(api.request("GET", prefix), "recovery target repository")
    if (meta.get("full_name") != binding["repository"]
            or not install.same_id(meta.get("id"), binding["repository_id"])
            or meta.get("archived") or meta.get("disabled")
            or install.product_target(meta, manifest) != binding["product_branch"]
            or install.read_ref(api, prefix, install.BRANCH) != binding["installed_sha"]
            or install.read_ref(api, prefix, binding["product_branch"]) != binding["product_sha"]):
        raise ValueError("Recovery-only claim target or lease changed")
    if not approved <= time.time() < expires:
        raise ValueError("Recovery-only claim authorization expired during review")
    return copy.deepcopy(policy)


def claim(api, state, number, criteria, note, *, resume_prior_line=False, parallel=False,
          rework_staged=False, recovery_policy=None, recovery_approved=False):
    validate_handoff(state["handoff"], state["ledger"])
    if pending_closure(state["handoff"]) is not None:
        raise ValueError("Reconcile pending closure before claiming work")
    require_unheld_scope(state, [number])
    if recovery_policy is not None and parallel:
        raise ValueError("Recovery-only claim cannot enable parallel mode")
    if text(note, "next action").startswith(RECOVERY_CLAIM_PREFIX):
        raise ValueError("Recovery-only claim receipt is reserved for verified publication")
    if recovery_policy is not None:
        verified_recovery = check_recovery_claim(api, state, number, recovery_policy, recovery_approved)
        note = RECOVERY_CLAIM_PREFIX + json.dumps(
            {"policy": verified_recovery, "note": note}, sort_keys=True, separators=(",", ":"),
            ensure_ascii=True, allow_nan=False)
    if parallel or state["handoff"]["schema_version"] == 2:
        require_parallel_package(state)
        require_experimental_parallel()
    item = get_issue(api, state, number)
    if item.get("state") != "open":
        raise ValueError("Only an open GitHub issue can be claimed")
    ledger = copy.deepcopy(state["ledger"])
    handoff = copy.deepcopy(state["handoff"])
    rows = active_rows(handoff)
    active = next((a for a in rows if a["issue"] == number), None)
    if active is not None:
        if rework_staged:
            raise ValueError("Staged rework requires a staged issue")
        record = next(x for x in ledger["issues"] if x["issue"] == number)
        if criteria and criteria != record["acceptance"]:
            raise ValueError("Existing acceptance criteria differ")
        return ledger, handoff
    if parallel and handoff["schema_version"] == 1:
        require_parallel_package(state)
        handoff["schema_version"] = 2
        handoff["active"] = rows
    if handoff["schema_version"] == 1 and rows:
        raise ValueError("Another issue owns the active handoff")
    require_product_lineage(api, state,
                            allow_stale_plan=state["handoff"]["schema_version"] == 2)
    if recovery_policy is None:
        require_integration_debt_clear(api, state, number)
    # Explicit recovery authorization permits only this existing issue; all
    # other debt remains recorded and ordinary claims still use the gate.
    if handoff["schema_version"] == 2:
        require_parallel_package(state)
    baseline = state["manifest"]["baseline_version"]
    row = next((x for x in ledger["issues"] if x["issue"] == number), None)
    if row is not None and row["state"] in ("integrated", "retired"):
        raise ValueError("Historical issue cannot be reclaimed")
    if rework_staged and (row is None or row["state"] != "staged"):
        raise ValueError("Staged rework requires a staged issue")
    if row is not None and row["state"] == "staged":
        if resume_prior_line or row["version"].rsplit(".", 1)[0] != baseline:
            raise ValueError("Staged prior-line issue requires owner reconciliation")
        if criteria and criteria != row["acceptance"]:
            raise ValueError("Existing acceptance criteria differ")
        prior = next((r for r in reversed(handoff["history"]) if r["handoff"]["issue"] == number), None)
        if prior is None or prior["disposition"] != "staged":
            raise ValueError("Missing latest staged handoff")
        if rework_staged:
            verify_closed_staged_pr(api, state, prior["handoff"])
            worker = {"issue": number, "version": row["version"], "phase": "Worker",
                      "next_action": text(note, "next action"), "fix_sha": None,
                      "candidate_sha": None, "pull_request": None, "evidence": []}
            put_active(handoff, number, worker)
        else:
            put_active(handoff, number, refresh_candidate(api, state, prior["handoff"], note))
        row["state"] = "in_progress"
        validate_handoff(handoff, ledger)
        return ledger, handoff
    if row is not None and row["version"].rsplit(".", 1)[0] != baseline:
        prior_line = row["version"].rsplit(".", 1)[0]
        if (checkpoint.version_number(prior_line) >= checkpoint.version_number(baseline)
                or row["state"] not in ("assigned", "blocked", "deferred")):
            raise ValueError("Issue is not eligible for prior-line recovery; owner reconciliation required")
        if not resume_prior_line:
            raise ValueError("Prior-line issue requires explicit owner-approved --resume-prior-line")
        version = row["version"]
    else:
        if resume_prior_line:
            raise ValueError("Prior-line recovery requires an existing eligible historical issue")
        version, _ = checkpoint.register(ledger, number, baseline, criteria)
        row = next(x for x in ledger["issues"] if x["issue"] == number)
    if criteria and criteria != row["acceptance"]:
        raise ValueError("Existing acceptance criteria differ")
    row["state"] = "in_progress"
    put_active(handoff, number, {"issue": number, "version": version, "phase": "Worker",
                         "next_action": text(note, "next action"), "fix_sha": None,
                         "candidate_sha": None, "pull_request": None, "evidence": []})
    validate_handoff(handoff, ledger)
    return ledger, handoff

def advance(api, state, note, *, fix=None, candidate=None, pr=None, evidence=None,
            rework=False, return_to_head=False, refresh=False, issue=None):
    validate_handoff(state["handoff"], state["ledger"])
    ledger = copy.deepcopy(state["ledger"])
    handoff = copy.deepcopy(state["handoff"])
    active = select_active(handoff, issue)
    active["next_action"] = text(note, "next action")
    phase = active["phase"]
    if sum((rework, return_to_head, refresh)) > 1:
        raise ValueError("Choose one transition")
    if refresh:
        if phase == "Worker" or active["pull_request"] is None:
            raise ValueError("Refresh requires an existing PR candidate")
        if any(v is not None for v in (fix, candidate, pr)) or evidence:
            raise ValueError("Refresh preserves the original fix; do not supply replacement evidence")
        previous = copy.deepcopy(select_active(state["handoff"], active["issue"]))
        put_active(handoff, active["issue"], refresh_candidate(api, state, previous, note))
        handoff["history"].append({"handoff": previous, "disposition": "rework",
                                   "decision": "Refresh integration evidence: " + note, "merged_sha": None})
    elif rework:
        if phase == "Worker":
            raise ValueError("Already in Worker phase")
        if get_issue(api, state, active["issue"]).get("state") != "open":
            raise ValueError("Issue is not open; return to Head for owner reconciliation")
        if active["pull_request"] is not None:
            # Rework is allowed for stale or closed-unmerged PRs, never for a
            # merged PR (including a changed head) or an unverified PR state.
            existing = api.request("GET", state["prefix"] + "/pulls/" +
                                   str(issue_number(active["pull_request"])))
            if (existing.get("number") != active["pull_request"]
                    or existing.get("merged") is not False
                    or existing.get("state") not in ("open", "closed")):
                raise ValueError("PR is merged or state is unverified; return to Head for owner reconciliation")
        previous = copy.deepcopy(select_active(state["handoff"], active["issue"]))
        handoff["history"].append({"handoff": previous, "disposition": "rework",
                                   "decision": note, "merged_sha": None})
        active.update(phase="Worker", fix_sha=None, candidate_sha=None, pull_request=None, evidence=[])
        for key in PIN_KEYS:
            active.pop(key, None)
    elif return_to_head:
        if phase == "Head":
            raise ValueError("Already at Head")
        active["phase"] = "Head"
    elif get_issue(api, state, active["issue"]).get("state") != "open":
        raise ValueError("Issue is not open; return to Head for owner reconciliation")
    elif phase == "Worker":
        active.update(phase="Validate", fix_sha=fix, candidate_sha=candidate, pull_request=pr, evidence=[])
        validate_active(active, ledger)
        active.update(integration_snapshot(api, state, active))
    elif phase == "Validate":
        links = evidence_links(ledger["repository"], evidence or [])
        verify_candidate_runs(api, state, active, links)
        active.update(phase="Internal Auditor", evidence=links)
    elif phase == "Internal Auditor":
        verify_candidate_runs(api, state, active, active["evidence"])
        active["phase"] = "Head"
    else:
        raise ValueError("Head must decide or return to Worker")
    validate_handoff(handoff, ledger)
    return ledger, handoff

def finish(api, state, disposition, decision, *, policy=None, issue=None, deferral_approved=False):
    validate_handoff(state["handoff"], state["ledger"])
    ledger = copy.deepcopy(state["ledger"])
    handoff = copy.deepcopy(state["handoff"])
    active = select_active(handoff, issue)
    if active["phase"] != "Head":
        raise ValueError("Return to Head before deciding")
    if disposition not in ("blocked", "deferred", "staged", "integrated"):
        raise ValueError("Invalid disposition")
    if text(decision, "owner decision").startswith(ENGINEERING_DECISION):
        raise ValueError("Use the dedicated engineering completion command")
    merged = None
    if policy is not None and disposition != "integrated":
        raise ValueError("Post-merge policy applies only to integration")
    if disposition in ("staged", "integrated"):
        if not active["evidence"]:
            raise ValueError("Integration requires recorded verification evidence")
        pr = get_pr(api, state, active)
        if disposition == "staged":
            if pr.get("state") != "open" or pr.get("merged") is not False:
                raise ValueError("Staging requires an open unmerged PR")
            verify_candidate_runs(api, state, active, active["evidence"])
        else:
            if pr.get("state") != "closed" or pr.get("merged") is not True:
                raise ValueError("GitHub does not report a closed, merged PR")
            from tools import standard
            if isinstance(policy,dict) and policy.get("outcome")==standard.CODE_STACK_RECOVERY:
                if standard.incident_approval(policy)!=decision:
                    raise ValueError("Incident owner decision differs from reviewed policy")
            merged, links = standard.verify_integration(api, state, active, pr, policy)
            active["evidence"] = list(dict.fromkeys(active["evidence"] + links))
            decision = integration_decision(decision, policy)
    record = {"handoff": active, "disposition": disposition,
              "decision": text(decision, "owner decision"), "merged_sha": merged}
    if decision.startswith(DEFERRAL_DECISION):
        if deferral_approved is not True:
            raise ValueError("Explicit owner approval of integration debt deferral required")
        check_deferral(api, state, record)
    handoff["history"].append(record)
    next(x for x in ledger["issues"] if x["issue"] == active["issue"])["state"] = disposition
    put_active(handoff, active["issue"], None)
    if disposition == "integrated":
        require_all_fixes_resolved(state, ledger, handoff, active["issue"])
    validate_handoff(handoff, ledger)
    return ledger, handoff

def integration_decision(decision, policy):
    # Preserve the exact reviewed mapping in the existing decision field, without
    # changing the v1 archive schema or rewriting earlier receipts.
    return text(decision, "owner decision") + "\nPost-merge policy: " + json.dumps(
        policy, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)

HISTORICAL_INTEGRATION_DECISION = "VIB-HISTORICAL-INTEGRATION-1: "


def check_replacement_approval(policy, prior, decision, *, preview_tree=None):
    """Exact cooperative approval for replacing a staged archive's PR, not its history."""
    replacement = policy.get("replacement")
    changed = prior["disposition"] == "staged" and (
        policy["review"]["pull_request"] != prior["handoff"]["pull_request"])
    if not changed:
        if "replacement" in policy:
            raise ValueError("Replacement approval applies only to a different staged product PR")
        return
    if (not isinstance(replacement, dict)
            or set(replacement) != {"policy_sha256", "preview_tree_sha", "owner_decision",
                                    "content_review", "approved_at", "expires_at"}):
        raise ValueError("Explicit staged replacement PR approval required")
    basis = {key: value for key, value in policy.items() if key != "replacement"}
    if (replacement["policy_sha256"] != closure_digest(basis)
            or replacement["owner_decision"] != decision):
        raise ValueError("Staged replacement approval differs from exact reviewed proof")
    text(replacement["owner_decision"], "replacement owner decision")
    text(replacement["content_review"], "replacement retained-content review and exclusions")
    tree = install.require(install.SHA, replacement["preview_tree_sha"], "replacement preview tree")
    if preview_tree is not None and tree != preview_tree:
        raise ValueError("Staged replacement preview tree differs from approval")
    approved, expires = replacement["approved_at"], replacement["expires_at"]
    if (type(approved) is not int or type(expires) is not int
            or not 0 < expires - approved <= 24 * 60 * 60
            or not approved <= time.time() < expires):
        raise ValueError("Staged replacement approval expired or invalid")


def reconcile_historical_integration(api, state, number, decision, policy, *, allow_older=False):
    """Append one exact product integration without rewriting earlier evidence."""
    from tools import standard
    if (not isinstance(policy, dict)
            or set(policy) - {"replacement"} != {"schema_version", "outcome", "archive_index",
                              "archive_digest", "premerge", "review"}
            or type(policy["schema_version"]) is not int or policy["schema_version"] != 1
            or policy["outcome"] != "historical_product_integration"):
        raise ValueError("Invalid historical integration policy")
    number = issue_number(number)
    require_unheld_scope(state, [number])
    if state["handoff"]["schema_version"] != 1:
        raise ValueError("Historical integration requires singleton state")
    row = next((r for r in state["ledger"]["issues"] if r["issue"] == number), None)
    if row is None or row["state"] not in ("staged", "deferred", "blocked"):
        raise ValueError("Historical integration requires staged, deferred or blocked work")
    was_blocked = row["state"] == "blocked"
    latest = closure_archive_index(state["handoff"], number)
    index = policy["archive_index"]
    history = state["handoff"]["history"]
    if (type(index) is not int or not 0 <= index < len(history)
            or (not allow_older and not was_blocked and index != latest
                and not renewed_staged_basis(state, number, index))):
        raise ValueError("Historical integration archive occurrence changed")
    prior = history[index]
    if (prior["handoff"]["issue"] != number
            or prior["disposition"] not in ("staged", "deferred")
            or (index == latest and prior["disposition"] != row["state"])
            or not any(prior is record for record in outstanding_integration_records(state, proof_basis=True).get(number, []))
            or policy["archive_digest"] != closure_digest(prior)):
        raise ValueError("Historical integration archive digest or disposition changed")
    archived_product = None
    if prior["disposition"] == "staged":
        fix = prior["handoff"]["fix_sha"]
    else:
        engineering = engineering_receipt(prior, state["ledger"])
        legacy = legacy_engineering_approval(prior)
        if engineering is not None:
            if engineering["policy"]["production_branch"] != state["manifest"]["product_branch"]:
                raise ValueError("Historical engineering production target differs")
            fix = engineering["policy"]["review"]["issues"][0]["fix_sha"]
        elif legacy is not None:
            expected_pins = {"pull_request": int(legacy.group(1)), "fix_sha": legacy.group(2),
                             "candidate_sha": legacy.group(3)}
            for key, expected in expected_pins.items():
                recorded = prior["handoff"][key]
                if recorded is not None and recorded != expected:
                    raise ValueError("Historical engineering approval conflicts with archived handoff pin: " + key)
            fix = legacy.group(2)
        else:
            archived_product = prior["handoff"]
            fix = archived_product["fix_sha"]
            if (fix is None or not archived_product["candidate_sha"] or not archived_product["pull_request"]
                    or any(not archived_product.get(key) for key in PIN_KEYS)):
                raise ValueError("Deferred work lacks exact product pins or engineering approval; owner reconciliation required")
    review = policy["review"]
    standard.validate_policy(review)
    if (len(review["issues"]) != 1 or review["issues"][0]["issue"] != number
            or review["issues"][0]["fix_sha"] != fix
            or review["product_branch"] != state["manifest"]["product_branch"]):
        raise ValueError("Historical integration must preserve original fix and target")
    pre = policy["premerge"]
    if not isinstance(pre, dict) or set(pre) != {"merge_sha", "evidence"}:
        raise ValueError("Invalid historical pre-merge evidence")
    preview = install.require(install.SHA, pre["merge_sha"], "historical pre-merge revision")
    if archived_product is not None:
        old_base = archived_product["integration_base_sha"]
        old_preview = archived_product["integration_merge_sha"]
        base_advanced = review["base_sha"] != old_base
        preview_changed = preview != old_preview
        if (review["pull_request"] != archived_product["pull_request"]
                or review["head_sha"] != archived_product["candidate_sha"]
                or preview_changed != base_advanced):
            raise ValueError("Historical deferred integration must preserve original product pins")
        if base_advanced:
            from tools import gate
            gate.check_ancestry(api, state["prefix"], old_base, review["base_sha"])
    evidence = evidence_links(state["ledger"]["repository"], pre["evidence"])
    if not evidence:
        raise ValueError("Historical integration requires fresh product PR evidence")
    prefix = state["prefix"]
    candidate = {**copy.deepcopy(prior["handoff"]), "phase": "Head", "fix_sha": fix,
                 "candidate_sha": review["head_sha"], "pull_request": review["pull_request"],
                 "integration_base_sha": review["base_sha"], "integration_merge_sha": preview,
                 "evidence": list(evidence)}
    preview_policy = {"repository_id": review["repository_id"], "pull_request": review["pull_request"],
                      "head_sha": review["head_sha"], "base_sha": review["base_sha"], "merge_sha": preview}
    def check_preview():
        commit = install.response_object(api.request("GET", prefix + "/git/commits/" + preview),
                                         "historical proposed merge")
        if (commit.get("sha") != preview
                or [p.get("sha") for p in install.response_rows(commit.get("parents"), "preview parents")]
                    != [review["base_sha"], review["head_sha"]]
                or review["base_sha"] == review["head_sha"]):
            raise ValueError("Historical product preview parents differ")
        tree = install.require(install.SHA,
                               install.response_object(commit.get("tree"), "historical preview tree").get("sha"),
                               "historical preview tree")
        invalidated = invalidated_archive_runs(state, candidate)
        conflicting = invalidated_archive_runs(state, candidate, legacy_index=index)
        for link in evidence:
            run, attempt = evidence_run(state["ledger"]["repository"], link)
            if run in conflicting:
                raise ValueError("Archived run belongs to stale integration evidence; use a new run")
            root = prefix + "/actions/runs/" + str(run)
            for suffix in ("", "/attempts/" + str(attempt)):
                item = install.response_object(api.request("GET", root + suffix), "historical preview run")
                if run in invalidated and item.get("head_sha") != preview:
                    raise ValueError("Legacy missing preview pins require exact preview run evidence")
                standard.check_pr_run(item, preview_policy, run, attempt, api=api, prefix=prefix)
                # A historical preview is no longer available from the live PR.
                # Even an exact reported preview SHA needs the recorded PR association.
                if not install.response_rows(item.get("pull_requests", []), "historical PR associations"):
                    raise ValueError("Historical preview run lacks exact PR association")
        return tree
    check_replacement_approval(policy, prior, decision)
    preview_tree = check_preview()
    check_replacement_approval(policy, prior, decision, preview_tree=preview_tree)
    def read_pr():
        pr = get_pr(api, state, candidate)
        if not install.same_id((pr["head"].get("repo") or {}).get("id"),
                               state["manifest"]["target_repository_id"]):
            raise ValueError("Historical integration PR head repository differs")
        return pr
    merged, links = standard.verify_merged_destination(api, state, candidate, read_pr(), review,
        state["manifest"]["product_branch"], read_pr)
    if check_preview() != preview_tree:
        raise ValueError("Historical preview tree changed during review")
    actual = install.response_object(api.request("GET", prefix + "/git/commits/" + merged),
                                     "historical actual merge")
    if (actual.get("sha") != merged
            or [p.get("sha") for p in install.response_rows(actual.get("parents"), "actual merge parents")]
                != [review["base_sha"], review["head_sha"]]):
        raise ValueError("Historical actual merge identity or parents differ")
    actual_tree = install.require(install.SHA,
                                  install.response_object(actual.get("tree"), "historical actual merge tree").get("sha"),
                                  "historical actual merge tree")
    if actual_tree != preview_tree:
        raise ValueError("Historical actual merge tree differs from tested preview")
    # Final preview and tree reads may outlast the earlier product ancestry check.
    # GitHub cannot atomically compare both refs; later rollback is unsupported.
    from tools import gate
    branch = state["manifest"]["product_branch"]
    current = install.require(install.SHA, install.read_ref(api, prefix, branch), "current product revision")
    gate.check_ancestry(api, prefix, merged, current)
    if (install.read_ref(api, prefix, branch) != current
            or install.read_ref(api, prefix, install.BRANCH) != state["ref"]):
        raise ValueError("Historical integration target or installed state changed")
    check_replacement_approval(policy, prior, decision, preview_tree=preview_tree)
    candidate["evidence"] = list(dict.fromkeys(candidate["evidence"] + links))
    ledger, handoff = copy.deepcopy(state["ledger"]), copy.deepcopy(state["handoff"])
    next(r for r in ledger["issues"] if r["issue"] == number)["state"] = "integrated"
    handoff["history"].append({"handoff":candidate, "disposition":"integrated",
        "decision": HISTORICAL_INTEGRATION_DECISION + json.dumps(
            {"owner_decision": text(decision, "owner decision"), "policy": policy},
            sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False),
        "merged_sha": merged})
    if not allow_older:
        require_all_fixes_resolved(state, ledger, handoff, number)
    validate_handoff(handoff, ledger)
    return ledger, handoff


def recheck_historical_batch_runs(api, state, proofs):
    """Recheck every proof's latest and exact attempt after the complete batch review."""
    from tools import standard, gate
    prefix = state["prefix"]
    branch = state["manifest"]["product_branch"]
    product = install.require(install.SHA, install.read_ref(api, prefix, branch), "product revision")
    for proof in proofs:
        review = proof["review"]
        gate.check_ancestry(api, prefix, review["merge_sha"], product)
        preview_policy = {**review, "merge_sha": proof["premerge"]["merge_sha"]}
        selected = state["handoff"]["history"][proof["archive_index"]]["handoff"]
        candidate = {**selected, "fix_sha":review["issues"][0]["fix_sha"],
                     "candidate_sha":review["head_sha"], "pull_request":review["pull_request"],
                     "integration_base_sha":review["base_sha"],
                     "integration_merge_sha":preview_policy["merge_sha"]}
        invalidated = invalidated_archive_runs(state, candidate)
        conflicting = invalidated_archive_runs(state, candidate, legacy_index=proof["archive_index"])
        for link in proof["premerge"]["evidence"]:
            run, attempt = evidence_run(state["ledger"]["repository"], link)
            if run in conflicting:
                raise ValueError("Historical batch archived run belongs to stale evidence")
            root = prefix + "/actions/runs/" + str(run)
            for suffix in ("/attempts/" + str(attempt), ""):
                item = install.response_object(api.request("GET", root + suffix), "batch preview run")
                if run in invalidated and item.get("head_sha") != preview_policy["merge_sha"]:
                    raise ValueError("Historical batch legacy evidence requires exact preview")
                standard.check_pr_run(item, preview_policy, run, attempt, api=api, prefix=prefix)
                if not install.response_rows(item.get("pull_requests", []), "historical PR associations"):
                    raise ValueError("Historical batch preview association changed")
        mappings = {(t["run"], t["attempt"], t["workflow_id"])
                    for row in review["issues"] for criterion in row["criteria"] for t in criterion["checks"]}
        for run, attempt, workflow in sorted(mappings):
            root = prefix + "/actions/runs/" + str(run)
            for suffix in ("/attempts/" + str(attempt), ""):
                item = install.response_object(api.request("GET", root + suffix), "batch post-merge run")
                if (not install.same_id(item.get("id"), run)
                        or not install.same_id(item.get("run_attempt"), attempt)
                        or not install.same_id(item.get("workflow_id"), workflow)
                        or not install.same_id(install.response_object(item.get("repository"), "run repository").get("id"), review["repository_id"])
                        or not install.same_id(install.response_object(item.get("head_repository"), "run head repository").get("id"), review["repository_id"])
                        or item.get("head_sha") != review["merge_sha"] or item.get("head_branch") != branch
                        or item.get("event") not in ("push", "workflow_dispatch")
                        or item.get("status") != "completed" or item.get("conclusion") != "success"):
                    raise ValueError("Historical batch post-merge run changed during review")
    if (install.read_ref(api, prefix, branch) != product
            or install.read_ref(api, prefix, install.BRANCH) != state["ref"]):
        raise ValueError("Historical batch product or installed state changed")


HISTORICAL_BATCH = "historical_product_integration_batch"


def reconcile_historical_batch(api, state, number, decision, policy):
    """Prove every distinct historical fix before one atomic terminal transition."""
    if (not isinstance(policy, dict) or set(policy) != {"schema_version", "outcome", "proofs"}
            or type(policy["schema_version"]) is not int or policy["schema_version"] != 1
            or policy["outcome"] != HISTORICAL_BATCH):
        raise ValueError("Invalid historical integration batch")
    proofs = policy["proofs"]
    history = state["handoff"]["history"]
    if (not isinstance(proofs, list) or not 2 <= len(proofs) <= len(history)
            or any(not isinstance(proof, dict) or type(proof.get("archive_index")) is not int
                   for proof in proofs)):
        raise ValueError("Historical integration batch requires separate exact occurrence proofs")
    number = issue_number(number)
    indices = [proof["archive_index"] for proof in proofs]
    was_blocked = any(row["issue"] == number and row["state"] == "blocked"
                      for row in state["ledger"]["issues"])
    if (indices != sorted(set(indices)) or (not was_blocked
            and indices[-1] != closure_archive_index(state["handoff"], number)
            and not any(renewed_staged_basis(state, number, i) for i in indices))):
        raise ValueError("Historical integration batch occurrences must be unique, ordered and include the latest")
    ledger, handoff = copy.deepcopy(state["ledger"]), copy.deepcopy(state["handoff"])
    fixes = set()
    for proof in proofs:
        _, planned = reconcile_historical_integration(api, state, number, decision, proof, allow_older=True)
        record = planned["history"][-1]
        fix = record["handoff"]["fix_sha"]
        if fix in fixes:
            raise ValueError("Historical integration batch repeats a fix")
        fixes.add(fix)
        handoff["history"].append(record)
    next(row for row in ledger["issues"] if row["issue"] == number)["state"] = "integrated"
    require_all_fixes_resolved(state, ledger, handoff, number)
    validate_handoff(handoff, ledger)
    recheck_historical_batch_runs(api, state, proofs)
    return ledger, handoff


def reconcile(api, state, number, decision, *, policy=None):
    validate_handoff(state["handoff"], state["ledger"])
    if pending_closure(state["handoff"]) is not None:
        raise ValueError("Reconcile unresolved closure before integration reconciliation")
    if isinstance(policy, dict) and policy.get("outcome") == HISTORICAL_BATCH:
        return reconcile_historical_batch(api, state, number, decision, policy)
    if isinstance(policy, dict) and policy.get("outcome") == "historical_product_integration":
        return reconcile_historical_integration(api, state, number, decision, policy)
    ledger = copy.deepcopy(state["ledger"])
    handoff = copy.deepcopy(state["handoff"])
    # Reconciliation operates on one staged issue, not the active slot.
    # Its exact post-merge policy and final save scope protect other records.
    row = next((x for x in ledger["issues"] if x["issue"] == issue_number(number)), None)
    if row is None or row["state"] != "staged":
        raise ValueError("Integration reconciliation requires a staged issue")
    prior = next((x for x in reversed(handoff["history"]) if x["handoff"]["issue"] == number), None)
    if prior is None or prior["disposition"] != "staged":
        raise ValueError("Missing latest staged handoff")
    active = copy.deepcopy(prior["handoff"])
    pr = get_pr(api, state, active)
    if pr.get("state") != "closed" or pr.get("merged") is not True:
        raise ValueError("GitHub does not report a closed, merged PR")
    if not active["evidence"]:
        raise ValueError("Integration requires recorded verification evidence")
    from tools import standard
    merged, links = standard.verify_integration(api, state, active, pr, policy)
    active["evidence"] = list(dict.fromkeys(active["evidence"] + links))
    handoff["history"].append({"handoff": active, "disposition": "integrated",
        "decision": integration_decision(decision, policy), "merged_sha": merged})
    row["state"] = "integrated"
    require_all_fixes_resolved(state, ledger, handoff, number)
    return ledger, handoff


def verify_operation_commit(commit, operation_id):
    if (not isinstance(operation_id, str) or not re.fullmatch(r"[0-9a-f]{64}", operation_id)
            or not isinstance(commit.get("message"), str)
            or commit["message"].strip().splitlines()[-1:] != ["VIB-Operation: " + operation_id]):
        raise ValueError("Candidate operation receipt does not match")


def confirm_handoff(api, prefix, old, new, tree, *, operation_id=None):
    """Confirm the exact proposed commit, even if a later transaction advanced the ref."""
    for value, label in ((old, "previous"), (new, "candidate"), (tree, "tree")):
        install.require(install.SHA, value, label + " revision")
    for delay in (0, 0.25, 0.5, 1, 2, 4):
        if delay:
            install.time.sleep(delay)
        observed = install.read_ref(api, prefix, install.BRANCH)
        if observed == new:
            if operation_id is not None:
                commit = install.response_object(api.request("GET", prefix + "/git/commits/" + new), "candidate commit")
                if (commit.get("sha") != new or install.response_object(commit.get("tree"), "commit tree").get("sha") != tree
                        or [p.get("sha") for p in install.response_rows(commit.get("parents"), "commit parents")] != [old]):
                    raise ValueError("Candidate commit does not match the proposed transaction")
                verify_operation_commit(commit, operation_id)
            return observed
        if observed == old:
            continue
        if observed is None:
            raise ValueError("Installed branch disappeared")
        comparison = install.response_object(api.request("GET", prefix + "/compare/" + new + "..." + observed), "candidate comparison")
        if (comparison.get("status") != "ahead" or type(comparison.get("behind_by")) is not int
                or comparison.get("behind_by") != 0
                or type(comparison.get("ahead_by")) is not int or comparison["ahead_by"] <= 0
                or install.response_object(comparison.get("base_commit"), "base commit").get("sha") != new
                or install.response_object(comparison.get("merge_base_commit"), "merge base").get("sha") != new):
            raise ValueError("Observed revision does not establish candidate ancestry")
        commit = install.response_object(api.request("GET", prefix + "/git/commits/" + new), "candidate commit")
        if (commit.get("sha") != new or install.response_object(commit.get("tree"), "commit tree").get("sha") != tree
                or [p.get("sha") for p in install.response_rows(commit.get("parents"), "commit parents")] != [old]):
            raise ValueError("Candidate commit does not match the proposed transaction")
        if operation_id is not None:
            verify_operation_commit(commit, operation_id)
        return observed
    raise ValueError("Handoff commit not confirmed")

def persist_recovery_ticket(directory, ticket):
    """Opt-in host journal: immutable per-candidate file, flushed before PATCH."""
    from pathlib import Path
    root = Path(directory)
    if not root.is_dir():
        raise ValueError("Recovery directory must already exist")
    op = ticket.get("operation_id")
    candidate = ticket.get("candidate_sha")
    if not isinstance(op, str) or not re.fullmatch(r"[0-9a-f]{64}", op):
        raise ValueError("Invalid recovery operation identity")
    install.require(install.SHA, candidate, "recovery candidate")
    return persist_journal_record(root, op + "-" + candidate + ".json", ticket)


def persist_journal_record(root, filename, record):
    path = root / filename
    data = install.render(record).encode("utf-8")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    # Never overwrite a prior receipt (including a partial or corrupt receipt).
    # A failed write leaves a visible file and stops publication.
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, "wb") as output:
        output.write(data)
        output.flush()
        os.fsync(output.fileno())
    if os.name == "posix":
        dfd = os.open(root, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    return path


def validate_pending_intent(intent, prefix=None):
    keys = {"schema_version", "repository", "issue", "initial_sha", "operation_id"}
    if (not isinstance(intent, dict) or set(intent) != keys
            or type(intent["schema_version"]) is not int or intent["schema_version"] != 1
            or not isinstance(intent["repository"], str)
            or not intent["repository"].startswith("/repos/")
            or (prefix is not None and intent["repository"] != prefix)):
        raise ValueError("Invalid pending intent or repository mismatch")
    issue_number(intent["issue"])
    install.require(install.SHA, intent["initial_sha"], "initial installed SHA")
    op = intent["operation_id"]
    if not isinstance(op, str) or not re.fullmatch(r"[0-9a-f]{64}", op):
        raise ValueError("Invalid pending operation identity")
    return op


def persist_pending_intent(directory, intent):
    from pathlib import Path
    root = Path(directory)
    if not root.is_dir():
        raise ValueError("Recovery directory must already exist")
    op = validate_pending_intent(intent)
    return persist_journal_record(root, op + ".pending.json", intent)


def inspect_pending(api, state, path):
    """Read-only inventory; missing/unconfirmed evidence never authorizes replay."""
    from pathlib import Path
    path = Path(path)
    intent = checkpoint.parse_json(path.read_text(encoding="utf-8"))
    op = validate_pending_intent(intent, state["prefix"])
    if path.name != op + ".pending.json":
        raise ValueError("Pending journal filename does not match operation identity")
    outcomes = []
    for candidate in sorted(path.parent.glob(op + "-*.json")):
        candidate_sha = install.require(install.SHA, candidate.name[len(op)+1:-5],
                                        "recovery candidate filename")
        try:
            ticket = checkpoint.parse_json(candidate.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            # A damaged file cannot establish publication or nonpublication.
            # Preserve it untouched and keep inspecting the other tickets.
            outcomes.append({"status": "unreadable", "candidate_sha": candidate_sha,
                             "origin_ancestry_verified": False})
            continue
        if (not isinstance(ticket, dict) or ticket.get("operation_id") != op
                or ticket.get("issue") != intent["issue"]
                or ticket.get("repository") != intent["repository"]
                or candidate.name != op + "-" + str(ticket.get("candidate_sha")) + ".json"):
            raise ValueError("Pending candidate does not match journal identity")
        install.require(install.SHA, ticket.get("candidate_sha"), "recovery candidate")
        try:
            origin = intent["initial_sha"]
            parent = install.require(install.SHA, ticket.get("parent_sha"), "recovery parent")
            if origin != parent:
                try:
                    comparison = api.request("GET", state["prefix"] + "/compare/" + origin + "..." + parent)
                except install.ApiError as exc:
                    if exc.status != 404 or exc.retry_after is not None:
                        raise
                    raise ValueError("Pending journal origin or parent not found") from exc
                comparison = install.response_object(comparison, "journal ancestry")
                base = install.response_object(comparison.get("merge_base_commit"), "merge base")
                if (comparison.get("status") != "ahead"
                        or type(comparison.get("behind_by")) is not int or comparison["behind_by"] != 0
                        or type(comparison.get("ahead_by")) is not int or comparison["ahead_by"] <= 0
                        or base.get("sha") != origin
                        or install.response_object(comparison.get("base_commit"), "base commit").get("sha") != origin):
                    raise ValueError("Pending origin is not an ancestor of candidate parent")
            try:
                result = inspect_operation(api, state, ticket)
            except install.ApiError as exc:
                if exc.status != 404 or exc.retry_after is not None:
                    raise
                raise ValueError("Pending candidate evidence not found") from exc
            result["origin_ancestry_verified"] = True
        except ValueError:
            # Unconfirmed evidence is not proof of nonpublication. API errors
            # (including throttling) propagate immediately; do not keep polling.
            result = {"status": "unconfirmed", "candidate_sha": ticket["candidate_sha"],
                      "origin_ancestry_verified": False}
        outcomes.append(result)
    return {"status": "inspection_only", "operation_id": op, "issue": intent["issue"],
            "initial_sha": intent["initial_sha"], "candidates": outcomes,
            "origin_intent_authenticated": False,
            "read_only": True, "automatic_replay": False}


def non_state_entries(entries):
    """Exclude only the two state files and their tree ancestors."""
    return {p: entry for p, entry in entries.items()
            if p not in (LEDGER, HANDOFF)
            and not (entry[0] == "tree"
                     and any(f.startswith(p + "/") for f in (LEDGER, HANDOFF)))}


def inspect_operation(api, state, ticket):
    """Read-only proof of one published candidate; never resume or replay a write."""
    keys = {"schema_version", "repository", "issue", "parent_sha", "candidate_sha",
            "tree_sha", "operation_id"}
    if (not isinstance(ticket, dict) or set(ticket) != keys
            or type(ticket["schema_version"]) is not int or ticket["schema_version"] != 1
            or ticket["repository"] != state["prefix"]):
        raise ValueError("Invalid recovery ticket or repository mismatch")
    number = issue_number(ticket["issue"])
    old, new, tree = (install.require(install.SHA, ticket[k], k)
                      for k in ("parent_sha", "candidate_sha", "tree_sha"))
    operation_id = ticket["operation_id"]
    if not isinstance(operation_id, str) or not re.fullmatch(r"[0-9a-f]{64}", operation_id):
        raise ValueError("Invalid recovery operation identity")
    if old == new:
        raise ValueError("Invalid recovery candidate parent")
    try:
        observed = confirm_handoff(api, state["prefix"], old, new, tree,
                                   operation_id=operation_id)
        # Bind the issue label to the actual candidate delta, not only the ticket.
        # A matching trailer alone must not certify an unrelated tree mutation.
        from tools import lifecycle
        _, prior_entries = lifecycle.tree_entries(api, state["prefix"], old)
        observed_tree, next_entries = lifecycle.tree_entries(api, state["prefix"], new)
        # Recursive Git tree listings also contain ancestor directory entries,
        # whose object IDs change when either allowed state file changes.
        if observed_tree != tree or non_state_entries(prior_entries) != non_state_entries(next_entries):
            raise ValueError("Recovery candidate changed unrelated tree entries")
        def read_state(path, ref, entries):
            entry = entries.get(path)
            raw = install.read_text(api, state["prefix"], path, ref)
            if entry != ("blob", "100644", lifecycle.blob_id(raw)):
                raise ValueError("Recovery state blob identity mismatch")
            return checkpoint.parse_json(raw)
        before = read_state(LEDGER, old, prior_entries)
        after = read_state(LEDGER, new, next_entries)
        h0 = read_state(HANDOFF, old, prior_entries)
        h1 = read_state(HANDOFF, new, next_entries)
        if (before["repository"] != state["ledger"]["repository"]
                or after["repository"] != before["repository"]):
            raise ValueError("Recovery ledger repository mismatch")
        check_issue_delta({**state, "ledger": before, "handoff": h0}, after, h1, number,
                          historical=True)
        if issue_view(before, h0, number) == issue_view(after, h1, number):
            raise ValueError("Recovery candidate has no issue-local change")
    except (AttributeError, KeyError, TypeError) as exc:
        raise ValueError("Malformed recovery evidence; publication not confirmed") from exc
    return {"status": "published", "installed_sha": new, "observed_sha": observed,
            "issue": number, "operation_id": operation_id, "read_only": True}


class HandoffUnconfirmed(ValueError):
    """An exact candidate is available for inspection, not blind resubmission."""
    def __init__(self, candidate, retry_after=None):
        self.candidate_sha = candidate
        self.retry_after = retry_after
        delay = f"; wait at least {retry_after} seconds before inspecting" if retry_after is not None else ""
        super().__init__("Handoff outcome unconfirmed; inspect candidate " + candidate + " before retrying" + delay)

def check_issue_delta(state, ledger, handoff, number=None, *, historical=False):
    """Only one explicitly scoped issue may change in a session transaction.

    Preserve unrelated rows and active work, immutable existing criteria, and
    the exact historical archive prefix. Legacy callers may omit the issue
    only when the current/new active slot or a single append identifies it.
    This is a cooperative data-integrity guard, not an authorization boundary.
    Only read-only historical inspection may bypass current activation/hold rules;
    all save and recovery publication paths use the default mutation guard.
    """
    before_ledger, before_handoff = state["ledger"], state["handoff"]
    validate_handoff(before_handoff, before_ledger)
    checkpoint.check_history(ledger, before_ledger)
    validate_handoff(handoff, ledger)
    if ledger["repository"] != before_ledger["repository"]:
        raise ValueError("Ledger repository changed")
    history = before_handoff["history"]
    if handoff["history"][:len(history)] != history:
        raise ValueError("Historical handoff changed")
    appended = handoff["history"][len(history):]
    previous = {a["issue"]: a for a in active_rows(before_handoff)}
    proposed = {a["issue"]: a for a in active_rows(handoff)}
    changed = {n for n in previous.keys() | proposed.keys() if previous.get(n) != proposed.get(n)}
    migration = before_handoff["schema_version"] != handoff["schema_version"]
    if migration and (before_handoff["schema_version"], handoff["schema_version"]) != (1, 2):
        raise ValueError("Handoff schema downgrade is not supported")
    if number is None:
        if len(changed) == 1:
            number = next(iter(changed))
        elif not changed and appended:
            number = appended[0]["handoff"]["issue"]
        elif ledger == before_ledger and handoff == before_handoff:
            return
        else:
            raise ValueError("Issue scope required for state mutation")
    number = issue_number(number)
    if not historical:
        require_unheld_scope(state, [number])
    old_rows = {r["issue"]: r for r in before_ledger["issues"]}
    new_rows = {r["issue"]: r for r in ledger["issues"]}
    if {n:r for n,r in old_rows.items() if n != number} != {
            n:r for n,r in new_rows.items() if n != number}:
        raise ValueError("Issue scope violation: unrelated ledger row changed")
    if [r for r in before_ledger["issues"] if r["issue"] != number] != [
            r for r in ledger["issues"] if r["issue"] != number]:
        raise ValueError("Issue scope violation: unrelated ledger order changed")
    if number in old_rows:
        if new_rows[number]["acceptance"] != old_rows[number]["acceptance"]:
            raise ValueError("Issue scope violation: existing acceptance criteria changed")
        if old_rows[number]["state"] in ("integrated", "retired") and new_rows[number] != old_rows[number]:
            raise ValueError("Issue scope violation: terminal issue changed")
    if changed - {number}:
        raise ValueError("Issue scope violation: unrelated active handoff changed")
    if migration and (number in previous or number not in proposed or appended
                      or state["manifest"].get("enforcement", "disabled") != "disabled"):
        raise ValueError("Parallel migration requires a new owner-approved active claim")
    if handoff["schema_version"] == 2:
        require_parallel_package(state)
        if not historical:
            require_experimental_parallel()
    if any(r["handoff"]["issue"] != number for r in appended):
        raise ValueError("Issue scope violation: unrelated history appended")
    if number not in new_rows:
        raise ValueError("Issue scope does not identify a ledger record")
    if number in old_rows and old_rows[number]["state"] in ("integrated", "retired") and appended:
        raise ValueError("Issue scope violation: terminal issue history appended")


def verify_initial_claim(api, state, ledger, handoff, active, *, recovery_policy=None, recovery_approved=False):
    """Replay a new singleton claim, preserving criteria and staged recovery mode."""
    if handoff["schema_version"] != 1:
        return
    number = active["issue"]
    prior = next((row for row in state["ledger"]["issues"] if row["issue"] == number), None)
    row = next(row for row in ledger["issues"] if row["issue"] == number)
    prior_line = (prior is not None
                  and prior["version"].rsplit(".", 1)[0] != state["manifest"]["baseline_version"])
    rework_staged = prior is not None and prior["state"] == "staged" and active["phase"] == "Worker"
    note = active["next_action"]
    if recovery_policy is not None:
        if not note.startswith(RECOVERY_CLAIM_PREFIX):
            raise ValueError("Recovery-only claim receipt missing")
        receipt = checkpoint.parse_json(note[len(RECOVERY_CLAIM_PREFIX):])
        if (not isinstance(receipt, dict) or set(receipt) != {"policy", "note"}
                or receipt["policy"] != recovery_policy):
            raise ValueError("Recovery-only claim receipt differs from approved policy")
        note = receipt["note"]
    planned = claim(api, state, number, row["acceptance"], note,
                    resume_prior_line=prior_line, rework_staged=rework_staged,
                    recovery_policy=recovery_policy, recovery_approved=recovery_approved)
    if planned != (ledger, handoff):
        raise ValueError("New active handoff differs from the planned claim")


def verify_active_transition(api, state, ledger, handoff):
    """Reconstruct a singleton active-to-active change using the normal planner."""
    if state["handoff"]["schema_version"] != 1 or handoff["schema_version"] != 1:
        return
    prior, proposed = state["handoff"]["active"], handoff["active"]
    if prior is None or proposed is None or prior == proposed:
        return
    if prior["issue"] != proposed["issue"]:
        raise ValueError("Active handoff cannot transfer directly to another issue")
    before, after = prior["phase"], proposed["phase"]
    if len(handoff["history"]) > len(state["handoff"]["history"]):
        if after not in ("Worker", "Validate"):
            raise ValueError("Invalid archived active transition")
        options = {"refresh": after == "Validate", "rework": after == "Worker"}
    elif after == "Head" and before != "Head":
        # Return to Head can route stale or incomplete evidence for owner review.
        options = {"return_to_head": True}
    elif (before, after) == ("Worker", "Validate"):
        options = {"fix": proposed["fix_sha"], "candidate": proposed["candidate_sha"],
                   "pr": proposed["pull_request"]}
    elif (before, after) == ("Validate", "Internal Auditor"):
        options = {"evidence": proposed["evidence"]}
    else:
        raise ValueError("Invalid active phase transition for publication")
    expected = advance(api, state, proposed["next_action"], issue=prior["issue"], **options)
    if expected != (ledger, handoff):
        raise ValueError("Active handoff publication differs from the planned transition")


class HandoffStale(ValueError):
    """A known pre-publication conflict: no ref PATCH was sent."""


class HandoffRejected(install.ApiError):
    """A definitive ref rejection, not an ambiguous transport outcome."""
    def __init__(self, error, candidate, tree, operation_id=None):
        super().__init__(error.status, "PATCH", "git/refs", error.retry_after)
        self.candidate_sha, self.tree_sha = candidate, tree
        self.operation_id = operation_id


def save(api, state, ledger, handoff, apply=False, *, issue=None, operation_id=None,
         on_recovery_ticket=None, policy=None, engineering_approved=False, closure_approved=False,
         deferral_approved=False, recovery_approved=False, incident_approved=False):
    if operation_id is not None and (not isinstance(operation_id, str)
            or not re.fullmatch(r"[0-9a-f]{64}", operation_id)):
        raise ValueError("Invalid operation identity")
    # Freeze caller-owned publication inputs before any callback or validation.
    state, ledger, handoff, policy = copy.deepcopy((state, ledger, handoff, policy))
    check_issue_delta(state, ledger, handoff, issue)
    incident = isinstance(policy,dict) and policy.get("outcome")=="code_stack_1_mixed_evidence_v1"
    if incident:
        if apply and incident_approved is not True:
            raise ValueError("Explicit owner-approved incident publication required")
        appended = handoff["history"][len(state["handoff"]["history"]):]
        if (issue != 1 or handoff["active"] is not None or len(appended)!=1
                or appended[0]["disposition"]!="integrated" or appended[0]["handoff"]["issue"]!=1
                or not any(r["issue"]==1 and r["state"]=="integrated" for r in ledger["issues"])):
            raise ValueError("Incident policy applies only to exact Head integration")
    elif incident_approved:
        raise ValueError("Incident approval cannot authorize ordinary publication")
    if ledger == state["ledger"] and handoff == state["handoff"]:
        return {"status": "unchanged", "installed_sha": state["ref"]}
    unresolved = pending_closure(state["handoff"])
    if unresolved is not None:
        appended_closure = handoff["history"][len(state["handoff"]["history"]):]
        if (ledger != state["ledger"] or len(appended_closure) != 1
                or appended_closure[0]["handoff"]["issue"] != unresolved["issue"]
                or closure_receipt(appended_closure[0]) is None):
            raise ValueError("Reconcile unresolved closure before unrelated state publication")
    batch = isinstance(policy, dict) and policy.get("outcome") == HISTORICAL_BATCH
    recovery = isinstance(policy, dict) and policy.get("outcome") == RECOVERY_CLAIM
    if recovery:
        proposed = active_rows(handoff)
        if (active_rows(state["handoff"]) or len(proposed) != 1
                or handoff["schema_version"] != 1
                or handoff["history"] != state["handoff"]["history"]
                or proposed[0]["issue"] != policy.get("issue")):
            raise ValueError("Recovery-only policy applies only to a new exact singleton claim")
    def revalidate_claim_and_deferrals():
        verify_active_transition(api, state, ledger, handoff)
        policies = []
        previous = {a["issue"] for a in active_rows(state["handoff"])}
        for active in active_rows(handoff):
            if active["issue"] not in previous:
                require_product_lineage(api, state)
                if recovery:
                    policies.append(check_recovery_claim(api, state, active["issue"], policy, recovery_approved))
                    verify_initial_claim(api, state, ledger, handoff, active,
                                         recovery_policy=policy, recovery_approved=recovery_approved)
                else:
                    policies.extend(require_integration_debt_clear(api, state, active["issue"]) or [])
                    verify_initial_claim(api, state, ledger, handoff, active)
        appended = handoff["history"][len(state["handoff"]["history"]):]
        before = {row["issue"]: row for row in state["ledger"]["issues"]}
        transitions = {row["issue"] for row in ledger["issues"]
                       if row["state"] == "integrated" and
                       before.get(row["issue"], {}).get("state") != "integrated"}
        integrated_records = [r["handoff"]["issue"] for r in appended
                              if r["disposition"] == "integrated"]
        if set(integrated_records) - transitions:
            raise ValueError("Integration archive requires a matching integrated row transition")
        if batch and (len(transitions) != 1 or set(integrated_records) != transitions):
            raise ValueError("Historical integration batch requires one terminal issue transition")
        staged_transitions = {row["issue"] for row in ledger["issues"]
                              if row["state"] == "staged" and
                              before.get(row["issue"], {}).get("state") != "staged"}
        for number in staged_transitions:
            dispositions = [r for r in appended if r["handoff"]["issue"] == number
                            and closure_receipt(r) is None]
            if (not dispositions or dispositions[-1]["disposition"] != "staged"
                    or sum(r["disposition"] == "staged" for r in dispositions) != 1):
                raise ValueError("Staged row requires a matching final staged archive")
        for record in appended:
            if record["disposition"] != "staged":
                continue
            proposed = record["handoff"]
            prior = next((a for a in active_rows(state["handoff"])
                          if a["issue"] == proposed["issue"]), None)
            if (proposed["issue"] not in staged_transitions or prior is None
                    or prior["phase"] != "Head" or prior != proposed
                    or any(a["issue"] == proposed["issue"] for a in active_rows(handoff))):
                raise ValueError("Staged archive must preserve the original active Head handoff")
        debt_numbers = {row["issue"] for row in unresolved_integration_debt(state)}
        debt_numbers.update(row["issue"] for row in unresolved_integration_debt(
            {**state, "ledger": ledger, "handoff": handoff}))
        for row in ledger["issues"]:
            old = before.get(row["issue"])
            if (row["state"] == "retired" and (old is None or old["state"] != "retired")
                    and row["issue"] in debt_numbers):
                raise ValueError("Cannot retire issue with outstanding integration debt")
            if row["state"] == "integrated" and (old is None or old["state"] != "integrated"):
                proof = [r for r in appended if r["handoff"]["issue"] == row["issue"]
                         and r["disposition"] == "integrated"]
                if not batch and len(proof) != 1:
                    raise ValueError("Integration debt cannot clear without exact integration archive")
                dispositions = [r for r in appended if r["handoff"]["issue"] == row["issue"]
                                and closure_receipt(r) is None]
                if batch:
                    if len(proof) < 2 or appended != proof or any(
                            not r["decision"].startswith(HISTORICAL_INTEGRATION_DECISION) for r in proof):
                        raise ValueError("Historical integration batch requires only exact integration archives")
                    first = checkpoint.parse_json(proof[0]["decision"][len(HISTORICAL_INTEGRATION_DECISION):])
                    if (not isinstance(first, dict) or set(first) != {"owner_decision", "policy"}
                            or reconcile(api, state, row["issue"], first["owner_decision"],
                                         policy=policy) != (ledger, handoff)):
                        raise ValueError("Historical integration batch publication differs from reviewed intent")
                    continue
                if dispositions[-1] != proof[0]:
                    raise ValueError("Final archive disposition must match integrated row")
                record = proof[0]
                if record["decision"].startswith(HISTORICAL_INTEGRATION_DECISION):
                    receipt = checkpoint.parse_json(record["decision"][len(HISTORICAL_INTEGRATION_DECISION):])
                    if (not isinstance(receipt, dict) or set(receipt) != {"owner_decision", "policy"}
                            or receipt["policy"] != policy or not isinstance(policy, dict)
                            or policy.get("outcome") != "historical_product_integration"):
                        raise ValueError("Historical integration requires exact reconciliation proof")
                    index = policy.get("archive_index")
                    history = state["handoff"]["history"]
                    if type(index) is not int or not 0 <= index < len(history):
                        raise ValueError("Historical integration archive occurrence changed")
                    archived = history[index]
                    if ("replacement" in policy or
                            (archived["disposition"] == "staged" and (
                             archived["handoff"]["pull_request"] != policy["review"]["pull_request"]
                             or archived["handoff"]["pull_request"] != record["handoff"]["pull_request"]))):
                        if reconcile(api, state, row["issue"], receipt["owner_decision"], policy=policy) != (ledger, handoff):
                            raise ValueError("Staged replacement publication differs from reviewed intent")
                else:
                    prior = next((a for a in active_rows(state["handoff"])
                                  if a["issue"] == row["issue"]), None)
                    if prior is None:
                        archived = next((r for r in reversed(state["handoff"]["history"])
                                         if r["handoff"]["issue"] == row["issue"]
                                         and closure_receipt(r) is None), None)
                        if archived is None or archived["disposition"] != "staged":
                            raise ValueError("Historical integration requires exact reconciliation proof")
                        prior = archived["handoff"]
                    proposed = record["handoff"]
                    if (prior["phase"] != "Head" or any(prior.get(k) != proposed.get(k)
                            for k in PIN_KEYS | {"fix_sha", "candidate_sha", "pull_request"})
                            or not set(prior["evidence"]).issubset(proposed["evidence"])):
                        raise ValueError("Integration publication must preserve original handoff pins")
                    if isinstance(policy, dict) and policy.get("outcome") in ("active_head_recovery","code_stack_1_mixed_evidence_v1"):
                        from tools import standard
                        merged, links = standard.verify_integration(api, state, prior,
                            get_pr(api, state, prior), policy)
                        expected = {**prior, "evidence": list(dict.fromkeys(prior["evidence"] + links))}
                        suffix = "\nPost-merge policy: " + json.dumps(
                            policy, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
                        if (proposed != expected or record["merged_sha"] != merged
                                or not record["decision"].endswith(suffix)
                                or (policy.get("outcome")==standard.CODE_STACK_RECOVERY and
                                    record["decision"]!=integration_decision(standard.incident_approval(policy),policy))):
                            raise ValueError("Active Head recovery publication differs from reviewed proof")
                require_all_fixes_resolved(state, ledger, handoff, row["issue"])
        blocked = [r for r in appended if r["disposition"] == "blocked" and closure_receipt(r) is None]
        enters_blocked = any(row["state"] == "blocked" and before.get(row["issue"], {}).get("state") != "blocked"
                             for row in ledger["issues"])
        if blocked or enters_blocked:
            if len(blocked) != 1 or not enters_blocked or finish(
                    api, state, "blocked", blocked[0]["decision"],
                    issue=blocked[0]["handoff"]["issue"]) != (ledger, handoff):
                raise ValueError("Blocked publication differs from the planned Head disposition")
        deferred_transitions = {row["issue"] for row in ledger["issues"]
                                if row["state"] == "deferred" and
                                before.get(row["issue"], {}).get("state") != "deferred"}
        for number in deferred_transitions:
            dispositions = [r for r in appended if r["handoff"]["issue"] == number
                            and closure_receipt(r) is None]
            if (not dispositions or dispositions[-1]["disposition"] != "deferred"
                    or sum(r["disposition"] == "deferred" for r in dispositions) != 1):
                raise ValueError("Deferred row requires a matching final deferred archive")
        for record in appended:
            bounded = deferral_record(record)
            if ((record["disposition"] == "deferred" and closure_receipt(record) is None)
                    or bounded is not None):
                proposed = record["handoff"]
                prior = next((a for a in active_rows(state["handoff"])
                              if a["issue"] == proposed["issue"]), None)
                if (prior is None or prior["phase"] != "Head" or prior != proposed
                        or any(a["issue"] == proposed["issue"] for a in active_rows(handoff))
                        or (record["disposition"] == "deferred"
                            and proposed["issue"] not in deferred_transitions)):
                    raise ValueError("Integration debt deferral must preserve the original active Head handoff")
            if bounded is not None:
                if deferral_approved is not True:
                    raise ValueError("Explicit owner approval of integration debt deferral required")
                policies.append(check_deferral(api, state, record))
        if state["handoff"]["schema_version"] == handoff["schema_version"] == 1:
            prior = state["handoff"]["active"]
            if prior is not None and handoff["active"] is None:
                dispositions = [r for r in appended if r["handoff"]["issue"] == prior["issue"]
                                and closure_receipt(r) is None]
                row = next(r for r in ledger["issues"] if r["issue"] == prior["issue"])
                if (prior["phase"] != "Head" or len(dispositions) != 1
                        or row["state"] not in ("blocked", "deferred", "staged", "integrated")
                        or dispositions[0]["disposition"] != row["state"]):
                    raise ValueError("Active handoff removal requires a matching Head disposition archive")
        return policies
    revalidate_claim_and_deferrals()
    if not apply:
        return {"status": "planned", "ledger": ledger, "handoff": handoff}
    # Recheck proof for newly staged rows before persisting. A stale stage
    # must not be published merely because its earlier plan was successful.
    appended = handoff["history"][len(state["handoff"]["history"]):]
    # A staged-to-Worker rework has no new archive entry. Recover the exact
    # archived PR from the verified prior state rather than trusting a caller pin.
    staged_issues = {row["issue"] for row in state["ledger"]["issues"] if row["state"] == "staged"}
    rework_prs = []
    for active in active_rows(handoff):
        if active["phase"] == "Worker" and active["issue"] in staged_issues:
            prior = next((record for record in reversed(state["handoff"]["history"])
                          if record["handoff"]["issue"] == active["issue"]), None)
            if prior is None or prior["disposition"] != "staged":
                raise ValueError("Missing latest staged handoff")
            rework_prs.append(prior["handoff"])
    def revalidate_publication():
        from tools import standard
        policies = revalidate_claim_and_deferrals()
        for previous in rework_prs:
            verify_closed_staged_pr(api, state, previous)
        for record in appended:
            active = record["handoff"]
            closure = closure_receipt(record)
            engineering = engineering_receipt(record, ledger)
            if closure is not None:
                if closure["status"] == "cancelled":
                    expected = cancel_closure_plan(api, state, active["issue"], closure["policy"],
                        closure["cancellation"]["owner_decision"], owner_approved=closure_approved,
                        recovery_execution=closure.get("execution_id"))
                else:
                    expected = closure_plan(api, state, active["issue"], closure["policy"], closure["status"],
                                            owner_approved=closure_approved,
                                            execution_id=closure.get("execution_id"))
                if expected != (ledger, handoff):
                    raise ValueError("Closure publication proof does not match reviewed intent")
            elif engineering is not None:
                expected = finish_engineering(api, state, engineering["owner_decision"],
                    policy=engineering["policy"], owner_approved=engineering_approved, issue=active["issue"])
                if expected != (ledger, handoff):
                    raise ValueError("Engineering publication proof does not match reviewed record")
            elif record["disposition"] == "staged":
                verify_candidate_runs(api, state, active, active["evidence"])
            elif record["disposition"] == "integrated":
                if batch:
                    # The entire batch was re-derived and compared above, including
                    # every exact occurrence, run, criterion and final containment.
                    continue
                if record["decision"].startswith(HISTORICAL_INTEGRATION_DECISION):
                    receipt = checkpoint.parse_json(record["decision"][len(HISTORICAL_INTEGRATION_DECISION):])
                    if (not isinstance(receipt, dict) or set(receipt) != {"owner_decision", "policy"}
                            or receipt["policy"] != policy
                            or reconcile(api, state, active["issue"], receipt["owner_decision"],
                                         policy=policy) != (ledger, handoff)):
                        raise ValueError("Historical integration publication differs from reviewed intent")
                    continue
                merged, links = standard.verify_integration(api, state, active,
                                                             get_pr(api, state, active), policy)
                if (merged != record["merged_sha"] or not set(links).issubset(active["evidence"])
                        or not record["decision"].endswith("\nPost-merge policy: " + json.dumps(
                            policy, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False))):
                    raise ValueError("Integrated publication proof does not match reviewed record")
        return policies
    revalidate_publication()
    prefix, old = state["prefix"], state["ref"]
    if install.read_ref(api, prefix, install.BRANCH) != old:
        raise HandoffStale("Installed branch advanced; reload")
    commit = api.request("GET", prefix + "/git/commits/" + old)
    if commit.get("sha") != old:
        raise ValueError("Wrong installed commit")
    tree = api.request("POST", prefix + "/git/trees", {
        "base_tree": install.require(install.SHA, commit["tree"]["sha"], "installed tree"),
        "tree": [{"path": p, "type": "blob", "mode": "100644", "content": install.render(v)}
                 for p, v in ((LEDGER, ledger), (HANDOFF, handoff))],
    })["sha"]
    message = "VIB cooperative handoff"
    if operation_id is not None:
        message += "\n\nVIB-Operation: " + operation_id
    new = api.request("POST", prefix + "/git/commits", {"message": message,
        "tree": install.require(install.SHA, tree, "handoff tree"), "parents": [old]})["sha"]
    install.require(install.SHA, new, "handoff commit")
    if new == old:
        raise ValueError("Proposed handoff commit equals its parent")
    # Emit the exact recovery ticket before publication. If its sink fails,
    # do not attempt the ref update. It contains no raw intent or credential.
    if operation_id is not None and on_recovery_ticket is not None:
        on_recovery_ticket({"schema_version": 1, "repository": prefix, "issue": issue_number(issue),
                            "parent_sha": old, "candidate_sha": new, "tree_sha": tree,
                            "operation_id": operation_id})
    # A journal sink can take time. Check proof after it completes, as close
    # to the actual ref update as possible (the API is not a shared transaction).
    policies = revalidate_publication()
    # Recheck the lease even for ordinary transitions that have no PR or
    # deferral proof. A ticket sink or object creation can outlast the lease.
    if install.read_ref(api, prefix, install.BRANCH) != old:
        raise HandoffStale("Installed branch advanced before publication; reload")
    if policies and install.read_ref(api, prefix, state["manifest"]["product_branch"]) != state["product_sha"]:
        raise ValueError("Integration debt deferral target changed before publication")
    if batch:
        # Final bounded recheck after the ordinary publication lease reads.
        # This checks both refs at the end, but cannot make remote evidence
        # reads and the subsequent PATCH a shared transaction.
        recheck_historical_batch_runs(api, state, policy["proofs"])
    # The final lease and batch run observations may outlast a replacement approval.
    historical = policy.get("proofs", []) if batch else [policy]
    for proof in historical:
        if isinstance(proof, dict) and "replacement" in proof:
            record = state["handoff"]["history"][proof["archive_index"]]
            check_replacement_approval(proof, record, proof["replacement"]["owner_decision"])
    if isinstance(policy,dict) and policy.get("outcome")=="code_stack_1_mixed_evidence_v1":
        from tools import standard
        standard.incident_state(api,state)
        standard.incident_approval(policy)
    now = time.time()
    for proof in historical:
        if isinstance(proof, dict) and "replacement" in proof:
            approval = proof["replacement"]
            if not approval["approved_at"] <= now < approval["expires_at"]:
                raise ValueError("Staged replacement approval expired before publication")
    for deferral in policies:
        if not deferral["approved_at"] <= now < deferral["expires_at"]:
            if recovery:
                raise ValueError("Recovery-only claim authorization expired before publication")
            raise ValueError("Integration debt deferral expired before publication")
    # Non-force REST update preserves fast-forward history. This is not a
    # general expected-old CAS nor an atomic check of the product branch.
    ambiguous = False
    try:
        api.request("PATCH", prefix + "/git/refs/heads/" + install.BRANCH, {"sha": new, "force": False})
    except (install.ApiTransportError, install.ResponseDecodeError, json.JSONDecodeError):
        ambiguous = True
    except install.ApiError as error:
        # Rate limits and permanent errors must not trigger polling or resubmission.
        if error.retry_after is None and error.status in (409, 422):
            raise HandoffRejected(error, new, tree, operation_id) from None
        # A 5xx/408 can be returned after publication. Preserve the candidate
        # even if a Retry-After prevents immediate readback. Never repeat PATCH.
        if error.status not in (408, 500, 502, 503, 504):
            raise
        if error.retry_after is not None:
            if error.retry_after > 8:
                raise HandoffUnconfirmed(new, error.retry_after) from None
            install.time.sleep(error.retry_after)
        ambiguous = True
    try:
        observed = confirm_handoff(api, prefix, old, new, tree, operation_id=operation_id)
    except install.ApiError as error:
        raise HandoffUnconfirmed(new, error.retry_after) from None
    except (ValueError, KeyError, TypeError, OSError, AttributeError):
        # Valid JSON can still have the wrong shape (for example a list or
        # null instead of a ref/compare/commit object). Preserve the candidate
        # after publication; never treat malformed readback as a retry signal.
        raise HandoffUnconfirmed(new) from None
    result = {"status": "saved", "installed_sha": new}
    if operation_id is not None:
        result["operation_id"] = operation_id
    if observed != new or ambiguous:
        result.update(observed_sha=observed, recovered_response=ambiguous)
    return result

def issue_view(ledger, handoff, number):
    """Snapshot every issue-local record, including all archived transitions."""
    return (next((r for r in ledger["issues"] if r["issue"] == number), None),
            next((a for a in active_rows(handoff) if a["issue"] == number), None),
            [r for r in handoff["history"] if r["handoff"]["issue"] == number])


def retry_scope(api, previous, fresh, number, rejection, *, _history_cache=None):
    """Prove intervening single-parent commits did not touch this issue.

    Reading only the two endpoint snapshots would miss a change-and-revert.
    Bound ancestry work, reject rewrites/merges, and never trust an API error
    alone as evidence of contention.
    """
    if (fresh["prefix"] != previous["prefix"] or fresh["manifest"] != previous["manifest"]
            or fresh["product_sha"] != previous["product_sha"]):
        raise ValueError("Package, repository or product changed; review before retrying")
    old, cursor = previous["ref"], fresh["ref"]
    if cursor == old:
        raise rejection
    prefix = fresh["prefix"]
    path = []
    for _ in range(32):
        if cursor == old:
            break
        commit = install.response_object(api.request("GET", prefix + "/git/commits/" + cursor), "intervening commit")
        parents = install.response_rows(commit.get("parents"), "commit parents")
        if commit.get("sha") != cursor or len(parents) != 1:
            raise ValueError("Intervening history is not a verified linear handoff chain")
        parent = install.require(install.SHA, parents[0].get("sha"), "intervening parent")
        if parent == cursor:
            raise ValueError("Invalid intervening parent")
        path.append((cursor, commit, parent))
        cursor = parent
    if cursor != old:
        raise ValueError("Contention ancestry bound exceeded; inspect before retrying")
    confirmed = None
    if isinstance(rejection, HandoffRejected):
        for sha, commit, parent in path:
            if sha == rejection.candidate_sha:
                if parent != old or install.response_object(commit.get("tree"), "commit tree").get("sha") != rejection.tree_sha:
                    raise HandoffUnconfirmed(sha)
                if rejection.operation_id is not None:
                    try:
                        verify_operation_commit(commit, rejection.operation_id)
                    except ValueError:
                        raise HandoffUnconfirmed(sha) from None
                confirmed = sha
                break
    try:
        validate_retry_history(api, previous, fresh, number, path, confirmed, _history_cache=_history_cache)
    except ValueError as exc:
        if confirmed is not None:
            # The candidate exists, but the later chain has not qualified.
            # Retain its identity for read-only inspection, never replay.
            raise HandoffUnconfirmed(confirmed) from exc
        raise
    return confirmed


def validate_retry_history(api, previous, fresh, number, path, confirmed=None, *, _history_cache=None):
    """Check each adjacent transaction even when the candidate is already published."""
    prefix, old = fresh["prefix"], previous["ref"]
    expected = issue_view(previous["ledger"], previous["handoff"], number)
    history = previous["handoff"]["history"]
    prior_ledger = previous["ledger"]
    prior_handoff = previous["handoff"]
    prior_schema = prior_handoff["schema_version"]
    from tools import lifecycle
    key = (prefix, old)
    if _history_cache is not None and key in _history_cache:
        old_entries = _history_cache[key]
    else:
        _, old_entries = lifecycle.tree_entries(api, prefix, old)
    package_paths = previous["manifest"]["package_files_sha256"]
    protected = {p: old_entries.get(p) for p in package_paths}
    if any(entry is None or entry[:2] != ("blob", "100644") for entry in protected.values()):
        raise ValueError("Original package tree invalid during contention")
    prior_entries = old_entries
    for sha, commit, _ in reversed(path):
        _, entries = lifecycle.tree_entries(api, prefix, sha, commit=commit)
        if any(entries.get(p) != entry for p, entry in protected.items()):
            raise ValueError("Installed package changed during contention")
        if sha == confirmed and non_state_entries(prior_entries) != non_state_entries(entries):
            raise ValueError("Confirmed candidate changed unrelated tree entries")
        def read(file, prior_value):
            entry = entries.get(file)
            if (entry is None or entry[:2] != ("blob", "100644")
                    or not isinstance(entry[2], str) or not install.SHA.fullmatch(entry[2])):
                raise ValueError("Invalid state blob during contention")
            if entry == prior_entries.get(file):
                return prior_value
            raw = install.read_text(api, prefix, file, sha)
            if lifecycle.blob_id(raw) != entry[2]:
                raise ValueError("State blob identity mismatch during contention")
            return checkpoint.parse_json(raw)
        if read("vib-install.json", previous["manifest"]) != previous["manifest"]:
            raise ValueError("Installed manifest changed during contention")
        ledger, handoff = read(LEDGER, prior_ledger), read(HANDOFF, prior_handoff)
        validate_handoff(handoff, ledger)
        checkpoint.check_history(ledger, prior_ledger)
        current_rows = {row["issue"]: row for row in ledger["issues"]}
        for row in prior_ledger["issues"]:
            if current_rows[row["issue"]]["acceptance"] != row["acceptance"]:
                raise ValueError("Historical acceptance changed during contention")
            if row["state"] in ("integrated", "retired") and current_rows[row["issue"]] != row:
                raise ValueError("Terminal record changed during contention")
        if handoff["schema_version"] < prior_schema:
            raise ValueError("Handoff schema regressed during contention")
        if (handoff["history"][:len(history)] != history
                or (confirmed is None and issue_view(ledger, handoff, number) != expected)):
            raise ValueError("Issue or archive changed during contention; inspect before retrying")
        # Validate every adjacent transaction under its own inferred issue scope,
        # not the issue being retried. This also protects terminal archive appends.
        previous_rows = {row["issue"]: row for row in prior_ledger["issues"]}
        before_active = {row["issue"]: row for row in active_rows(prior_handoff)}
        after_active = {row["issue"]: row for row in active_rows(handoff)}
        changed = {n for n in previous_rows.keys() | current_rows.keys()
                   if previous_rows.get(n) != current_rows.get(n)}
        changed.update(n for n in before_active.keys() | after_active.keys()
                       if before_active.get(n) != after_active.get(n))
        changed.update(record["handoff"]["issue"] for record in handoff["history"][len(history):])
        if len(changed) > 1:
            raise ValueError("Multiple issue scopes changed during contention")
        if sha == confirmed and changed != {number}:
            raise ValueError("Confirmed candidate does not change exactly its issue scope")
        historical = {**previous, "ledger": prior_ledger, "handoff": prior_handoff}
        check_issue_delta(historical, ledger, handoff, next(iter(changed), None))
        history = handoff["history"]
        prior_ledger = ledger
        prior_handoff = handoff
        prior_entries = entries
        prior_schema = handoff["schema_version"]
    if prior_ledger != fresh["ledger"] or prior_handoff != fresh["handoff"]:
        raise ValueError("Reconstructed history does not match fresh endpoint")
    # Retain only the last fully qualified immutable tree in this invocation.
    # No live reference, installed bytes or failed history is cached.
    if _history_cache is not None:
        _history_cache.clear()
        _history_cache[(prefix, fresh["ref"])] = dict(prior_entries)


def planned_issue_view(ledger, handoff, number, new_issue):
    view = copy.deepcopy(issue_view(ledger, handoff, number))
    if new_issue:
        # An uncommitted allocation may change to the next available checkpoint.
        for row in view[:2]:
            if row is not None:
                row["version"] = None
    return view


def operation_identity(state, issue, intended, request=None):
    """A receipt fingerprint, not a durable pending-operation journal.

    Bind the initial immutable ref, installation/product and normalized
    transition; CLI request parameters distinguish otherwise equivalent plans.
    No raw command parameters are written into Git metadata.
    """
    value = {"domain": "vib-operation-v1", "repository": state["prefix"],
             "initial_sha": state["ref"], "manifest": state["manifest"],
             "product_sha": state["product_sha"], "issue": issue,
             "intent": intended, "request": request}
    return hashlib.sha256(install.render(value).encode("utf-8")).hexdigest()


class HandoffDeferred(ValueError):
    """Definitive, scoped conflict after bounded execution; no success claim."""
    def __init__(self, operation_id, initial_sha, observed_sha):
        self.operation_id = operation_id
        self.initial_sha = initial_sha
        self.observed_sha = observed_sha
        super().__init__("Contention retry budget exhausted; no unconfirmed write replayed"
                         f"; operation {operation_id}; initial {initial_sha}; observed {observed_sha}")


def recover_save(api, target, state, plan, issue, *, attempts=4, rounds=1, request=None,
                 on_recovery_ticket=None, on_pending_intent=None, _source_cache=None):
    """Replan only a proved unrelated, definitive conflict; never replay a PATCH."""
    if type(attempts) is not int or not 1 <= attempts <= 4:
        raise ValueError("Contention attempts must be between 1 and 4")
    if type(rounds) is not int or not 1 <= rounds <= 2:
        raise ValueError("Contention rounds must be between 1 and 2")
    issue = issue_number(issue)
    ledger, handoff = plan(state)
    check_issue_delta(state, ledger, handoff, issue)
    if handoff["schema_version"] != 2 or (ledger == state["ledger"] and handoff == state["handoff"]):
        # An idempotent inspection/claim is not a new pending mutation.
        return save(api, state, ledger, handoff, True, issue=issue)
    new_issue = issue_view(state["ledger"], state["handoff"], issue)[0] is None
    intended = planned_issue_view(ledger, handoff, issue, new_issue)
    initial_sha = state["ref"]
    operation_id = operation_identity(state, issue, intended, request)
    if on_pending_intent is not None:
        on_pending_intent({"schema_version": 1, "repository": state["prefix"],
                           "issue": issue, "initial_sha": initial_sha,
                           "operation_id": operation_id})
    budget = attempts * rounds
    source_cache = {} if _source_cache is None else _source_cache
    history_cache = {}
    for attempt in range(budget):
        try:
            result = save(api, state, ledger, handoff, True, issue=issue, operation_id=operation_id,
                          on_recovery_ticket=on_recovery_ticket)
            if attempt:
                result["contention_retries"] = attempt
            return result
        except (HandoffStale, HandoffRejected) as error:
            # GitHub 422 may also mean validation failure or spam. Require
            # observed ref movement, a linear chain and unchanged issue scope.
            # Even the final rejection must be classified against exact history.
            # Never call an unclassified 422 "contention"; an identical candidate
            # might have been published by a competing invocation.
            install.time.sleep(random.uniform(1, min(8, 2 ** (attempt + 1))))
            try:
                fresh = load(api, target, _source_cache=source_cache)
                confirmed = retry_scope(api, state, fresh, issue, error, _history_cache=history_cache)
            except install.ApiError as read_error:
                if isinstance(error, HandoffRejected) and read_error is not error:
                    raise HandoffUnconfirmed(error.candidate_sha, read_error.retry_after) from None
                raise
            except (install.MalformedResponse, AttributeError, KeyError, TypeError, OSError):
                # After an attempted ref write, malformed or interrupted
                # recovery reads must retain the exact candidate identity.
                if isinstance(error, HandoffRejected):
                    raise HandoffUnconfirmed(error.candidate_sha) from None
                raise

            if confirmed is not None:
                if not isinstance(error, HandoffRejected) or error.operation_id != operation_id:
                    raise HandoffUnconfirmed(confirmed)
                return {"status":"saved", "installed_sha":confirmed,
                        "observed_sha":fresh["ref"], "recovered_response":True,
                        "contention_retries":attempt, "operation_id":operation_id}
            if attempt + 1 == budget:
                raise HandoffDeferred(operation_id, initial_sha, fresh["ref"]) from error
            ledger, handoff = plan(fresh)
            check_issue_delta(fresh, ledger, handoff, issue)
            if (handoff["schema_version"] != 2 or
                    planned_issue_view(ledger, handoff, issue, new_issue) != intended):
                raise ValueError("Replanned issue intent changed; inspect before retrying")
            state = fresh


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--target", required=True)
    p.add_argument("--expected-sha")
    p.add_argument("--recovery-dir", help="Optional existing durable host directory for parallel publication tickets")
    sub = p.add_subparsers(dest="command", required=True)
    status = sub.add_parser("inspect")
    status.add_argument("--issue", type=int)
    status.add_argument("--recovery-plan", action="store_true", help="Read-only next step and exact evidence reuse advisory")
    recovery = sub.add_parser("inspect-operation", help="Read-only confirmation from a retained recovery ticket")
    ticket_input = recovery.add_mutually_exclusive_group(required=True)
    ticket_input.add_argument("--ticket-json")
    ticket_input.add_argument("--ticket-file")
    pending = sub.add_parser("inspect-pending", help="Read-only inventory of retained operation tickets")
    pending.add_argument("--intent-file", required=True)
    c = sub.add_parser("claim")
    c.add_argument("issue", type=int)
    c.add_argument("--acceptance", action="append", default=[])
    c.add_argument("--note", required=True)
    c.add_argument("--owner-approved", action="store_true")
    c.add_argument("--recovery-policy", help="Exact owner-reviewed recovery-only claim JSON; no automatic retry")
    c.add_argument("--parallel", action="store_true", help="Owner-approved opt-in to parallel handoffs when claiming a new active issue")
    c.add_argument("--rework-staged", action="store_true", help="Owner-approved rework of a staged issue with a closed unmerged PR")
    c.add_argument("--resume-prior-line", action="store_true", help="Resume an eligible unresolved historical checkpoint without renumbering")
    a = sub.add_parser("advance")
    a.add_argument("--note", required=True)
    a.add_argument("--issue", type=int, help="Assert the intended active issue before advancing")
    a.add_argument("--fix")
    a.add_argument("--candidate")
    a.add_argument("--pr", type=int)
    a.add_argument("--evidence", action="append", default=[])
    a.add_argument("--rework", action="store_true")
    a.add_argument("--refresh", action="store_true", help="Keep original fix and checkpoint; archive stale evidence and revalidate current PR")
    a.add_argument("--return-to-head", action="store_true")
    f = sub.add_parser("finish")
    f.add_argument("disposition", choices=["blocked", "deferred", "staged", "integrated"])
    f.add_argument("--decision", required=True)
    f.add_argument("--issue", type=int, help="Assert the intended active issue before finishing")
    f.add_argument("--owner-approved", action="store_true")
    e = sub.add_parser("finish-engineering", help="Record engineering completion without production integration")
    e.add_argument("--issue", type=int)
    e.add_argument("--decision", required=True)
    e.add_argument("--policy", required=True, help="Owner-reviewed engineering completion policy JSON")
    e.add_argument("--owner-approved", action="store_true")
    i = sub.add_parser("reconcile")
    i.add_argument("issue", type=int)
    i.add_argument("--decision", required=True)
    i.add_argument("--owner-approved", action="store_true")
    for command in (f, i):
        command.add_argument("--policy", help="Owner-reviewed Standard post-merge policy JSON (required for integration)")
    cl = sub.add_parser("issue-closure", help="Prepare or complete one owner-reviewed issue closure")
    cl.add_argument("issue", type=int)
    cl.add_argument("--stage", choices=("prepare", "complete", "cancel"), required=True)
    cl.add_argument("--policy", required=True)
    cl.add_argument("--decision", help="Required owner cancellation decision; attest no concurrent closure execution")
    cl.add_argument("--recover-execution", help="Exact execution ID; owner must first stop and reconcile the executor")
    cl.add_argument("--owner-approved", action="store_true")
    for command in (c, a, f, i, e, cl):
        command.add_argument("--apply", action="store_true")
    args = p.parse_args()
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    api = install.GitHub(token)
    try:
        source_cache = {}
        state = load(api, args.target, args.expected_sha, _source_cache=source_cache)
        if args.command == "inspect":
            result = (recovery_plan(api, state, args.issue) if args.recovery_plan
                      else inspect(api, state, args.issue))
        elif args.command == "issue-closure":
            from pathlib import Path
            if not args.owner_approved or (args.apply and (not token or not args.expected_sha)):
                raise ValueError("Closure requires owner approval; apply also requires credential and exact lease")
            policy = checkpoint.parse_json(Path(args.policy).read_text(encoding="utf-8"))
            if args.stage != "cancel" and args.recover_execution is not None:
                raise ValueError("Execution recovery is only valid with --stage cancel")
            if args.stage == "cancel":
                ledger, handoff = cancel_closure_plan(api, state, args.issue, policy, args.decision,
                    owner_approved=True, recovery_execution=args.recover_execution)
                result = save_closure(api, state, ledger, handoff, args.issue, apply=args.apply, owner_approved=True)
            elif args.stage == "prepare":
                if args.decision is not None:
                    raise ValueError("Cancellation decision is only valid with --stage cancel")
                ledger, handoff = closure_plan(api, state, args.issue, policy, "pending", owner_approved=True)
                result = save_closure(api, state, ledger, handoff, args.issue, apply=args.apply, owner_approved=True)
            else:
                if args.decision is not None:
                    raise ValueError("Cancellation decision is only valid with --stage cancel")
                result = complete_closure(api, state, args.issue, policy, owner_approved=True, apply=args.apply)
        elif args.command == "inspect-operation":
            from pathlib import Path
            raw = (Path(args.ticket_file).read_text(encoding="utf-8")
                   if args.ticket_file is not None else args.ticket_json)
            result = inspect_operation(api, state, checkpoint.parse_json(raw))
        elif args.command == "inspect-pending":
            result = inspect_pending(api, state, args.intent_file)
        else:
            if args.apply and (not token or not args.expected_sha):
                raise ValueError("Apply requires a credential and exact expected installed SHA")
            if args.command in ("claim", "finish", "reconcile", "finish-engineering") and not args.owner_approved:
                raise ValueError("Explicit owner approval is required")
            if args.command in ("advance", "finish", "finish-engineering"):
                scope = select_active(state["handoff"], args.issue)["issue"]
            else:
                scope = args.issue
            from pathlib import Path
            policy = (checkpoint.parse_json(Path(args.policy).read_text(encoding="utf-8"))
                      if args.command in ("finish", "reconcile", "finish-engineering") and args.policy else None)
            if args.command == "claim" and args.recovery_policy is not None:
                if not args.recovery_policy.strip():
                    raise ValueError("Recovery-only claim policy path must not be empty")
                policy = checkpoint.parse_json(Path(args.recovery_policy).read_text(encoding="utf-8"))
                if not isinstance(policy, dict):
                    raise ValueError("Recovery-only claim policy must be a JSON object")
            def plan(current):
                if args.command == "claim":
                    return claim(api, current, args.issue, args.acceptance, args.note,
                        resume_prior_line=args.resume_prior_line, parallel=args.parallel,
                        rework_staged=args.rework_staged, recovery_policy=policy,
                        recovery_approved=args.owner_approved)
                if args.command == "advance":
                    return advance(api, current, args.note, fix=args.fix, candidate=args.candidate,
                        pr=args.pr, evidence=args.evidence, rework=args.rework,
                        return_to_head=args.return_to_head, refresh=args.refresh, issue=scope)
                if args.command == "finish":
                    return finish(api, current, args.disposition, args.decision, policy=policy, issue=scope,
                                  deferral_approved=args.owner_approved)
                if args.command == "finish-engineering":
                    return finish_engineering(api, current, args.decision, policy=policy,
                                              owner_approved=args.owner_approved, issue=scope)
                return reconcile(api, current, args.issue, args.decision, policy=policy)
            # Exact owner post-merge policy pins must not be silently rewritten.
            bounded_deferral = (args.command == "finish"
                                and args.decision.startswith(DEFERRAL_DECISION))
            if args.apply and policy is None and args.command != "reconcile" and not bounded_deferral and not (
                    args.command == "finish" and args.disposition == "integrated"):
                # Preserve the CLI interface. A second bounded round continues
                # only the same verified intent in this execution.
                request = {k: v for k, v in vars(args).items()
                           if k not in ("target", "expected_sha", "apply", "recovery_dir")}
                def emit_ticket(ticket):
                    if args.recovery_dir is not None:
                        persist_recovery_ticket(args.recovery_dir, ticket)
                    print("VIB-RECOVERY " + json.dumps(ticket, sort_keys=True), file=sys.stderr, flush=True)
                def emit_pending(intent):
                    persist_pending_intent(args.recovery_dir, intent)
                result = recover_save(api, args.target, state, plan, scope, rounds=2, request=request,
                                      on_recovery_ticket=emit_ticket,
                                      on_pending_intent=emit_pending if args.recovery_dir is not None else None,
                                      _source_cache=source_cache)
            else:
                ledger, handoff = plan(state)
                if args.command == "finish-engineering":
                    result = save(api, state, ledger, handoff, args.apply, issue=scope,
                                  engineering_approved=args.owner_approved)
                else:
                    result = save(api, state, ledger, handoff, args.apply, issue=scope, policy=policy,
                                  deferral_approved=bounded_deferral and args.owner_approved,
                                  recovery_approved=args.command == "claim" and args.owner_approved,
                                  **({"incident_approved":args.owner_approved} if args.command=="finish"
                                     and isinstance(policy,dict) and policy.get("outcome")=="code_stack_1_mixed_evidence_v1" else {}))
        print(install.render(result), end="")
    except (ValueError, KeyError, TypeError, OSError, install.ApiError) as exc:
        install.cli_error(p, "VIB session stopped", exc)

if __name__ == "__main__":
    main()
