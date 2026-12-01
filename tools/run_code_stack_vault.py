"""Execute existing Code Stack unittest suites in separately pinned clean checkouts."""
import hashlib
import inspect
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "project" / "case-plan.json"

def read(path):
    return json.loads(path.read_text(encoding="utf-8"))

def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as file:
        json.dump(data, file, indent=2, sort_keys=True)
        file.write("\n")

def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args]).decode("utf-8").strip()

def flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item

class Results(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.outcomes = {}
    def mark(self, test, status, detail=""):
        key = test.id()
        if self.outcomes.get(key, {}).get("outcome") in {"FAIL", "ERROR"}:
            return
        self.outcomes[key] = {"outcome": status, "detail": detail}
    def addSuccess(self, test):
        super().addSuccess(test)
        self.mark(test, "PASS")
    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.mark(test, "FAIL", self._exc_info_to_string(err, test))
    def addError(self, test, err):
        super().addError(test, err)
        self.mark(test, "ERROR", self._exc_info_to_string(err, test))
    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.mark(test, "SKIP", reason)
    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self.mark(test, "EXPECTED_FAILURE", self._exc_info_to_string(err, test))
    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self.mark(test, "UNEXPECTED_SUCCESS")
    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            self.mark(test, "FAIL", self._exc_info_to_string(err, test))

def worker(repo, version, output):
    repo = Path(repo).resolve()
    row = next(v for v in read(PLAN)["versions"] if v["version"] == version)
    sha = row["source_commit"]
    assert git(repo, "rev-parse", "HEAD") == sha
    assert not git(repo, "status", "--porcelain")
    start = repo / row["test_dir"]
    sys.path.insert(0, str(start))
    suite = unittest.defaultTestLoader.discover(str(start), pattern="test_*.py")
    tests = list(flatten(suite))
    expected = {x["native_id"]: x for x in row["tests"]}
    assert len(tests) == len(expected) and {x.id() for x in tests} == set(expected), "Discovered tests differ from pinned plan"
    for test in tests:
        spec = expected[test.id()]
        method = getattr(test, test._testMethodName)
        assert Path(inspect.getsourcefile(method)).resolve() == (repo / spec["path"]).resolve()
        assert method.__code__.co_firstlineno == spec["line"], spec
        assert git(repo, "rev-parse", f'{sha}:{spec["path"]}') == spec["blob"]
    result = unittest.TextTestRunner(verbosity=2, resultclass=Results).run(suite)
    assert result.testsRun == len(expected)
    assert set(result.outcomes) == set(expected), "Missing or extra native outcomes"
    assert git(repo, "rev-parse", "HEAD") == sha and not git(repo, "status", "--porcelain"), "Source checkout changed"
    cases = [{**spec, **result.outcomes[identity]} for identity, spec in sorted(expected.items())]
    write(Path(output), {"schema_version": 1, "repository": read(PLAN)["repository"], "version": version, "source_commit": sha, "source_tree": git(repo, "rev-parse", "HEAD^{tree}"), "vault_commit": git(ROOT, "rev-parse", "HEAD"), "case_plan_sha256": hashlib.sha256(subprocess.check_output(["git", "-C", str(ROOT), "show", "HEAD:project/case-plan.json"])).hexdigest(), "run_id": os.environ["GITHUB_RUN_ID"], "run_attempt": os.environ["GITHUB_RUN_ATTEMPT"], "runner_os": os.environ["RUNNER_OS"], "runner_image": os.environ.get("ImageOS"), "python": platform.python_version(), "command": ["python", "-m", "unittest", "discover", "-s", row["test_dir"], "-p", "test_*.py", "-v"], "execution": "unittest discovery with instrumented TextTestResult; no modified product files", "cases": cases, "tests_run": result.testsRun, "successful": result.wasSuccessful() and all(x["outcome"] == "PASS" for x in cases)})
    return 0

def main(output):
    out = Path(output).resolve()
    out.mkdir(parents=True, exist_ok=False)
    plan = read(PLAN)
    committed = subprocess.check_output(["git", "-C", str(ROOT), "show", "HEAD:project/case-plan.json"])
    assert PLAN.read_bytes().replace(b"\r\n", b"\n") == committed, "Case plan differs from committed bytes"
    assert plan["repository"] == "vixttha/Code-Stack"
    assert len(plan["versions"]) == 5
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1"}
    with tempfile.TemporaryDirectory() as td:
        for row in plan["versions"]:
            version = row["version"]
            sha = row["source_commit"]
            repo = Path(td) / version
            repo.mkdir()
            git(repo, "init", "-q")
            git(repo, "config", "core.autocrlf", "false")
            git(repo, "config", "user.name", "Code Stack Test Vault")
            git(repo, "config", "user.email", "fixture@example.invalid")
            git(repo, "fetch", "-q", "--no-tags", "--depth=1", "https://github.com/vixttha/Code-Stack.git", sha)
            if version == "v0.0.3.2":
                baseline = next(v["source_commit"] for v in plan["versions"] if v["version"] == "v0.0.3.1")
                assert baseline == "da61fb92b41f024481b739709757954bdd56ded1"
                git(repo, "fetch", "-q", "--no-tags", "--depth=1", "https://github.com/vixttha/Code-Stack.git", baseline)
                assert git(repo, "rev-parse", baseline + "^{commit}") == baseline
            git(repo, "checkout", "-q", "--detach", sha)
            assert git(repo, "rev-parse", "HEAD") == sha
            report = out / (version + ".json")
            proc = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--worker", str(repo), version, str(report)], cwd=repo, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace")
            (out / (version + ".log")).write_text(proc.stdout, encoding="utf-8")
            print(proc.stdout, flush=True)
            if proc.returncode or not report.exists():
                # Preserve infrastructure failures rather than asserting a test passed.
                write(out / (version + ".blocked.json"), {"version": version, "source_commit": sha, "returncode": proc.returncode, "outcome": "BLOCKED", "reason": "Runner or discovery failed; see log"})
            else:
                r = read(report)
                print(f'{version}: {r["tests_run"]} tests, successful={r["successful"]}', flush=True)
    return 0

if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--worker":
        raise SystemExit(worker(*sys.argv[2:]))
    raise SystemExit(main(sys.argv[1]))
