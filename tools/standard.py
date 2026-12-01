"""Read-only advisory GitHub evidence validator; not a merge-enforcement gate."""
import argparse
import os
from pathlib import Path
from tools import checkpoint, gate, install, session

KEYS = gate.POLICY_KEYS - {"publisher_app_id"}
TEST_KEYS = {"run", "attempt", "workflow_id", "job_name", "steps"}

def validate_policy(policy):
    return _validate_policy(policy)

def _validate_policy(policy, *, review_only=False):
    if not isinstance(policy, dict) or set(policy) != KEYS or type(policy["schema_version"]) is not int or policy["schema_version"] != 1:
        raise ValueError("Invalid standard policy")
    install.repo_path(policy["repository"])
    session.text(policy["product_branch"], "product branch")
    for key in ("repository_id", "pull_request"):
        gate.positive(policy[key], key)
    for key in ("source_sha", "installed_sha", "head_sha", "base_sha", "merge_sha"):
        install.require(install.SHA, policy[key], key)
    seen = set()
    for row in gate.nonempty_list(policy["issues"], "owner-approved scope"):
        if not isinstance(row, dict) or set(row) != gate.ISSUE_KEYS:
            raise ValueError("Invalid issue scope")
        n = gate.positive(row["issue"], "issue")
        if n in seen:
            raise ValueError("Duplicate issue")
        seen.add(n)
        install.require(checkpoint.VERSION, row["version"], "issue version")
        install.require(install.SHA, row["fix_sha"], "fix SHA")
        for c in gate.nonempty_list(row["criteria"], "criteria"):
            if not isinstance(c, dict) or set(c) != {"text", "checks"}:
                raise ValueError("Invalid criterion")
            session.text(c["text"], "criterion")
            checks = c["checks"] if review_only else gate.nonempty_list(c["checks"], "checks")
            if not isinstance(checks,list):
                raise ValueError("Invalid checks")
            for t in checks:
                if not isinstance(t, dict) or set(t) != TEST_KEYS:
                    raise ValueError("Invalid standard check")
                for k in ("run", "attempt", "workflow_id"):
                    gate.positive(t[k], k)
                session.text(t["job_name"], "job name")
                steps = gate.nonempty_list(t["steps"], "steps")
                if any(not isinstance(s, str) or not s.strip() for s in steps) or len(steps) != len(set(steps)):
                    raise ValueError("Invalid steps")

def check_pr_run(item, policy, run, attempt, *, api=None, prefix=None):
    """Bind exact run metadata to the preview revision or an identical Git tree."""
    item = install.response_object(item, "workflow run")
    if (not install.same_id(item.get("id"), run) or not install.same_id(item.get("run_attempt"), attempt)
            or not install.same_id(install.response_object(item.get("repository"), "run repository").get("id"), policy["repository_id"])
            or item.get("event") != "pull_request"
            or item.get("head_sha") not in (policy["head_sha"], policy["merge_sha"])
            or item.get("status") != "completed" or item.get("conclusion") != "success"):
        raise ValueError("Run is stale, unsuccessful or unrelated")
    prs = install.response_rows(item.get("pull_requests", []), "run PR associations")
    if ((prs or item["head_sha"] != policy["merge_sha"])
            and not any(install.same_id(p.get("number"), policy["pull_request"])
                        and install.response_object(p.get("head"), "run PR head").get("sha") == policy["head_sha"]
                        and install.response_object(p.get("base"), "run PR base").get("sha") == policy["base_sha"] for p in prs)):
        raise ValueError("Run PR association does not match current head and base")
    if item["head_sha"] != policy["merge_sha"]:
        if api is None or not isinstance(prefix, str) or not prefix:
            raise ValueError("Exact run/preview tree evidence requires repository access")
        # GitHub can report the branch head for pull_request runs. It is not
        # interchangeable with a merge preview unless the full trees match.
        # Exact checkout and required workflow steps still need owner review.
        def tree_at(sha):
            sha = install.require(install.SHA, sha, "run/preview commit")
            commit = install.response_object(api.request("GET", prefix + "/git/commits/" + sha),
                                             "run/preview commit")
            if commit.get("sha") != sha:
                raise ValueError("Run/preview commit identity mismatch")
            tree = install.response_object(commit.get("tree"), "run/preview tree")
            return install.require(install.SHA, tree.get("sha"), "run/preview tree")
        if tree_at(item["head_sha"]) != tree_at(policy["merge_sha"]):
            raise ValueError("Run head tree differs from exact merge preview; head-only metadata cannot qualify a different tree. Require an exact-preview run or an independently reviewed updated head/base with identical trees; rerunning an unchanged head-only PR is insufficient")

def check_test(api, prefix, policy, evidence, test, *, post_merge=False):
    run, attempt = test["run"], test["attempt"]
    url = f"https://github.com/{policy['repository']}/actions/runs/{run}/attempts/{attempt}"
    if url.lower() not in {link.lower() for link in evidence}:
        raise ValueError("Run is not in staged evidence")
    root = prefix + "/actions/runs/" + str(run)
    for item in (api.request("GET", root), api.request("GET", root + "/attempts/" + str(attempt))):
        item = install.response_object(item, "workflow run")
        if (not install.same_id(item.get("id"), run) or not install.same_id(item.get("run_attempt"), attempt)
                or not install.same_id(install.response_object(item.get("repository"), "run repository").get("id"), policy["repository_id"])
                or not install.same_id(item.get("workflow_id"), test["workflow_id"])
                or (not post_merge and (item.get("event") != "pull_request"
                    or item.get("head_sha") not in (policy["head_sha"], policy["merge_sha"])))
                or (post_merge and (item.get("event") not in ("push", "workflow_dispatch")
                    or item.get("head_sha") != policy["merge_sha"]
                    or item.get("head_branch") != policy["product_branch"]
                    or not install.same_id(install.response_object(item.get("head_repository"), "run head repository").get("id"), policy["repository_id"])))
                or item.get("status") != "completed" or item.get("conclusion") != "success"):
            raise ValueError("Run is stale, unsuccessful or unrelated")
        if not post_merge:
            check_pr_run(item, policy, run, attempt, api=api, prefix=prefix)
    jobs = gate.exact_collection(api, root + "/attempts/" + str(attempt) + "/jobs?per_page=100", "jobs")
    matches = [j for j in jobs if j.get("name") == test["job_name"]]
    if len(matches) != 1 or matches[0].get("status") != "completed" or matches[0].get("conclusion") != "success":
        raise ValueError("Required job missing or unsuccessful")
    job = matches[0]
    if post_merge and (not install.same_id(job.get("run_id"), run) or not install.same_id(job.get("run_attempt"), attempt)
            or job.get("head_sha") != policy["merge_sha"]):
        raise ValueError("Post-merge job identity mismatch")
    for step in test["steps"]:
        matches = [s for s in install.response_rows(job.get("steps", []), "job steps") if s.get("name") == step]
        if len(matches) != 1 or matches[0].get("status") != "completed" or matches[0].get("conclusion") != "success":
            raise ValueError("Required step missing or unsuccessful")
    if post_merge:
        latest = install.response_object(api.request("GET", root), "latest run")
        if not install.same_id(latest.get("id"), run) or not install.same_id(latest.get("run_attempt"), attempt) or latest.get("status") != "completed" or latest.get("conclusion") != "success":
            raise ValueError("Post-merge run changed during review")
    return {"run": run, "attempt": attempt, "job_id": gate.positive(job["id"], "job ID"),
            "url": url, "checkout_review_required": True}


ACTIVE_HEAD_RECOVERY = "active_head_recovery"


def verify_active_head_recovery(api, state, active, pr, policy):
    """Verify a fresh preview for an already merged active Head, retaining old pins."""
    if (set(policy) != {"schema_version", "outcome", "head_digest", "premerge", "review"}
            or type(policy["schema_version"]) is not int or policy["schema_version"] != 1
            or state["handoff"]["schema_version"] != 1):
        raise ValueError("Invalid active Head recovery policy")
    original = session.select_active(state["handoff"], active["issue"])
    if (original["phase"] != "Head" or not original["evidence"]
            or session.closure_digest(original) != policy["head_digest"]
            or {k:v for k,v in original.items() if k != "evidence"} !=
               {k:v for k,v in active.items() if k != "evidence"}
            or not set(original["evidence"]).issubset(active["evidence"])):
        raise ValueError("Active Head recovery requires the exact original Head")
    review = policy["review"]
    validate_policy(review)
    old_base = install.require(install.SHA, original.get("integration_base_sha"), "original base")
    old_preview = install.require(install.SHA, original.get("integration_merge_sha"), "original preview")
    if (review["base_sha"] == old_base or review["head_sha"] != original["candidate_sha"]
            or review["pull_request"] != original["pull_request"]):
        raise ValueError("Active Head recovery requires a changed base and unchanged candidate/PR")
    pre = policy["premerge"]
    if not isinstance(pre, dict) or set(pre) != {"merge_sha", "evidence"}:
        raise ValueError("Invalid active Head recovery premerge evidence")
    preview = install.require(install.SHA, pre["merge_sha"], "recovery preview")
    fresh = session.evidence_links(state["ledger"]["repository"], pre["evidence"])
    if not fresh or preview == old_preview:
        raise ValueError("Active Head recovery requires fresh preview evidence")
    prefix = state["prefix"]
    repo_id = state["manifest"]["target_repository_id"]
    old = install.response_object(api.request("GET", prefix + "/git/commits/" + old_preview),
                                  "original integration preview")
    if (old.get("sha") != old_preview or
            [p.get("sha") for p in install.response_rows(old.get("parents"), "original preview parents")]
            != [old_base, original["candidate_sha"]]):
        raise ValueError("Original integration preview differs")
    candidate = {**original, "integration_base_sha": review["base_sha"],
                 "integration_merge_sha": preview, "evidence": fresh}
    invalidated = session.invalidated_archive_runs(state, candidate)
    invalidated.update(session.evidence_run(state["ledger"]["repository"], link)[0]
                       for link in original["evidence"])
    preview_policy = {"repository_id": repo_id, "pull_request": original["pull_request"],
                      "head_sha": original["candidate_sha"], "base_sha": review["base_sha"],
                      "merge_sha": preview}
    def check_fresh():
        for link in fresh:
            run, attempt = session.evidence_run(state["ledger"]["repository"], link)
            if run in invalidated:
                raise ValueError("Active Head recovery cannot reuse stale run evidence")
            root = prefix + "/actions/runs/" + str(run)
            for suffix in ("", "/attempts/" + str(attempt)):
                item = install.response_object(api.request("GET", root + suffix), "recovery preview run")
                check_pr_run(item, preview_policy, run, attempt, api=api, prefix=prefix)
                if not install.response_rows(item.get("pull_requests", []), "recovery PR associations"):
                    raise ValueError("Active Head recovery requires exact PR association")
        for link in fresh:
            run, attempt = session.evidence_run(state["ledger"]["repository"], link)
            item = install.response_object(api.request("GET", prefix + "/actions/runs/" + str(run)),
                                           "latest recovery preview run")
            check_pr_run(item, preview_policy, run, attempt, api=api, prefix=prefix)
            if not install.response_rows(item.get("pull_requests", []), "recovery PR associations"):
                raise ValueError("Active Head recovery requires exact PR association")
    def read_merged():
        item = session.get_pr(api, state, original)
        if (item.get("state") != "closed" or item.get("merged") is not True
                or item.get("merge_commit_sha") != review["merge_sha"]
                or not install.same_id((item["head"].get("repo") or {}).get("id"), repo_id)):
            raise ValueError("Active Head recovery requires exact merged PR identity")
        return item
    if pr != read_merged():
        raise ValueError("Merged PR changed before recovery review")
    check_fresh()
    merged, post = verify_integration(api, state, candidate, pr, review)
    check_fresh()
    read_merged()
    branch = state["manifest"]["product_branch"]
    current = install.require(install.SHA, install.read_ref(api, prefix, branch), "current product revision")
    gate.check_ancestry(api, prefix, merged, current)
    if (install.read_ref(api, prefix, branch) != current
            or install.read_ref(api, prefix, install.BRANCH) != state["ref"]):
        raise ValueError("Product or installed revision changed during active Head recovery")
    return merged, list(dict.fromkeys(fresh + post))


def verify_integration(api, state, active, pr, policy):
    if isinstance(policy,dict) and policy.get("outcome")==CODE_STACK_RECOVERY:
        return verify_incident_recovery(api,state,active,pr,policy)
    return _verify_integration(api,state,active,pr,policy)

# Incident-scoped compatibility profile. This does not change ordinary Standard v1.
CODE_STACK_RECOVERY = "code_stack_1_mixed_evidence_v1"
INCIDENT_REPOSITORY = "vixttha/Code-Stack"
INCIDENT_ID = 1478643543
INCIDENT_OLD = "35fbde94148d445d218bb7d10ba915501bef1fd0"
INCIDENT_SOURCE = "c8d14165a832ea21085338a15aa4950b16f850c9"
INCIDENT_MERGE = "da61fb92b41f024481b739709757954bdd56ded1"
INCIDENT_BASE = "802e352157a7e5a25a70f69fca265efbe5dae76d"
INCIDENT_HEAD = "86cafad017cf54ef8ef8bf7b4da3b94d62928269"
INCIDENT_PREVIEW = "fd78bd10f1bb1b2c94f01f9d5b443386e6057d65"
INCIDENT_TREE = "0eba85cd4f567db29403946ecfedd607703f84d3"
INCIDENT_CRITERIA = ["AC-01 — All three historical branches remain unchanged.","AC-02 — Original license grants and evidence remain preserved.","AC-03 — Existing v0.0.3 engine behavior passes applicable regression tests.","AC-04 — Historical evidence remains distinct from new verification.","AC-05 — Installation identity and source revision are recoverable.","AC-06 — Technology records have identifiable canonical authority.","AC-07 — Owner decisions remain distinct from generated recommendations.","AC-08 — Project state is isolated from reusable template source.","AC-09 — No mandatory external engineering tool is introduced.","AC-10 — Stack has a discoverable functional specialist identity.","AC-11 — Permitted operations and owner-reserved decisions are explicit.","AC-12 — A new session can locate its instructions and durable project context.","AC-13 — The five sequential development responsibilities are preserved.","AC-14 — Technology recommendations cannot authorize implementation.","AC-15 — The primary skill follows the Agent Skills format.","AC-16 — Skill instructions resolve the correct installation and revision.","AC-17 — Unavailable capabilities produce an explicit limitation.","AC-18 — No mandatory CLI, MCP server or host-specific dependency is introduced.","AC-19 — Provenistem package identity and catalog state are verified.","AC-20 — VIB baseline and checkpoint assignment are correctly reconciled.","AC-21 — Applicable free public-runner checks pass.","AC-22 — Candidate, tests and evidence are revision-bound.","AC-23 — Owner authorization precedes integration.","AC-24 — Actual production state is verified before closure."]
INCIDENT_TYPES = ["repository","repository","automated","contract","contract","contract","contract","automated","contract","contract","contract","contract","native_tool","contract","automated","contract","contract","contract","native_tool","native_tool","automated","repository","owner_review","repository"]
# The source-reviewed matrix separates actual regression assertions from other evidence.
INCIDENT_AUTOMATED = frozenset((2,3,5,7,8,10,11,12,13,15,21,22,24))
INCIDENT_MATRIX_SHA256 = "95bf4cbdb2934d00e0c08ad14dcd8bfb41dc4ac4d510cba8ba63e6f7ddf446cf"
INCIDENT_LOG_DIGESTS = {142346746349:"370b396599bf46ce31cc2a60c22b46a353823050bb46b0b6b1f2072fdc74eb91",142346746752:"6a7844a25d8e8ba818dc952e9b2f4e7d8368f10178c6d7362cb16fc461c1272c"}
INCIDENT_PACKAGE_PATHS = frozenset(("tools/standard.py","tools/session.py","tools/lifecycle.py","STANDARD.md","LIFECYCLE.md","WORKFLOW.md"))

def incident_required_checks(number):
    if number not in INCIDENT_AUTOMATED:
        return []
    steps = (INCIDENT_STEPS if number in (21,24) else
             [INCIDENT_STEPS[0]] if number == 22 else [INCIDENT_STEPS[1]])
    return [{"run":INCIDENT_POST,"attempt":1,"workflow_id":INCIDENT_WORKFLOW,
             "job_name":name,"steps":list(steps)} for name in INCIDENT_JOBS]
INCIDENT_POST = 46561146915
INCIDENT_PRE = 46560590856
INCIDENT_WORKFLOW = 436431169
INCIDENT_JOBS = {"regression (ubuntu-latest)":142346746349,
                 "regression (windows-latest)":142346746752}
INCIDENT_STEPS = ["Exact checkout","Historical regression and foundation structural checks","Unchanged checkout"]
INCIDENT_ARCHIVES = {"v0.0.1":"1d9c7142599193c43f70769e0f8388761c7d1bd5",
                     "v0.0.2":"0d291a47f5ab8f6ea3f9b64aecc82aa3617be052",
                     "v0.0.3":"61a894a2fe8157a2a23c4e2ea2ecf850a9e700de"}
# Distinct native-tool evidence: workflow revision, branch, workflow ID, job and actual step.
INCIDENT_NATIVE = (
 (46556330287,"0156ac5637324336456956b825e34ed8a39e2905","verify/provenistem-catalog-a7b0c139",436408518,"catalog","Native catalog and dossier validation"),
 (46559647173,"44e57bdec93507edbe279ef338c082ecf62a17be","verify/vib-baseline-179a067f",436427508,"inspect","Native read-only VIB inspection"),
 (46559790792,"c78ee0d22469370fcf5996c110a24b3e25b186d2","verify/vib-claim-1",436428515,"claim","Native readback"),
 (46560804650,"0a321ef37e76e3247eca8067efdf18976fc47df7","verify/vib-validate-audit-head-1",436434233,"review","Readback Head"),
)

def incident_state(api, state, active=None):
    """Read the original exact adopter state; never accept a different incident."""
    manifest = state["manifest"]
    if (manifest["target_repository"] != INCIDENT_REPOSITORY
            or manifest["target_repository_id"] != INCIDENT_ID
            or manifest["product_branch"] != "main" or manifest["enforcement"] != "disabled"
            or state["product_sha"] != INCIDENT_MERGE
            or state["handoff"]["schema_version"] != 1
            or session.pending_closure(state["handoff"]) is not None
            or state["prefix"] != install.repo_path(INCIDENT_REPOSITORY)):
        raise ValueError("Incident recovery target differs")
    original_ledger = checkpoint.parse_json(install.read_text(api,state["prefix"],session.LEDGER,INCIDENT_OLD))
    original_handoff = checkpoint.parse_json(install.read_text(api,state["prefix"],session.HANDOFF,INCIDENT_OLD))
    original_manifest = checkpoint.parse_json(install.read_text(api,state["prefix"],"vib-install.json",INCIDENT_OLD))
    if (state["ledger"] != original_ledger or state["handoff"] != original_handoff
            or {k:v for k,v in manifest.items() if k not in ("source_sha","package_files_sha256")}
            != {k:v for k,v in original_manifest.items() if k not in ("source_sha","package_files_sha256")}):
        raise ValueError("Incident original ledger, handoff or manifest changed")
    head = session.select_active(state["handoff"],1)
    if (head["phase"] != "Head" or head["version"] != "v0.0.3.1"
            or head["fix_sha"] != INCIDENT_HEAD or head["candidate_sha"] != INCIDENT_HEAD
            or head["pull_request"] != 2 or head.get("integration_base_sha") != INCIDENT_BASE
            or head.get("integration_merge_sha") != INCIDENT_PREVIEW
            or head["evidence"] != [f"https://github.com/{INCIDENT_REPOSITORY}/actions/runs/{INCIDENT_PRE}/attempts/1"]
            or len(state["ledger"]["issues"]) != 1
            or state["ledger"]["issues"][0]["state"] != "in_progress"
            or state["ledger"]["issues"][0]["acceptance"] != INCIDENT_CRITERIA):
        raise ValueError("Incident original Head differs")
    if active is not None and ({k:v for k,v in active.items() if k!="evidence"} !=
            {k:v for k,v in head.items() if k!="evidence"} or not set(head["evidence"]).issubset(active["evidence"])):
        raise ValueError("Incident proposed Head differs")
    session.require_unheld_scope(state,[1])
    if (install.read_ref(api,state["prefix"],"main") != INCIDENT_MERGE
            or install.read_ref(api,state["prefix"],install.BRANCH) != state["ref"]):
        raise ValueError("Incident target refs changed")
    pr = session.get_pr(api,state,head)
    if (pr.get("state")!="closed" or pr.get("merged") is not True
            or pr.get("merge_commit_sha")!=INCIDENT_MERGE
            or not install.same_id((pr["head"].get("repo") or {}).get("id"),INCIDENT_ID)):
        raise ValueError("Incident exact merged PR required")
    return head, pr

def incident_approval(policy):
    """Cooperative explicit owner review; not a cryptographic identity assertion."""
    import time
    approval = policy.get("approval")
    if (not isinstance(approval,dict) or set(approval)!={"policy_sha256","owner_decision","approved_at","expires_at"}
            or approval["policy_sha256"]!=session.closure_digest({k:v for k,v in policy.items() if k!="approval"})):
        raise ValueError("Incident exact policy approval required")
    session.text(approval["owner_decision"],"owner decision")
    a,b=approval["approved_at"],approval["expires_at"]
    if type(a) is not int or type(b) is not int or not 0<b-a<=86400 or not a<=time.time()<b:
        raise ValueError("Incident approval expired or invalid")
    return approval["owner_decision"]

def incident_matrix(api, prefix, policy):
    # Review is bound to the specific existing criterion-by-criterion issue receipt.
    comment = install.response_object(api.request("GET",prefix+"/issues/comments/7298730475"),"criterion evidence receipt")
    body = comment.get("body")
    if (not install.same_id(comment.get("id"),7298730475)
            or comment.get("issue_url") != "https://api.github.com"+prefix+"/issues/1"
            or not isinstance(body,str) or policy["matrix_sha256"]!=INCIDENT_MATRIX_SHA256
            or session.closure_digest(body)!=INCIDENT_MATRIX_SHA256):
        raise ValueError("Incident evidence receipt changed")
    rows=[line for line in body.splitlines() if line.startswith("| AC-")]
    if len(rows)!=24:
        raise ValueError("Incident evidence matrix incomplete")
    records=policy["review_records"]
    if not isinstance(records,list) or len(records)!=24:
        raise ValueError("Incident criterion reviews incomplete")
    for n,(record,kind,line) in enumerate(zip(records,INCIDENT_TYPES,rows),1):
        if (not isinstance(record,dict) or set(record)!={"criterion","kind","receipt_row"}
                or record["criterion"]!=INCIDENT_CRITERIA[n-1] or record["kind"]!=kind
                or not line.startswith(f"| AC-{n:02d} |") or record["receipt_row"]!=line):
            raise ValueError("Incident criterion review differs from source receipt")
    for branch,sha in INCIDENT_ARCHIVES.items():
        if install.read_ref(api,prefix,branch)!=sha:
            raise ValueError("Incident historical archive ref changed")
    # Recheck the native tool runs in their own identity space, never as main CI.
    for run,sha,branch,wf,job,step in INCIDENT_NATIVE:
        native={"repository":INCIDENT_REPOSITORY,"repository_id":INCIDENT_ID,
                "merge_sha":sha,"product_branch":branch}
        link=f"https://github.com/{INCIDENT_REPOSITORY}/actions/runs/{run}/attempts/1"
        check_test(api,prefix,native,[link],{"run":run,"attempt":1,"workflow_id":wf,
                   "job_name":job,"steps":[step]},post_merge=True)

def incident_premerge(api,prefix,policy):
    # The original Head contains this exact previously verified run. Missing
    # association is tolerated ONLY for this archived incident, with explicit
    # owner-reviewed checkout log provenance and identical pinned trees.
    pre=policy["premerge"]
    if (not isinstance(pre,dict) or set(pre)!={"run","attempt","preview_sha","jobs"}
            or pre["run"]!=INCIDENT_PRE or pre["attempt"]!=1 or pre["preview_sha"]!=INCIDENT_PREVIEW
            or not isinstance(pre["jobs"],list) or len(pre["jobs"])!=2):
        raise ValueError("Incident original premerge receipt required")
    reviewed={}
    for item in pre["jobs"]:
        if (not isinstance(item,dict) or set(item)!={"job_id","checkout_sha","log_sha256"}
                or type(item["job_id"]) is not int or item["job_id"] in reviewed
                or item["checkout_sha"]!=INCIDENT_PREVIEW
                or item["log_sha256"]!=INCIDENT_LOG_DIGESTS.get(item["job_id"])):
            raise ValueError("Incident reviewed checkout log provenance required")
        reviewed[item["job_id"]]=item
    if set(reviewed)!=set(INCIDENT_JOBS.values()):
        raise ValueError("Incident original premerge job identities differ")
    for sha in (INCIDENT_HEAD,INCIDENT_PREVIEW):
        c=install.response_object(api.request("GET",prefix+"/git/commits/"+sha),"incident premerge commit")
        if c.get("sha")!=sha or c.get("tree",{}).get("sha")!=INCIDENT_TREE:
            raise ValueError("Incident original head/preview tree differs")
        if sha==INCIDENT_PREVIEW and [p.get("sha") for p in c.get("parents",[])]!=[INCIDENT_BASE,INCIDENT_HEAD]:
            raise ValueError("Incident preview parents differ")
    root=prefix+"/actions/runs/"+str(INCIDENT_PRE)
    binding={"repository_id":INCIDENT_ID,"pull_request":2,"head_sha":INCIDENT_HEAD,
             "base_sha":INCIDENT_BASE,"merge_sha":INCIDENT_PREVIEW}
    def run_identity(item):
        if (not install.same_id(item.get("id"),INCIDENT_PRE)
                or not install.same_id(item.get("run_attempt"),1)
                or not install.same_id(item.get("repository",{}).get("id"),INCIDENT_ID)
                or not install.same_id(item.get("head_repository",{}).get("id"),INCIDENT_ID)
                or not install.same_id(item.get("workflow_id"),INCIDENT_WORKFLOW)
                or item.get("event")!="pull_request" or item.get("head_branch")!="development/v0.0.3.1"
                or item.get("head_sha") not in (INCIDENT_HEAD,INCIDENT_PREVIEW)
                or item.get("status")!="completed" or item.get("conclusion")!="success"):
            raise ValueError("Incident premerge run identity differs")
        prs=install.response_rows(item.get("pull_requests",[]),"incident PR associations")
        if prs or item["head_sha"]==INCIDENT_PREVIEW:
            check_pr_run(item,binding,INCIDENT_PRE,1,api=api,prefix=prefix)
        # An empty association is not manufactured. Approval explicitly
        # attests reviewed checkout logs; metadata alone does not prove checkout.
    for suffix in ("","/attempts/1"):
        run_identity(api.request("GET",root+suffix))
    jobs=gate.exact_collection(api,root+"/attempts/1/jobs?per_page=100","jobs")
    for name,job_id in INCIDENT_JOBS.items():
        matches=[j for j in jobs if j.get("name")==name]
        if len(matches)!=1:
            raise ValueError("Incident premerge job missing")
        j=matches[0]
        if (not install.same_id(j.get("id"),job_id) or not install.same_id(j.get("run_id"),INCIDENT_PRE)
                or not install.same_id(j.get("run_attempt"),1) or j.get("head_sha") not in (INCIDENT_HEAD,INCIDENT_PREVIEW)
                or j.get("status")!="completed" or j.get("conclusion")!="success"):
            raise ValueError("Incident premerge job identity differs")
        for step in INCIDENT_STEPS:
            found=[s for s in install.response_rows(j.get("steps",[]),"incident job steps") if s.get("name")==step]
            if len(found)!=1 or found[0].get("status")!="completed" or found[0].get("conclusion")!="success":
                raise ValueError("Incident premerge required step failed")
    run_identity(api.request("GET",root))

def incident_upgrade_identity(api,state,policy):
    from tools import lifecycle
    prefix=state["prefix"]
    source=state["manifest"]["source_sha"]
    if state["ref"]==INCIDENT_OLD or source==INCIDENT_SOURCE:
        raise ValueError("Incident recovery requires reviewed compatible package")
    installed=install.response_object(api.request("GET",prefix+"/git/commits/"+state["ref"]),"incident installed commit")
    digest=policy["upgrade_policy_sha256"]
    if (not isinstance(digest,str) or not __import__("re").fullmatch(r"[a-f0-9]{64}",digest)
            or installed.get("sha")!=state["ref"] or [p.get("sha") for p in installed.get("parents",[])]!=[INCIDENT_OLD]
            or installed.get("message","").splitlines()[-1:]!=["VIB-Active-Head-Policy: "+digest]):
        raise ValueError("Incident compatible package must preserve exact parent and approval receipt")
    upstream=install.repo_path(install.SOURCE)
    if install.read_ref(api,upstream,"main")!=source:
        raise ValueError("Incident compatible package source is not current reviewed upstream main")
    gate.check_ancestry(api,upstream,INCIDENT_SOURCE,source)
    _,old=lifecycle.tree_entries(api,prefix,INCIDENT_OLD)
    _,new=lifecycle.tree_entries(api,prefix,state["ref"],commit=installed)
    old={p:v for p,v in old.items() if v[0]!="tree"}
    new={p:v for p,v in new.items() if v[0]!="tree"}
    changed={p for p in set(old)|set(new) if old.get(p)!=new.get(p)}
    if (set(old)!=set(new) or changed!=INCIDENT_PACKAGE_PATHS|{"vib-install.json"}
            or any(new[p][:2]!=("blob","100644") for p in changed)):
        raise ValueError("Incident package preservation tree differs")

def verify_incident_recovery(api,state,active,pr,policy):
    if (set(policy)!={"schema_version","outcome","head_digest","matrix_sha256","review_records","premerge","review","approval","upgrade_policy_sha256"}
            or type(policy["schema_version"]) is not int or policy["schema_version"]!=1):
        raise ValueError("Invalid incident recovery policy")
    incident_approval(policy)
    original,observed=incident_state(api,state,active)
    if observed!=pr or session.closure_digest(original)!=policy["head_digest"]:
        raise ValueError("Incident original Head digest or PR differs")
    incident_upgrade_identity(api,state,policy)
    review=policy["review"]
    _validate_policy(review,review_only=True)
    if (review["base_sha"]!=INCIDENT_BASE or review["head_sha"]!=INCIDENT_HEAD
            or review["merge_sha"]!=INCIDENT_MERGE or len(review["issues"])!=1
            or [c["text"] for c in review["issues"][0]["criteria"]]!=INCIDENT_CRITERIA):
        raise ValueError("Incident review scope differs")
    for n,c in enumerate(review["issues"][0]["criteria"],1):
        checks=c["checks"]
        expected=incident_required_checks(n)
        if checks!=expected:
            raise ValueError("Incident automated evidence mapping differs")
    incident_matrix(api,state["prefix"],policy)
    incident_premerge(api,state["prefix"],policy)
    merged,links=_verify_integration(api,state,original,pr,review,review_only=True)
    # Recheck mutable evidence, owner approval and leases after the shared verification.
    incident_matrix(api,state["prefix"],policy)
    incident_premerge(api,state["prefix"],policy)
    incident_state(api,state,active)
    incident_upgrade_identity(api,state,policy)
    incident_approval(policy)
    return merged,links

def _verify_integration(api, state, active, pr, policy, *, review_only=False):
    """Reuse Standard mappings for one issue's actual merged revision; read-only."""
    session.require_unheld_scope(state, [active["issue"]])
    if state["handoff"]["schema_version"] == 2:
        session.require_experimental_parallel()
    if policy is None:
        raise ValueError("Integration requires an owner-reviewed post-merge policy")
    if isinstance(policy, dict) and policy.get("outcome") == ACTIVE_HEAD_RECOVERY:
        return verify_active_head_recovery(api, state, active, pr, policy)
    _validate_policy(policy,review_only=review_only)
    if active.get("integration_base_sha") != policy["base_sha"]:
        raise ValueError("Stale or unpinned integration base; historical reconciliation required")
    preview_sha = install.require(install.SHA, active.get("integration_merge_sha"), "pinned integration preview")
    prefix = state["prefix"]
    def preview_tree():
        preview = install.response_object(api.request("GET", prefix + "/git/commits/" + preview_sha),
                                          "pinned integration preview")
        if (preview.get("sha") != preview_sha
                or [p.get("sha") for p in install.response_rows(preview.get("parents"), "preview parents")]
                != [policy["base_sha"], policy["head_sha"]]):
            raise ValueError("Pinned integration preview identity or parents differ")
        return install.require(install.SHA, install.response_object(preview.get("tree"),
                               "integration preview tree").get("sha"), "integration preview tree")
    before = preview_tree()
    branch = state["manifest"]["product_branch"]
    if review_only:
        merged, links = _verify_merged_destination(api,state,active,pr,policy,branch,
                                                   lambda: session.get_pr(api,state,active),review_only=True)
    else:
        merged, links = verify_merged_destination(api,state,active,pr,policy,branch,
                                                   lambda: session.get_pr(api,state,active))
    actual = install.response_object(api.request("GET", prefix + "/git/commits/" + merged),
                                     "actual product merge")
    if (actual.get("sha") != merged
            or [p.get("sha") for p in install.response_rows(actual.get("parents"), "actual merge parents")]
            != [policy["base_sha"], policy["head_sha"]]):
        raise ValueError("Actual merge identity or parents differ")
    actual_tree = install.require(install.SHA, install.response_object(actual.get("tree"),
                                 "actual integration tree").get("sha"), "actual integration tree")
    if preview_tree() != before or actual_tree != before:
        raise ValueError("Actual merge tree differs from tested preview")
    current = install.require(install.SHA, install.read_ref(api, prefix, branch), "current product revision")
    gate.check_ancestry(api, prefix, merged, current)
    if (install.read_ref(api, prefix, branch) != current
            or install.read_ref(api, prefix, install.BRANCH) != state["ref"]):
        raise ValueError("Product integration target or installed state changed")
    return merged, links


def verify_merged_destination(api, state, active, pr, policy, destination, read_pr):
    return _verify_merged_destination(api,state,active,pr,policy,destination,read_pr)

def _verify_merged_destination(api, state, active, pr, policy, destination, read_pr, *, review_only=False):
    """Shared exact merged-revision evidence checks; destination is selected by the caller."""
    if policy is None:
        raise ValueError("Integration requires an owner-reviewed post-merge policy")
    _validate_policy(policy,review_only=review_only)
    prefix, manifest, ledger = state["prefix"], state["manifest"], state["ledger"]
    merged = install.require(install.SHA, pr.get("merge_commit_sha"), "merged revision")
    if (policy["repository"] != ledger["repository"]
            or policy["repository_id"] != manifest["target_repository_id"]
            or policy["product_branch"] != destination
            or policy["source_sha"] != manifest["source_sha"]
            or policy["installed_sha"] != state["ref"]
            or policy["pull_request"] != active["pull_request"]
            or policy["head_sha"] != active["candidate_sha"]
            or policy["merge_sha"] != merged):
        raise ValueError("Post-merge policy identity or revision mismatch")
    meta = api.request("GET", prefix)
    if (meta.get("id") != policy["repository_id"] or meta.get("private") is not False
            or meta.get("full_name") != policy["repository"]
            or install.product_target(meta, manifest) != manifest["product_branch"]):
        raise ValueError("Post-merge verification requires the matching public repository")
    row = next(r for r in ledger["issues"] if r["issue"] == active["issue"])
    scope = policy["issues"]
    if (len(scope) != 1 or scope[0]["issue"] != active["issue"]
            or scope[0]["version"] != active["version"]
            or scope[0]["fix_sha"] != active["fix_sha"]
            or [c["text"] for c in scope[0]["criteria"]] != row["acceptance"]):
        raise ValueError("Post-merge policy must map every criterion of this issue exactly")
    def assert_merged(value):
        if (value.get("merged") is not True or value.get("state") != "closed"
                or value.get("merge_commit_sha") != merged):
            raise ValueError("Actual merged PR identity changed or is unverified")
        commit = install.response_object(api.request("GET", prefix + "/git/commits/" + merged), "merged commit")
        if (commit.get("sha") != merged or
                [p.get("sha") for p in install.response_rows(commit.get("parents"), "merge parents")] != [policy["base_sha"], policy["head_sha"]]
                or policy["base_sha"] == policy["head_sha"] or merged in (policy["base_sha"], policy["head_sha"])):
            raise ValueError("Unsupported merge history or incorrect actual merge parents")
        target = install.require(install.SHA, install.read_ref(api, prefix, policy["product_branch"]), "current product revision")
        gate.check_ancestry(api, prefix, merged, target)
    assert_merged(pr)
    gate.check_ancestry(api, prefix, active["fix_sha"], policy["head_sha"])
    links = list(dict.fromkeys(
        f"https://github.com/{policy['repository']}/actions/runs/{test['run']}/attempts/{test['attempt']}"
        for criterion in scope[0]["criteria"] for test in criterion["checks"]))
    checked = set()
    for criterion in scope[0]["criteria"]:
        for test in criterion["checks"]:
            identity = session.closure_digest(test)
            if review_only and identity in checked:
                continue
            check_test(api, prefix, policy, links, test, post_merge=True)
            checked.add(identity)
    # A run checked earlier may have been rerun while a later mapping was
    # inspected. Recheck every unique run/attempt before returning a verdict.
    mappings = {(test["run"], test["attempt"], test["workflow_id"])
                for criterion in scope[0]["criteria"] for test in criterion["checks"]}
    for run, attempt, workflow in sorted(mappings):
        latest = install.response_object(api.request("GET", prefix + "/actions/runs/" + str(run)), "latest run")
        if (not install.same_id(latest.get("id"), run) or not install.same_id(latest.get("run_attempt"), attempt)
                or not install.same_id(install.response_object(latest.get("repository"), "run repository").get("id"), policy["repository_id"])
                or not install.same_id(install.response_object(latest.get("head_repository"), "run head repository").get("id"), policy["repository_id"])
                or not install.same_id(latest.get("workflow_id"), workflow)
                or latest.get("event") not in ("push", "workflow_dispatch")
                or latest.get("head_sha") != merged or latest.get("head_branch") != policy["product_branch"]
                or latest.get("status") != "completed" or latest.get("conclusion") != "success"):
            raise ValueError("Post-merge run changed during review")
    assert_merged(read_pr())
    if install.read_ref(api, prefix, install.BRANCH) != state["ref"]:
        raise ValueError("Installed state advanced during post-merge review")
    return merged, links

def evaluate(api, target, policy):
    validate_policy(policy)
    meta = api.request("GET", install.repo_path(target))
    if meta.get("private") is not False or meta.get("id") != policy["repository_id"]:
        raise ValueError("Standard public-runner profile requires a public target")
    result = gate.evaluate_scope(api, target, policy, validate_policy, check_test)
    # Recheck all mappings after job/step inspection, including earlier runs.
    prefix = install.repo_path(target)
    mappings = {(t["run"], t["attempt"], t["workflow_id"])
                for row in policy["issues"] for c in row["criteria"] for t in c["checks"]}
    for run, attempt, workflow in sorted(mappings):
        root = prefix + "/actions/runs/" + str(run)
        for path in (root + "/attempts/" + str(attempt), root):
            item = api.request("GET", path)
            check_pr_run(item, policy, run, attempt, api=api, prefix=prefix)
            if not install.same_id(item.get("workflow_id"), workflow):
                raise ValueError("Run workflow changed during review")
    if install.read_ref(api, prefix, install.BRANCH) != policy["installed_sha"]:
        raise ValueError("Installed state advanced during Standard review")
    gate.assert_current_pr(api, prefix, policy)
    # Metadata cannot establish what arbitrary product workflows executed.
    return {**result, "status": "review_required", "check": "VIB / standard advisory",
            "mode": "standard", "published": False, "merge_enforced": False,
            "owner_review_required": True, "checkout_review_required": True}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--target", required=True)
    p.add_argument("--policy", required=True, type=Path)
    args = p.parse_args()
    try:
        policy = checkpoint.parse_json(args.policy.read_text(encoding="utf-8"))
        api = install.GitHub(os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN"))
        print(install.render(evaluate(api, args.target, policy)), end="")
    except (ValueError, KeyError, TypeError, OSError, install.ApiError) as exc:
        p.exit(1, f"VIB standard validation refused: {exc}\n")

if __name__ == "__main__":
    main()
