"""Validate receipt identities, counts and retained logs before append-only publication."""
import hashlib
import json
import os
from pathlib import Path
import sys
import subprocess

ROOT = Path(__file__).resolve().parents[1]
plan_path = ROOT / "project/case-plan.json"
plan = json.loads(plan_path.read_text(encoding="utf-8"))
folder = Path(sys.argv[1])
assert folder.is_dir()
expected_dirs = {"evidence-ubuntu-latest": "Linux", "evidence-windows-latest": "Windows"}
assert {x.name for x in folder.iterdir()} == set(expected_dirs)
all_pass = True
summary = []
for sub, os_name in expected_dirs.items():
    path = folder / sub
    expected_files = set()
    for row in plan["versions"]:
        version = row["version"]
        log = path / (version + ".log")
        assert log.is_file() and not log.is_symlink()
        expected_files.add(log.name)
        report = path / (version + ".json")
        blocked = path / (version + ".blocked.json")
        if blocked.is_file():
            assert not report.exists()
            data = json.loads(blocked.read_text(encoding="utf-8"))
            assert data["version"] == version and data["source_commit"] == row["source_commit"] and data["outcome"] == "BLOCKED"
            expected_files.add(blocked.name)
            all_pass = False
            summary.append({"version": version, "os": os_name, "blocked": True})
            continue
        assert report.is_file() and not report.is_symlink()
        expected_files.add(report.name)
        data = json.loads(report.read_text(encoding="utf-8"))
        assert data["repository"] == plan["repository"] and data["source_commit"] == row["source_commit"] and data["version"] == version
        assert data["runner_os"] == os_name
        assert data["vault_commit"] == os.environ["GITHUB_SHA"] and data["run_id"] == os.environ["GITHUB_RUN_ID"] and data["run_attempt"] == os.environ["GITHUB_RUN_ATTEMPT"]
        assert data["case_plan_sha256"] == hashlib.sha256(subprocess.check_output(["git", "-C", str(ROOT), "show", "HEAD:project/case-plan.json"])).hexdigest()
        expected = {x["native_id"]: x for x in row["tests"]}
        assert data["tests_run"] == len(expected) == len(data["cases"])
        assert {x["native_id"] for x in data["cases"]} == set(expected)
        counts = {}
        for item in data["cases"]:
            assert {k: item[k] for k in expected[item["native_id"]]} == expected[item["native_id"]]
            outcome = item["outcome"]
            assert outcome in {"PASS", "FAIL", "ERROR", "SKIP", "EXPECTED_FAILURE", "UNEXPECTED_SUCCESS"}
            counts[outcome] = counts.get(outcome, 0) + 1
        passed = counts == {"PASS": len(expected)} and data["successful"] is True
        all_pass = all_pass and passed
        summary.append({"version": version, "os": os_name, "outcomes": counts, "receipt_sha256": hashlib.sha256(report.read_bytes()).hexdigest(), "log_sha256": hashlib.sha256(log.read_bytes()).hexdigest()})
    assert {p.name for p in path.iterdir()} == expected_files
print(json.dumps(summary, indent=2))
if "--require-pass" in sys.argv and not all_pass:
    raise SystemExit("Nonpassing outcomes preserved; no qualification claim")
