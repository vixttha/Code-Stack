"""Ordinary CS-RSI-005 regression scenarios F01–F19.

No fixture executes target code, installs dependencies or uses the network.
Synthetic invalid Git entries test portable exclusion without checking unsafe
names out on Windows. All methods are distinct, named FR-005 obligations.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

import stack
import structure_intelligence as si
from audit import inventory

ROOT = Path(__file__).resolve().parents[1]
BASE = "4a94d861e99355f4bc6f809a4190a933b532c65b"


def context(artifacts=(), technologies=(), constraints=(), authorities=(),
            profile="comprehensive", budgets=None, focus=None, presentation=None):
    analysis = {"profile": profile}
    if budgets is not None:
        analysis["budgets"] = budgets
    if focus is not None:
        analysis.update(focus)
    result = {"schema_version": 1, "artifacts": list(artifacts),
              "technologies": list(technologies), "constraints": list(constraints),
              "authorities": list(authorities), "analysis": analysis}
    if presentation is not None:
        result["presentation"] = presentation
    return {"structure": result}


def artifact(identity, component, kind, role=None, tech=(), path=None,
             path_kind="directory"):
    return {"id": identity, "component": component, "kind": kind, "role": role,
            "technology_ids": list(tech), "preferred_path": path,
            "path_kind": path_kind}


def constraint(identity, component, kind, value, target=None, strength="hard"):
    return {"id": identity, "component": component, "kind": kind,
            "strength": strength, "value": value, "artifact_id": target}


def authority(identity, component, domain, responsibility, path, parent=None):
    return {"id": identity, "component": component, "domain": domain,
            "responsibility": responsibility, "path": path, "parent_id": parent}


def section(plan):
    return plan["repository_structure"]


def by_artifact(s, identity):
    return next(x for x in s["placements"] if x["artifact_id"] == identity)


def paths_for(s, identity):
    row = by_artifact(s, identity)
    ids = set(row["alternative_ids"])
    return {(row["rule_id"], row["path"])} | {
        (x["rule_id"], x["path"]) for x in s["alternatives"] if x["id"] in ids}


def exact_bytes(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Fixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "Synthetic fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "core.autocrlf", "false")
        self.git("commit", "--allow-empty", "-qm", "empty")
        self.empty = self.git("rev-parse", "HEAD")

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args],
                                       stderr=subprocess.PIPE).decode("utf-8").strip()

    def commit(self, files):
        for name, value in files.items():
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(value.encode("utf-8"))
        self.git("add", "-A")
        self.git("commit", "-qm", "fixture")
        return self.git("rev-parse", "HEAD")

    def registry(self, ref="HEAD", ctx=None, previous=None, approvals=None):
        return stack.build_registry(self.repo, ref, "fixture", ctx,
                                    previous or {}, approvals or [])

    def plan(self, ctx):
        return stack.build_plan(ctx, "fixture")

    def cli(self, args, *, success=True):
        result = subprocess.run([sys.executable, str(ROOT / "tools/stack.py"), *map(str, args)],
                                cwd=self.root, capture_output=True, text=True)
        if success:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout)
        return result

    def write_context(self, ctx):
        p = self.root / "context.json"
        p.write_text(json.dumps(ctx), encoding="utf-8")
        return p

    def assert_refs(self, s):
        records = {}
        for name in si.SECTIONS:
            for row in s[name]:
                if name == "diagnostics":
                    continue
                self.assertNotIn(row["id"], records)
                records[row["id"]] = row
        evidence = {x["id"] for x in s["evidence"]}
        for row in records.values():
            for key in ("evidence_ids", "role_evidence_ids"):
                if key in row:
                    self.assertTrue(set(row[key]) <= evidence, (row, key))
            for key in ("authority_ids", "constraint_ids", "alternative_ids",
                        "related_ids", "conflict_ids"):
                if key in row:
                    self.assertTrue(set(row[key]) <= set(records), (row, key))
            for key in ("parent_id", "placement_id"):
                if row.get(key):
                    self.assertIn(row[key], records)
        self.assertEqual(s["coverage"]["retained_counts"]["evidence"], len(evidence))

    def assert_source(self, s, ref):
        self.assertEqual(s["source"]["commit"], ref)
        raw = subprocess.check_output(["git", "-C", str(self.repo), "ls-tree", "-r", "-z", ref])
        actual = {}
        for item in raw.decode("utf-8", "surrogateescape").split("\0"):
            if item:
                meta, path = item.split("\t", 1)
                actual[path] = meta.split()
        for ev in s["evidence"]:
            if ev["kind"] == "source":
                self.assertEqual(ev["source_commit"], ref)
                self.assertEqual([ev["mode"], "blob", ev["blob"]], actual[ev["path"]])
        for row in s["observed_paths"]:
            self.assertEqual([row["mode"], "blob", row["blob"]], actual[row["path"]])
        self.assert_refs(s)


class StructureScenarios(Fixture):
    def test_T01_pinned_dirty_tree(self):
        first = self.commit({"src/core.py": "x=1\n", "pyproject.toml": "[project]\nname='pkg'\n",
                             "tests/test_core.py": "assert True\n", "first.txt": "A\n"})
        self.commit({"src/core.py": "x=2\n", "later.py": "x=3\n"})
        (self.repo / "src/core.py").write_text("dirty\n")
        (self.repo / "untracked.py").write_text("untracked\n")
        before = self.git("status", "--porcelain")
        s = section(self.registry(first))
        self.assert_source(s, first)
        self.assertEqual({x["path"] for x in s["observed_paths"]},
                         {"src/core.py", "pyproject.toml", "tests/test_core.py", "first.txt"})
        self.assertEqual(self.git("status", "--porcelain"), before)
        self.assertEqual((self.repo / "src/core.py").read_text(), "dirty\n")
        # Pin the index and every tracked/untracked working-tree byte, not
        # merely porcelain status (the same status can conceal changed bytes).
        index = self.repo / ".git/index"
        index_before = index.read_bytes()
        paths = ["src/core.py", "pyproject.toml", "tests/test_core.py",
                 "first.txt", "later.py", "untracked.py"]
        bytes_before = {p: (self.repo / p).read_bytes() for p in paths}
        self.assertEqual(section(self.registry(first)), s)
        self.assertEqual(index.read_bytes(), index_before)
        self.assertEqual({p: (self.repo / p).read_bytes() for p in paths}, bytes_before)

    def test_T01_nested_roots_and_goal_boundaries(self):
        ref = self.commit({"README.md": "root\n", "app/pyproject.toml": "[project]\nname='app'\n",
                           "app/core.py": "x=1\n", "app/plugins/package.json": "{}",
                           "app/plugins/index.js": "x\n", "app/planned/task.py": "x=1\n",
                           "app2/other.py": "x=1\n"})
        ctx = {"goals": [{"component": "app/planned", "role": "python", "need": "planned work"},
                         {"component": "future", "role": "service", "need": "later"}]}
        s = section(self.registry(ref, ctx))
        owners = {row["path"]: row["component"] for row in s["observed_paths"]}
        self.assertEqual(owners["README.md"], ".")
        self.assertEqual(owners["app/core.py"], "app")
        self.assertEqual(owners["app/plugins/index.js"], "app/plugins")
        self.assertEqual(owners["app/planned/task.py"], "app/planned")
        self.assertEqual(owners["app2/other.py"], ".")
        self.assertNotIn("future", {row["path"] for row in s["directories"]})
        self.assertIn("app/planned", {row["path"] for row in s["directories"]})
        self.assert_source(s, ref)
        import component_intelligence
        with mock.patch.object(component_intelligence, "MAX_COMPONENTS", 1, create=True):
            again = section(self.registry(ref, ctx))
        self.assertEqual({row["path"]: row["component"] for row in again["observed_paths"]}, owners)
        self.assertEqual(again, s)
        with mock.patch.object(component_intelligence, "MAX_ASSOCIATIONS", 5), \
                mock.patch.object(component_intelligence, "MAX_DIAGNOSTICS", 2):
            self.assertEqual(section(self.registry(ref, ctx)), s)

    def test_T01_excluded_entries_and_empty_repository(self):
        empty = section(self.registry(self.empty))
        self.assertEqual(empty["source"]["commit"], self.empty)
        self.assertEqual(empty["observed_paths"], [])
        self.assertEqual(empty["directories"], [])
        ref = self.commit({"src/main.py": "x=1\n", "bin/run.py": "x=2\n",
                           "vendor/lib.py": "x=3\n", "dist/out.js": "x\n"})
        self.git("update-index", "--chmod=+x", "bin/run.py")
        self.git("commit", "-qm", "mode")
        ref = self.git("rev-parse", "HEAD")
        groups, entries = inventory(self.repo, ref, {}, require_checkout=False)
        # Invalid and nonregular entries use synthetic in-memory Git metadata;
        # only actual safe regular fixture entries may be retained.
        blob = entries["src/main.py"][2]
        entries.update({"link.py": ("120000", "blob", blob),
                        "ext": ("160000", "commit", ref),
                        "CON.txt": ("100644", "blob", blob),
                        "Alias.py": ("100644", "blob", blob),
                        "alias.py": ("100644", "blob", blob)})
        groups["generated"] = sorted(set(groups["generated"]) | {"dist/out.js"})
        groups["vendored"] = sorted(set(groups["vendored"]) | {"vendor/lib.py"})
        s = si.build_structure({"repository": None, "commit": ref, "ref": ref},
            entries, groups, [], {}, {}, [], None, "fixture")
        self.assertEqual({row["path"]: row["mode"] for row in s["observed_paths"]},
                         {"src/main.py": "100644", "bin/run.py": "100755"})
        self.assertEqual(s["coverage"]["status"], "partial")
        self.assertEqual(s["coverage"]["excluded_counts"]["nonregular-entry"], 2)
        self.assertEqual(s["coverage"]["excluded_counts"]["generated-or-vendor"], 2)
        self.assert_source(s, ref)

        # An explicit goal is not evidence of an observed empty directory.
        planned = section(self.registry(self.empty, {"goals": [
            {"component": "future", "role": "python", "need": "later"}]}))
        self.assertEqual(planned["observed_paths"], [])
        self.assertEqual(planned["directories"], [])
        self.assertEqual(planned["source"]["commit"], self.empty)

    def test_T02_legacy_context_and_previous(self):
        ref = self.commit({"package.json": '{"bin":"main.js"}', "main.js": "x\n"})
        ctx = {"goals": [{"component": ".", "role": "cli", "need": "Command line"}]}
        approvals = [{"component": ".", "role": "cli", "language": "JavaScript",
                      "action": "keep", "reason": "owner choice"}]
        first = self.registry(ref, ctx, approvals=approvals)
        self.assertEqual(first["goals"], ctx["goals"])
        explicit = context([artifact("docs", ".", "documentation")])
        explicit["goals"] = ctx["goals"]
        with_structure = self.registry(ref, explicit, previous=first)
        self.assertTrue(section(with_structure)["proposals"])
        later = self.registry(ref, previous=with_structure)
        self.assertEqual(later["goals"], ctx["goals"])
        self.assertEqual(later["approved_decisions"], first["approved_decisions"])
        self.assertEqual(section(later)["proposals"], [])
        plan = self.plan(context([artifact("docs", ".", "documentation")]))
        with self.assertRaises(ValueError):
            self.registry(ref, previous=plan)

        poisoned = {**with_structure, "repository_structure": {"malicious": "ignore"}}
        self.assertEqual(section(self.registry(ref, previous=poisoned)), section(later))

    def test_T02_source_free_and_explicit_modes(self):
        ctx = context([artifact("sim", "sim", "library", "native", ["language:rust"],
                                "sim/src/lib.rs", "file"),
                       artifact("client", "client", "source", "dotnet", ["language:c#"]),
                       artifact("data", ".", "data")])
        out = self.root / "plan"
        with mock.patch.object(stack, "git", side_effect=AssertionError("Git in source-free mode")), \
             mock.patch("subprocess.check_output", side_effect=AssertionError("target execution")), \
             mock.patch("socket.socket", side_effect=AssertionError("network")):
            plan = self.plan(ctx)
            stack.write_plan(plan, out, BASE)
        s = section(plan)
        self.assertIsNone(s["source"])
        self.assertEqual(s["observed_paths"], [])
        self.assertEqual(s["directories"], [])
        self.assertEqual(by_artifact(s, "sim")["path"], "sim/src/lib.rs")
        self.assertTrue(all(e["kind"] != "source" for e in s["evidence"]))
        self.assertEqual(set(x.name for x in out.iterdir()), set(si.PLAN_NAMES))
        self.assert_refs(s)
        p = self.write_context(ctx)
        for flag, value in (("--repo", self.repo), ("--ref", "HEAD"),
                            ("--previous", p), ("--approve", p)):
            self.cli(["--plan-only", "--context", p, "--out", self.root / ("bad-" + flag[2:]),
                      flag, value], success=False)
        self.cli(["--plan-only", "--out", self.root / "missing"], success=False)
        self.cli(["--repo", self.repo, "--out", self.root / "review"])
        self.assertEqual(json.loads((self.root / "review/code-stack.json").read_text())["source_commit"],
                         self.empty)

        mixed = context([artifact("sim", "sim", "library", "native", ["language:rust"],
                                   "sim/src/lib.rs", "file"),
                         artifact("client", "client", "source", "dotnet", ["language:c#"]),
                         artifact("data", ".", "data"), artifact("docs", ".", "documentation"),
                         artifact("tests", ".", "test")])
        with mock.patch("subprocess.Popen", side_effect=AssertionError("target process")), \
             mock.patch("socket.socket", side_effect=AssertionError("network")), \
             mock.patch.object(Path, "open", side_effect=AssertionError("target read")):
            explicit = self.plan(mixed)
        self.assertEqual({r["artifact_id"] for r in section(explicit)["placements"]},
                         {"sim", "client", "data", "docs", "tests"})
        self.assertTrue(all(r["status"] in ("proposed", "unresolved")
                            for r in section(explicit)["placements"]))

    def test_T02_strict_context_and_conflicts(self):
        good = artifact("a", "app", "library", "python", ["language:python"], "app/pkg")
        cases = [
            {"structure": {"schema_version": 1, "unexpected": True}},
            context([good, good]),
            context([{**good, "kind": "invented"}]),
            context([{**good, "preferred_path": "../escape"}]),
            context([good], constraints=[constraint("x", "app", "prefer-path", "app/pkg")]),
            context([good], constraints=[constraint("x", "app", "require-path", "app/pkg", "missing")]),
            context([good], authorities=[authority("a", "app", "d", "r", "app/a", "b"),
                                         authority("b", "app", "d", "s", "app/b", "a")]),
            context(),
        ]
        for ctx in cases:
            with self.subTest(ctx=ctx):
                with self.assertRaises(ValueError):
                    self.plan(ctx)
        duplicate = self.root / "duplicate.json"
        duplicate.write_text('{"structure":{"schema_version":1,"schema_version":1}}')
        with self.assertRaises(ValueError):
            si.load_context(duplicate, plan_only=True)
        ctx = context([good], constraints=[
            constraint("a", "app", "require-prefix", "app/src"),
            constraint("b", "app", "require-prefix", "app/flat")])
        s = section(self.plan(ctx))
        self.assertEqual(by_artifact(s, "a")["status"], "unresolved")
        self.assertTrue(any(x["code"] == "R02" and x["status"] == "confirmed-conflict"
                            for x in s["review_candidates"]))
        self.assert_refs(s)

        # Additional wrong-type, malformed bytes, parent scope and enum cases.
        for bad in (context([{**good, "technology_ids": "language:python"}]),
                    context([{**good, "path_kind": "unknown"}]),
                    context([good], constraints=[constraint("x", "app", "require-path",
                                                             "app/pkg", strength="invalid")]),
                    context([good], authorities=[authority("a", "app", "d", "r", "app/a", "missing")]),
                    context([good], authorities=[authority("a", "app", "d", "r", "app/a"),
                         authority("b", "app2", "d", "r", "app2/b", "a")])):
            with self.assertRaises(ValueError):
                self.plan(bad)
        duplicate.write_bytes(b'{"structure":{"schema_version":1,"bad":"\xff"}}')
        with self.assertRaises(ValueError):
            si.load_context(duplicate, plan_only=True)

    def test_T03_supported_rule_applicability(self):
        rows = [
            artifact("py", "app", "library", "python", ["language:python"], "app/pkg"),
            artifact("js", "web", "library", "javascript", ["language:javascript"], "web/packages/ui"),
            artifact("ts", "web", "library", "javascript", ["language:typescript"], "web/packages/util"),
            artifact("rustlib", "sim", "library", "native", ["language:rust"], "sim/src/lib.rs", "file"),
            artifact("rustmain", "sim", "entrypoint", "cli", ["language:rust"], "sim/src/main.rs", "file"),
            artifact("rustbin", "sim", "entrypoint", "cli", ["language:rust"], "sim/src/bin/runner.rs", "file"),
            artifact("gomain", "svc", "entrypoint", "go", ["language:go"], "svc/main.go", "file"),
            artifact("gocmd", "svc", "entrypoint", "go", ["language:go"], "svc/cmd/runner/main.go", "file"),
            artifact("goint", "svc", "library", "go", ["language:go"], "svc/internal/codec"),
            artifact("cs", "client", "manifest", "dotnet", ["language:c#"], "client/Feature"),
            artifact("generic-source", "generic", "source"),
            artifact("generic-tests", "generic", "test"),
            artifact("generic-assets", "generic", "asset"),
            artifact("generic-config", "generic", "config"),
            artifact("generic-docs", "generic", "documentation"),
        ]
        s = section(self.plan(context(rows)))
        expected = {
            "py": {("PY01-flat", "app/pkg"), ("PY01-src", "app/src/pkg")},
            "js": {("JS01-single", "web"), ("JS01-workspace", "web/packages/ui")},
            "ts": {("JS01-single", "web"), ("JS01-workspace", "web/packages/util")},
            "rustlib": {("RS01-lib", "sim/src/lib.rs")},
            "rustmain": {("RS01-main", "sim/src/main.rs")},
            "rustbin": {("RS01-bin", "sim/src/bin/runner.rs")},
            "gomain": {("GO01-root", "svc/main.go")},
            "gocmd": {("GO01-cmd", "svc/cmd/runner/main.go")},
            "goint": {("GO01-internal", "svc/internal/codec")},
            "cs": {("CS01-local", "client"), ("CS01-separated", "client/Feature")},
            "generic-source": {("G01", "generic/src")},
            "generic-tests": {("G02", "generic/tests")},
            "generic-assets": {("G03", "generic/assets")},
            "generic-config": {("G04", "generic/config")},
            "generic-docs": {("G05", "generic/docs")},
        }
        for identity, wanted in expected.items():
            with self.subTest(identity=identity):
                self.assertEqual(paths_for(s, identity), wanted)
                row = by_artifact(s, identity)
                self.assertEqual(row["status"], "proposed")
                self.assertTrue(row["benefits"] and row["drawbacks"] and row["verification"])
        self.assert_refs(s)

        # A neighboring manifest/language must not supply specialized advice
        # to a different component. Wrong explicit role is also insufficient.
        ref = self.commit({"a/pyproject.toml": "[project]\nname='a'\n",
                           "a/main.py": "x\n", "b/package.json": "{}",
                           "b/main.js": "x\n"})
        scoped = section(self.registry(ref, context([
            artifact("neighbor", "b", "library", "python", path="b/pkg"),
            artifact("wrong-role", "a", "library", "dotnet", ["language:python"], "a/pkg"),
            artifact("missing-name", "a", "library", "python", ["language:python"])])))
        for name in ("neighbor", "wrong-role", "missing-name"):
            row = by_artifact(scoped, name)
            self.assertFalse((row["rule_id"] or "").startswith("PY01"))
            self.assertEqual(row["component"], "b" if name == "neighbor" else "a")
        self.assert_refs(scoped)

    def test_T03_unknown_and_missing_signal(self):
        rows = [artifact("unsupported", "x", "library", "native", ["language:fictional"]),
                artifact("missing", "y", "entrypoint", "cli", [], None, "file"),
                artifact("no-role", "z", "source", None, ["language:python"], "z/pkg")]
        s = section(self.plan(context(rows)))
        self.assertEqual(by_artifact(s, "unsupported")["rule_id"], "G01")
        self.assertEqual(by_artifact(s, "missing")["status"], "unresolved")
        self.assertEqual(by_artifact(s, "no-role")["rule_id"], "G01")
        self.assertTrue(any(d["code"] == "specialized-placement-unresolved" for d in s["diagnostics"]))
        self.assertFalse(any((p["rule_id"] or "").startswith("PY01") for p in s["placements"]))
        self.assert_refs(s)

        ambiguous = section(self.plan(context([artifact("ambiguous", "app", "library",
            path="app/pkg")], technologies=[
            {"id": "py", "component": "app", "technology_id": "language:python", "role": "python"},
            {"id": "js", "component": "app", "technology_id": "language:javascript", "role": "javascript"}])))
        row = by_artifact(ambiguous, "ambiguous")
        self.assertIsNone(row["role"])
        self.assertEqual(row["rule_id"], "G01")
        self.assert_refs(ambiguous)

        # CR-035-07: every retained source condition of inferred specialization
        # must be linked; explicit selection does not need this fallback.
        ref = self.commit({"app/pyproject.toml": "[project]\nname='app'\n",
                           "app/main.py": "x=1\n"})
        s = section(self.registry(ref, context([artifact("pkg", "app", "library",
            "python", path="app/pkg")])))
        row = by_artifact(s, "pkg")
        self.assertTrue(row["rule_id"].startswith("PY01"))
        self.assertIn("app/pyproject.toml", {ev.get("path") for ev in s["evidence"]
            if ev["id"] in row["evidence_ids"]})
        self.assert_refs(s)

    def test_T03_declarative_customization(self):
        rows = [artifact("p", "app", "library", "python", ["language:python"], "app/pkg"),
                artifact("p2", "app2", "library", "python", ["language:python"], "app2/pkg")]
        cs = [constraint("required", "app", "require-prefix", "app/src", "p"),
              constraint("blocked", "app", "forbid-path", "app/src/blocked.py", "p"),
              constraint("preference", "app", "prefer-path", "app/src/pkg", "p", "soft")]
        s = section(self.plan(context(rows, constraints=cs)))
        p = by_artifact(s, "p")
        self.assertEqual(p["path"], "app/src/pkg")
        self.assertEqual(p["rule_id"], "PY01-src")
        self.assertEqual(len(p["constraint_ids"]), 3)
        self.assertEqual(by_artifact(s, "p2")["path"], "app2/pkg")
        self.assertEqual(by_artifact(s, "p2")["constraint_ids"], [])
        self.assert_refs(s)
        with self.assertRaises(ValueError):
            self.plan(context(rows, constraints=[constraint("x", "app", "require-prefix", "app/*")]))

    def test_T04_distinct_alternatives_tradeoffs(self):
        a = artifact("pkg", "app", "library", "python", ["language:python"], "app/pkg")
        s = section(self.plan(context([a])))
        self.assertEqual(paths_for(s, "pkg"), {("PY01-flat", "app/pkg"), ("PY01-src", "app/src/pkg")})
        row = by_artifact(s, "pkg")
        self.assertEqual(row["alternative_unavailable"], None)
        alt = next(x for x in s["alternatives"] if x["id"] in row["alternative_ids"])
        self.assertEqual(alt["placement_id"], row["id"])
        self.assertNotEqual(alt["path"], row["path"])
        self.assertTrue(alt["benefits"] and alt["drawbacks"] and alt["verification"])
        self.assertNotIn("runtime_verified", alt)
        self.assert_refs(s)

        # CR-035-08: alternatives replace, not coexist with, their own selection.
        a = artifact("substitute", ".", "source", path="src/item/sub/item", path_kind="file")
        s = section(self.plan(context([a])))
        self.assertEqual({p for _, p in paths_for(s, "substitute")},
                         {"src/item", "src/item/sub/item"})
        self.assert_refs(s)
        other = artifact("other", ".", "source", path="src/item/sub/other", path_kind="file")
        cs = [constraint("force", ".", "require-path", "src/item/sub/other", "other")]
        s = section(self.plan(context([a, other], constraints=cs)))
        self.assert_refs(s)

    def test_T04_unavailable_and_no_fabricated_feasibility(self):
        a = artifact("pkg", "app", "library", "python", ["language:python"], "app/pkg")
        for cs, status, reason in (
            ([constraint("one", "app", "require-path", "app/src/pkg")],
             "proposed", "no-distinct-candidate"),
            ([constraint("bad", "app", "forbid-prefix", "app")],
             "unresolved", "conflict"),
        ):
            with self.subTest(status=status):
                s = section(self.plan(context([a], constraints=cs)))
                row = by_artifact(s, "pkg")
                self.assertEqual(row["status"], status)
                self.assertEqual(row["alternative_ids"], [])
                self.assertEqual(row["alternative_unavailable"], reason)
                self.assert_refs(s)

        # Identical selected file destinations cannot be accepted as two
        # independent artifacts. Partial occupancy never proves availability.
        collisions = section(self.plan(context([
            artifact("one", "app", "entrypoint", "native", ["language:rust"], "app/src/main.rs", "file"),
            artifact("two", "app", "entrypoint", "native", ["language:rust"], "app/src/main.rs", "file")])))
        self.assertEqual({r["status"] for r in collisions["placements"]}, {"unresolved"})
        self.assertTrue(any(r["code"] == "R01" for r in collisions["review_candidates"]))
        self.assert_refs(collisions)

    def test_T05_authority_declarations_and_candidates(self):
        ref = self.commit({"sim/Cargo.toml": "[package]\nname='sim'\nversion='0.1.0'\n",
                           "sim/src/lib.rs": "pub fn a() {}\n", "sim/state.rs": "x\n"})
        ctx = context(authorities=[
            authority("parent", "sim", "simulation", "state", "sim/state.rs"),
            authority("child", "sim", "simulation", "update", "sim/src/lib.rs", "parent"),
            authority("content", "sim", "content", "state", "sim/content.json")])
        s = section(self.registry(ref, ctx))
        declared = [r for r in s["authority"] if r["status"] == "declared"]
        self.assertEqual(len(declared), 3)
        child = next(r for r in declared if r["responsibility"] == "update")
        parent = next(r for r in declared if r["domain"] == "simulation" and r["responsibility"] == "state")
        self.assertEqual(child["parent_id"], parent["id"])
        self.assertEqual(parent["conflict_ids"], [])
        inferred = [r for r in s["authority"] if r["status"] == "inferred-candidate"]
        self.assertIn("sim/Cargo.toml", [r["path"] for r in inferred])
        for row in declared:
            ev = next(e for e in s["evidence"] if e["id"] == row["evidence_ids"][0])
            self.assertEqual(ev["kind"], "input")
            self.assertEqual(ev["input_sha256"], s["context_sha256"])
        self.assert_refs(s)

        # Same responsibility token in a different scope is independent.
        cross = section(self.plan(context([artifact("doc", ".", "documentation")],
            authorities=[authority("a", "app", "state", "owner", "app/a"),
                         authority("b", "app2", "state", "owner", "app2/a"),
                         authority("c", "app", "State", "owner", "app/b")])))
        self.assertEqual(len(cross["authority"]), 3)
        self.assertTrue(all(not r["conflict_ids"] for r in cross["authority"]))
        self.assert_refs(cross)
        duplicate = [authority("a", "app", "state", "owner", "app/a"),
                     authority("b", "app", "state", "owner", "app/a")]
        with self.assertRaises(ValueError):
            self.plan(context([artifact("doc", ".", "documentation")], authorities=duplicate))

    def test_T05_constraint_precedence_and_authority_conflict(self):
        a = artifact("pkg", "app", "library", "python", ["language:python"], "app/pkg")
        cs = [constraint("hard", "app", "require-prefix", "app/src"),
              constraint("soft", "app", "prefer-path", "app/pkg", strength="soft")]
        s = section(self.plan(context([a], constraints=cs, authorities=[
            authority("a", "app", "state", "owner", "app/a.json"),
            authority("b", "app", "state", "owner", "app/b.json")])))
        self.assertEqual(by_artifact(s, "pkg")["path"], "app/src/pkg")
        rows = [r for r in s["authority"] if r["domain"] == "state"]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["conflict_ids"], rows[1]["conflict_ids"])
        self.assertEqual(len(rows[0]["conflict_ids"]), 1)
        found = next(r for r in s["review_candidates"] if r["id"] == rows[0]["conflict_ids"][0])
        self.assertEqual(found["status"], "confirmed-conflict")
        self.assertEqual(set(found["related_ids"]), {r["id"] for r in rows})
        self.assert_refs(s)

    def test_T06_review_status_and_scope(self):
        ref = self.commit({"app/pyproject.toml": "[project]\nname='app'\n",
                           "app/wrong.py": "x\n", "app2/other.py": "x\n"})
        ctx = context([artifact("unknown", "other", "entrypoint", "cli", [], None, "file")],
            constraints=[constraint("required", "app", "require-prefix", "app/src")],
            authorities=[authority("parent", "app", "data", "state", "app/a"),
                         authority("child", "app", "data", "state", "app/b", "parent")])
        before = self.git("status", "--porcelain")
        s = section(self.registry(ref, ctx))
        violations = [r for r in s["review_candidates"] if r["code"] == "R03"]
        self.assertIn("app/wrong.py", [r["path"] for r in violations])
        self.assertNotIn("app2/other.py", [r["path"] for r in violations])
        self.assertTrue(any(r["status"] == "unresolved" for r in s["review_candidates"]))
        for row in s["review_candidates"]:
            self.assertTrue(row["evidence_ids"] and row["verification"] and row["recommendation"])
        self.assertEqual(self.git("status", "--porcelain"), before)
        self.assert_refs(s)

        drift = context(constraints=[constraint("missing", "app", "require-path", "app/missing.py")])
        complete = section(self.registry(ref, drift))
        self.assertTrue(any(r["code"] == "R07" and r["path"] == "app/missing.py"
                            and r["status"] == "confirmed-conflict"
                            for r in complete["review_candidates"]))
        limited = section(self.registry(ref, context(
            constraints=[constraint("missing", "app", "require-path", "app/missing.py")],
            budgets={"observed_paths": 1})))
        self.assertEqual(limited["coverage"]["status"], "partial")
        self.assertFalse(any(r["code"] == "R07" for r in limited["review_candidates"]))
        self.assert_refs(limited)
        overlap = section(self.plan(context([artifact("doc", ".", "documentation")],
            authorities=[authority("a", "app", "state", "owner", "app/a"),
                         authority("b", "app/sub", "state", "owner", "app/sub/b", "a")])))
        self.assertTrue(any(r["code"] == "R05" and r["status"] == "review-candidate"
                            for r in overlap["review_candidates"]))
        self.assert_refs(overlap)

        # CR-035-06: exact required spelling differs from portable occupancy.
        ref = self.commit({"App.py": "x=1\n"})
        s = section(self.registry(ref, context(constraints=[
            constraint("exact-case", ".", "require-path", "app.py")])))
        self.assertTrue(any(x["code"] == "R07" and x["path"] == "app.py"
                            for x in s["review_candidates"]))
        self.assert_refs(s)

    def test_T06_no_dependency_inference(self):
        ref = self.commit({"a/pyproject.toml": "[project]\nname='a'\n",
                           "a/main.py": "x\n", "a/b/pyproject.toml": "[project]\nname='b'\n",
                           "a/b/main.py": "x\n", "other/main.py": "x\n"})
        s = section(self.registry(ref))
        self.assertEqual(s["review_candidates"], [])
        self.assertNotIn("dependencies", s)
        self.assertNotIn("relationships", s)
        self.assertTrue(all(r["status"] == "observed" for r in s["placements"]))
        self.assert_source(s, ref)

    def test_T07_portable_paths_and_collisions(self):
        valid = ["src/main.py", "A/B/file.txt", "a" * 128, "/".join(["a"] * 32)]
        invalid = ["../x", "/x", "C:/x", "//server/share", "a\\b", "a//b", "a/./b",
                   "CON.txt", "aux", "COM1.go", "LPT9", "a. ", "a.", "a ",
                   "a/\x01b", "é.py", "\udcff.py", "a" * 129,
                   "/".join(["a"] * 33), "/".join(["a" * 128] * 4)]
        for path in valid:
            self.assertTrue(si.portable(path), path)
        for path in invalid:
            self.assertFalse(si.portable(path), repr(path))
        index = si.PathIndex()
        index.add("A/file.py", "file")
        self.assertTrue(index.conflict("a/other.py", "file"))
        self.assertTrue(index.conflict("A/file.py/child", "file"))
        self.assertFalse(index.conflict("A/file.py", "file"))
        index.add("a/other.py", "file")
        self.assertTrue(index.conflict("A/file.py", "file"))
        with self.assertRaises(ValueError):
            self.plan(context([artifact("bad", ".", "source", path="../escape")]))

        # Independent real boundary values: exactly 512 characters, 128 per
        # segment and 32 segments, without checking invalid paths out.
        for size in (511, 512, 513):
            path = "/".join(["a" * 127] * 3 + ["b" * (size - 384)])
            self.assertEqual(len(path), size)
            self.assertEqual(si.portable(path), size <= 512 and size - 384 <= 128)
        for depth in (31, 32, 33):
            self.assertEqual(si.portable("/".join(["x"] * depth)), depth <= 32)
        for size in (127, 128, 129):
            self.assertEqual(si.portable("x" * size), size <= 128)

    def test_T07_invalid_input_and_nonexecution(self):
        sentinel = self.root / "executed"
        ref = self.commit({"package.json": json.dumps({"scripts": {"test": "echo X > " + str(sentinel)}}),
                           "main.js": "throw new Error('do not execute');"})
        with mock.patch("socket.socket", side_effect=AssertionError("network")):
            s = section(self.registry(ref))
        self.assertFalse(sentinel.exists())
        self.assert_source(s, ref)
        out = self.root / "review"
        stack.write_reports(self.registry(ref), out, BASE)
        original = {n: (out / n).read_bytes() for n in si.REVIEW_NAMES}
        p = self.root / "bad.json"
        for raw in (b'{"structure":{', b'{"structure":{"schema_version":1,"schema_version":1}}',
                    b'{"structure":{"schema_version":1,"x":' + b'[' * 40 + b'0' + b']' * 40 + b'}}',
                    b'{"structure":{"schema_version":1,"x":"' + b'a' * (256 * 1024) + b'"}}'):
            p.write_bytes(raw)
            self.cli(["--repo", self.repo, "--out", out, "--context", p], success=False)
            self.assertEqual({n: (out / n).read_bytes() for n in si.REVIEW_NAMES}, original)
        with mock.patch.object(stack, "git", side_effect=AssertionError("source-free Git")), \
             mock.patch("subprocess.check_output", side_effect=AssertionError("source-free execution")):
            plan = self.plan(context([artifact("doc", ".", "documentation")]))
        self.assertIsNone(section(plan)["source"])

        # Permit only the inherited read-only Git operations; the canary
        # manifest and JavaScript must never be invoked.
        check = subprocess.check_output
        seen = []
        def git_only(args, *a, **kw):
            self.assertEqual(args[:3], ["git", "-C", str(self.repo)])
            self.assertIn(args[3], {"rev-parse", "config", "cat-file", "ls-tree", "grep", "diff"})
            seen.append(args[3])
            return check(args, *a, **kw)
        prior = self.git("status", "--porcelain")
        with mock.patch("subprocess.check_output", side_effect=git_only), \
             mock.patch("subprocess.run", wraps=subprocess.run) as processes, \
             mock.patch("socket.socket", side_effect=AssertionError("network")):
            self.registry(ref)
            self.assertTrue(seen)
            for call in processes.call_args_list:
                self.assertEqual(call.args[0][0], "git")
        self.assertEqual(self.git("status", "--porcelain"), prior)
        self.assertFalse(sentinel.exists())

    def test_T07_budgets_before_expansion(self):
        rows = [artifact("pkg" + str(i), "app" + str(i), "library", "python",
                         ["language:python"], "app" + str(i) + "/pkg") for i in range(4)]
        for key, limit in (("placements", 2), ("proposals", 2), ("alternatives", 2),
                           ("evidence", 3), ("references", 8), ("work_units", 25)):
            with self.subTest(key=key):
                ctx = context(rows, budgets={key: limit})
                s = section(self.plan(ctx))
                self.assertEqual(s, section(self.plan(ctx)))
                self.assertLessEqual(s["analysis"]["work_units"], s["analysis"]["limits"]["work_units"])
                self.assertEqual(s["coverage"]["status"], "partial")
                self.assertTrue(s["coverage"]["limits_hit"])
                self.assert_refs(s)
        for key in si.LIMITS:
            for invalid in (0, -1, si.LIMITS[key] + 1):
                with self.subTest(key=key, invalid=invalid):
                    with self.assertRaises(ValueError):
                        si.normalized_limits({key: invalid})
        for limit in (1, 2, 3):
            with self.subTest(limit=limit):
                s = section(self.plan(context(rows, budgets={"proposals": limit})))
                self.assertLessEqual(len(s["proposals"]), limit)
                self.assert_refs(s)
        with self.assertRaises(ValueError):
            self.plan(context(rows, budgets={"artifacts": 3}))
        with self.assertRaises(ValueError):
            self.plan(context(rows, budgets={"projection_bytes": 64}))
        s = section(self.plan(context(rows, budgets={"projection_bytes": 16000})))
        self.assertLessEqual(si.record_size(s), 16000)
        self.assert_refs(s)

        # F15: admission boundaries at cap-1, cap, cap+1 for every input
        # cardinality. Fixtures use independent fixed row IDs and scopes.
        for key in ("artifacts", "technologies", "constraints", "authorities", "focus"):
            for n in (2, 3, 4):
                with self.subTest(admission=key, count=n):
                    kw = {"budgets": {key: 3}}
                    aa = [artifact("doc", ".", "documentation")]
                    if key == "artifacts":
                        aa = [artifact("a"+str(i), ".", "documentation") for i in range(n)]
                    elif key == "technologies":
                        kw[key] = [{"id": "t"+str(i), "component": ".",
                                    "technology_id": "language:python"} for i in range(n)]
                    elif key == "constraints":
                        kw[key] = [constraint("c"+str(i), ".", "forbid-path", "no"+str(i)) for i in range(n)]
                    elif key == "authorities":
                        kw[key] = [authority("a"+str(i), ".", "domain", "r"+str(i), "p"+str(i))
                                   for i in range(n)]
                    else:
                        kw["focus"] = {"focus_artifacts": ["a"+str(i) for i in range(n)]}
                    ctx = context(aa, **kw)
                    if n > 3:
                        with self.assertRaises(ValueError):
                            self.plan(ctx)
                    else:
                        self.assert_refs(section(self.plan(ctx)))
        # Actual lower and full input byte boundaries, independent of JSON
        # serialization choices (trailing JSON whitespace is legal).
        p = self.root / "budget.json"
        for cap in (4096, 256*1024):
            raw = json.dumps(context([artifact("doc", ".", "documentation")],
                                      budgets={"input_bytes": cap})).encode("utf-8")
            for n in (cap-1, cap, cap+1):
                p.write_bytes(raw + b" " * (n-len(raw)))
                if n > cap:
                    with self.assertRaises(ValueError):
                        si.load_context(p, plan_only=True)
                else:
                    self.assertEqual(si.load_context(p, plan_only=True), json.loads(raw))
        for depth in (31, 32, 33):
            raw = b"["*depth + b"0" + b"]"*depth
            if depth > 32:
                with self.assertRaises(ValueError):
                    si.json_depth(raw, 32)
            else:
                si.json_depth(raw, 32)

        # Real projection admission for every retained record counter,
        # with lower/equal/overflow cardinalities and coherent group refusal.
        for key in ("observed_paths", "directories", "proposals", "placements",
                    "alternatives", "evidence", "authority_review", "references"):
            for n in (2, 3, 4):
                with self.subTest(retention=key, count=n):
                    lim = {**si.LIMITS, key: 3}
                    q = si.Projection("plan-only", None, None, lim, {})
                    records = []
                    for i in range(n):
                        name = "row"+str(i)
                        if key == "references":
                            records.extend([("evidence", {"id": "ev"+str(i)}),
                                            ("placements", {"id": name, "evidence_ids": ["ev"+str(i)]})])
                        else:
                            records.append(("authority" if key == "authority_review" else key, {"id": name}))
                    accepted = q.retain(records)
                    self.assertEqual(accepted, n <= 3)
                    result = q.finish()
                    self.assert_refs(result)
                    if n > 3:
                        self.assertIn(key, result["coverage"]["limits_hit"])
                        self.assertEqual(result["coverage"]["status"], "partial")
                        self.assertTrue(all(not result[s] for s in si.SECTIONS if s != "diagnostics"))
                    else:
                        self.assertEqual(result["coverage"]["status"], "supported")
        for n in (1, 2, 3):
            q = si.Projection("plan-only", None, None, {**si.LIMITS, "diagnostics": 3}, {})
            for i in range(n):
                q.diagnostic("code"+str(i))
            result = q.finish()
            self.assertLessEqual(len(result["diagnostics"]), 3)
            self.assertEqual("diagnostics" in result["coverage"]["limits_hit"], n > 2)
            if n > 2:
                self.assertIn("structure-output-limit", [d["code"] for d in result["diagnostics"]])

        ref = self.commit({"a/x.py": "x\n", "b/y.py": "y\n", "c/z.py": "z\n"})
        for cap in (2, 3, 4):
            result = section(self.registry(ref, context(budgets={"observed_paths": cap})))
            self.assertEqual(len(result["observed_paths"]), min(cap, 3))
            self.assertEqual("observed_paths" in result["coverage"]["limits_hit"], cap < 3)
            self.assert_refs(result)
        for cap in (3, 4, 5):
            result = section(self.registry(ref, context(budgets={"directories": cap})))
            self.assertLessEqual(len(result["directories"]), cap)
            self.assertEqual("directories" in result["coverage"]["limits_hit"], cap < 4)
            self.assert_refs(result)
        # Independent actual embedded JSON bytes, not the product's size helper.
        for cap in (12000, 16000, 24000):
            result = section(self.plan(context(rows, budgets={"projection_bytes": cap})))
            encoded = json.dumps({"repository_structure": result}, sort_keys=True,
                                 ensure_ascii=True, indent=2).encode("utf-8")
            self.assertLessEqual(len(encoded)-len(b'{"repository_structure":}'), cap)
            self.assert_refs(result)
        report_section = section(self.plan(context([artifact("doc", ".", "documentation")],
                                                      presentation={"views": []})))
        actual = len(("\n".join(si.render_structure(report_section, stack.safe))+"\n").encode("utf-8"))
        for cap in (actual-1, actual, actual+1):
            report_section["analysis"]["limits"]["report_bytes"] = cap
            if cap < actual:
                with self.assertRaises(ValueError):
                    si.render_structure(report_section, stack.safe)
            else:
                body = ("\n".join(si.render_structure(report_section, stack.safe))+"\n").encode("utf-8")
                self.assertLessEqual(len(body), cap)
        # Charge must precede retention. Check that a failed reservation
        # never creates a record, and the exact admitted unit is inclusive.
        for cap in (1, 2, 3):
            q = si.Projection("plan-only", None, None, {**si.LIMITS, "work_units": cap}, {})
            self.assertEqual(q.charge(2), cap >= 2)
            self.assertLessEqual(q.work_units, cap)
            if cap == 2:
                self.assertFalse(q.retain([("evidence", {"id": "not-admitted"})]))
                self.assertEqual(q.data["evidence"], [])
                self.assertIn("work_units", q.limited)
        # At exact exhaustion, omitted requested work must still be visible
        # as partial, not silently reported as completely supported.
        requested = [artifact("exact-budget", ".", "documentation")]
        for cap in range(1, 16):
            result = section(self.plan(context(requested, budgets={"work_units": cap})))
            self.assertLessEqual(result["analysis"]["work_units"], cap)
            if not result["placements"]:
                with self.subTest(exact_work_units=cap):
                    self.assertEqual(result["coverage"]["status"], "partial")
                    self.assertIn("work_units", result["coverage"]["limits_hit"])
            self.assert_refs(result)

        # RSI-D01: force a collision-index reservation failure through a
        # real work cap, including cases where some capacity remains. Track
        # actual add calls, not a synthetic success flag.
        deep = "/".join(["nested"] * 28)
        wanted = deep + "/src/main.rs"
        collision_rows = [
            artifact("a", deep, "entrypoint", "native", ["language:rust"], wanted, "file"),
            artifact("b", deep, "entrypoint", "native", ["language:rust"], wanted, "file"),
            artifact("c", ".", "documentation")]
        full = section(self.plan(context(collision_rows)))
        self.assertEqual({r["artifact_id"] for r in full["placements"]}, {"a", "b", "c"})
        self.assertEqual(by_artifact(full, "a")["status"], "unresolved")
        self.assertEqual(by_artifact(full, "b")["status"], "unresolved")
        original_add = si.PathIndex.add
        saw_incomplete_index = False
        for cap in range(1, 270):
            indexed = []
            def add(index, path, kind):
                indexed.append((path, kind))
                return original_add(index, path, kind)
            with mock.patch.object(si.PathIndex, "add", add):
                result = section(self.plan(context(collision_rows, budgets={"work_units": cap})))
            self.assertLessEqual(result["analysis"]["work_units"], cap)
            self.assert_refs(result)
            if indexed and indexed.count((wanted, "file")) < 2:
                saw_incomplete_index = True
                self.assertIn("work_units", result["coverage"]["limits_hit"])
                self.assertEqual(result["coverage"]["status"], "partial")
                self.assertEqual(result["proposals"], [])
            self.assertFalse(any(p["path"] == wanted for p in result["proposals"]))
        self.assertTrue(saw_incomplete_index, "native boundary sweep did not exercise partial collision indexing")

        # RSI-D02: a failed precharge must not run rule matching or the
        # contradiction helper. These are actual function entry witnesses.
        original_rules = si.rule_candidates
        original_contradiction = si.contradiction
        for cap in (1, 2, 3, 4):
            with mock.patch.object(si, "rule_candidates", wraps=original_rules) as rules, \
                 mock.patch.object(si, "contradiction", wraps=original_contradiction) as checks:
                result = section(self.plan(context(requested, budgets={"work_units": cap})))
            self.assertFalse(rules.called)
            self.assertEqual(result["coverage"]["status"], "partial")
            self.assertIn("work_units", result["coverage"]["limits_hit"])
            self.assert_refs(result)
        constrained = context([artifact("p", "app", "library", "python",
                                        ["language:python"], "app/pkg")],
                              constraints=[constraint("a", "app", "require-prefix", "app/src"),
                                           constraint("b", "app", "forbid-path", "app/pkg")])
        complete = section(self.plan(constrained))
        self.assertEqual(by_artifact(complete, "p")["path"], "app/src/pkg")
        for cap in range(1, 70):
            constrained["structure"]["analysis"]["budgets"] = {"work_units": cap}
            result = section(self.plan(constrained))
            self.assertLessEqual(result["analysis"]["work_units"], cap)
            self.assert_refs(result)
            self.assertTrue(all(p["path"] == "app/src/pkg" for p in result["proposals"]))
            if not result["placements"]:
                self.assertIn("work_units", result["coverage"]["limits_hit"])
                self.assertEqual(result["coverage"]["status"], "partial")

        # CR-035-11: observe the actual reservation immediately before the
        # nonempty contradiction pass, then test both sides of that boundary.
        constrained["structure"]["analysis"].pop("budgets", None)
        observed = []
        charge = si.Projection.charge
        def track(q, n=1):
            result = charge(q, n)
            if n == 6:
                observed.append((q.work_units, result))
            return result
        with mock.patch.object(si.Projection, "charge", track):
            self.plan(constrained)
        self.assertTrue(observed)
        # Locate the exact first call by sweeping a bounded interval; a
        # failed reservation must not enter the nonempty helper.
        first = None
        for cap in range(1, 100):
            constrained["structure"]["analysis"]["budgets"] = {"work_units": cap}
            with mock.patch.object(si, "contradiction", wraps=original_contradiction) as spy:
                self.plan(constrained)
            if any(call.args[0] for call in spy.call_args_list):
                first = cap
                break
        self.assertIsNotNone(first)
        self.assertGreater(first, 6)
        constrained["structure"]["analysis"]["budgets"] = {"work_units": first-1}
        with mock.patch.object(si, "contradiction", wraps=original_contradiction) as spy:
            self.plan(constrained)
        self.assertFalse(any(call.args[0] for call in spy.call_args_list))

    def test_T07_output_safety_and_failure(self):
        ref = self.commit({"src/file.py": "x\n", "protected/REPORT.md": "sentinel\n"})
        registry = self.registry(ref)
        out = self.root / "review"
        stack.write_reports(registry, out, BASE)
        old = {n: (out / n).read_bytes() for n in si.REVIEW_NAMES}
        original_replace = os.replace
        for failure in si.REVIEW_NAMES:
            fired = []
            def replace(source, target):
                if Path(target).name == failure and not fired:
                    fired.append(True)
                    raise OSError("injected publication failure")
                return original_replace(source, target)
            with self.subTest(failure=failure):
                with mock.patch.object(si.os, "replace", side_effect=replace):
                    with self.assertRaises(OSError):
                        stack.write_reports(registry, out, BASE)
                self.assertTrue(fired)
                self.assertEqual({n: (out / n).read_bytes() for n in si.REVIEW_NAMES}, old)
        self.assertEqual((self.repo / "protected/REPORT.md").read_text(), "sentinel\n")
        # Record the actual native path aliases used by the failed comparison.
        # The original refusal assertion below is deliberately unchanged.
        raw_destination = self.repo / "protected"
        git_root = Path(self.git("rev-parse", "--show-toplevel")).resolve()
        raw_parts = tuple(p.casefold() for p in raw_destination.parts)
        root_parts = tuple(p.casefold() for p in git_root.parts)
        legacy_prefix = raw_parts[:len(root_parts)] == root_parts
        print("RSI-F02 native path diagnostic:", json.dumps({
            "git_root": str(git_root),
            "raw_destination": str(raw_destination),
            "legacy_prefix_matches": legacy_prefix,
            "resolved_destination": str(raw_destination.resolve()),
            "canonical_relative": raw_destination.resolve().relative_to(git_root).as_posix(),
            "tracked": "protected/REPORT.md" in self.git("ls-files").splitlines(),
        }), flush=True)
        self.assertEqual(raw_destination.resolve().relative_to(git_root).as_posix(), "protected")
        with self.assertRaises(ValueError):
            si.target_output_safety(self.repo, ref, self.repo / "protected")
        with self.assertRaises(ValueError):
            si.target_output_safety(self.repo.resolve(), ref, raw_destination.resolve())
        self.assertEqual((self.repo / "protected/REPORT.md").read_text(), "sentinel\n")
        with self.assertRaises(ValueError):
            si.target_output_safety(self.repo, ref, self.repo / ".git/review")
        target = self.root / "destination"
        target.mkdir()
        link = self.root / "linked"
        if os.name == "nt":
            result = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, "native junction fixture unavailable: " + result.stderr)
        else:
            link.symlink_to(target, target_is_directory=True)
        try:
            with self.assertRaises(ValueError):
                si.preflight_output(link / "review")
        finally:
            if os.name == "nt":
                link.rmdir()
            else:
                link.unlink()
        plan = self.plan(context([artifact("doc", ".", "documentation")]))
        with self.assertRaises(ValueError):
            stack.write_plan(plan, out, BASE)
        self.assertEqual({n: (out / n).read_bytes() for n in si.REVIEW_NAMES}, old)

        # F16: synthetic attribute predicate complements, never replaces,
        # native reparse tests. Check the actual reserved output pathname.
        import stat
        self.assertTrue(si.unsafe_stat(types.SimpleNamespace(
            st_mode=stat.S_IFREG, st_file_attributes=0x400)))
        self.assertTrue(si.unsafe_stat(types.SimpleNamespace(st_mode=stat.S_IFLNK)))
        self.assertFalse(si.unsafe_stat(types.SimpleNamespace(
            st_mode=stat.S_IFREG, st_file_attributes=0)))
        reserved = self.root / "reserved"
        reserved.mkdir()
        report_link = reserved / "REPORT.md"
        if os.name == "nt":
            result = subprocess.run(["cmd", "/c", "mklink", "/J", str(report_link), str(target)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, "native reserved-output reparse unavailable: " + result.stderr)
        else:
            canary = target / "canary"
            canary.write_bytes(b"untouched")
            report_link.symlink_to(canary)
        try:
            self.assertTrue(si.unsafe_stat(report_link.lstat()))
            with self.assertRaises(ValueError):
                stack.write_reports(registry, reserved, BASE)
            if os.name != "nt":
                self.assertEqual(canary.read_bytes(), b"untouched")
            self.assertFalse((reserved / "receipt.json").exists())
        finally:
            if os.name == "nt":
                report_link.rmdir()
            else:
                report_link.unlink()
        # Reserved filename directory and output ancestor file collisions.
        (reserved / "REPORT.md").mkdir()
        with self.assertRaises(ValueError):
            stack.write_reports(registry, reserved, BASE)
        (reserved / "REPORT.md").rmdir()
        blocked = self.root / "ancestor-file"
        blocked.write_bytes(b"keep")
        with self.assertRaises(ValueError):
            stack.write_reports(registry, blocked / "child", BASE)
        self.assertEqual(blocked.read_bytes(), b"keep")

        unrelated = out / "unrelated.txt"
        unrelated.write_bytes(b"never replace")
        stack.write_reports(registry, out, BASE)
        self.assertEqual(unrelated.read_bytes(), b"never replace")
        self.assertEqual({n: (out / n).read_bytes() for n in si.REVIEW_NAMES}, old)
        # Mismatched project and receipt identity must be refused before writes.
        with self.assertRaises(ValueError):
            stack.write_reports({**registry, "project": "other-project"}, out, BASE)
        receipt_path = out / "receipt.json"
        receipt_data = json.loads(old["receipt.json"])
        for key, value in (("source_commit", "0"*40), ("result", "fail"),
                           ("outputs_sha256", {"REPORT.md": "0"*64})):
            receipt_path.write_text(json.dumps({**receipt_data, key: value}), encoding="utf-8")
            before = {n: (out / n).read_bytes() for n in si.REVIEW_NAMES}
            with self.assertRaises(ValueError):
                stack.write_reports(registry, out, BASE)
            self.assertEqual({n: (out / n).read_bytes() for n in si.REVIEW_NAMES}, before)
            receipt_path.write_bytes(old["receipt.json"])

        # Preflight and staging failures cannot mutate a verified prior trio.
        original_write = Path.write_bytes
        def fail_stage(path, data):
            if path.name == "REPORT.md" and path.parent != out:
                raise OSError("injected staging failure")
            return original_write(path, data)
        with mock.patch.object(si, "safe_directory", side_effect=ValueError("preflight refused")):
            with self.assertRaises(ValueError):
                stack.write_reports(registry, out, BASE)
        with mock.patch.object(Path, "write_bytes", fail_stage):
            with self.assertRaises(OSError):
                stack.write_reports(registry, out, BASE)
        self.assertEqual({n: (out / n).read_bytes() for n in si.REVIEW_NAMES}, old)
        # Failure before receipt invalidation, then normal best-effort restore.
        original_unlink = Path.unlink
        fired = []
        def fail_invalidation(path, *a, **kw):
            if path == receipt_path and not fired:
                fired.append(True)
                raise OSError("injected receipt invalidation failure")
            return original_unlink(path, *a, **kw)
        with mock.patch.object(Path, "unlink", fail_invalidation):
            with self.assertRaises(OSError):
                stack.write_reports(registry, out, BASE)
        self.assertTrue(fired)
        self.assertEqual({n: (out / n).read_bytes() for n in si.REVIEW_NAMES}, old)
        for name, digest in json.loads(receipt_path.read_bytes())["outputs_sha256"].items():
            self.assertEqual(exact_bytes(out / name), digest)
        self.assertEqual(unrelated.read_bytes(), b"never replace")

        # Failed first publication must not leave a success receipt; an
        # incomplete report set cannot be silently refreshed.
        fresh = self.root / "incomplete"
        def fail_report(source, target):
            if Path(target) == fresh / "REPORT.md":
                raise OSError("injected fresh publication failure")
            return original_replace(source, target)
        with mock.patch.object(si.os, "replace", side_effect=fail_report):
            with self.assertRaises(OSError):
                stack.write_reports(registry, fresh, BASE)
        self.assertFalse((fresh / "receipt.json").exists())
        with self.assertRaises(ValueError):
            stack.write_reports(registry, fresh, BASE)

        # CR-035-01: Git subdirectory input must still protect sibling paths.
        (self.repo / "src").mkdir(exist_ok=True)
        with self.subTest(finding="CR-035-01"):
            with self.assertRaises(ValueError):
                si.target_output_safety(self.repo / "src", ref, self.repo / "protected")
        # CR-035-02: actual POSIX whitespace path; Windows rejects trailing
        # spaces natively, so use an explicit Git response witness there.
        if os.name != "nt":
            spaced = self.root / "space "
            spaced.mkdir()
            subprocess.run(["git", "clone", "-q", str(self.repo), str(spaced)], check=True)
            with self.subTest(finding="CR-035-02"):
                with self.assertRaises(ValueError):
                    si.target_output_safety(spaced, ref, spaced / "protected")
        else:
            from audit import git as real_git
            def trailing(repo, *args):
                if args == ("rev-parse", "--show-toplevel"):
                    return str(self.repo.resolve()).encode() + b" \n"
                return real_git(repo, *args)
            with mock.patch("audit.git", side_effect=trailing):
                # Verify exact terminator removal independently of filesystem
                # support for a trailing-space directory on Windows.
                with self.subTest(finding="CR-035-02"):
                    self.assertEqual(si.git_path(b"leading and trailing \n"), "leading and trailing ")
        # CR-035-03: a competing ordinary writer enters during the first
        # final replacement, before the receipt exists. It must refuse.
        competing = self.root / "competing"
        entered = []
        refused = []
        def interleave(source, target):
            if Path(target) == competing / "code-stack.json" and not entered:
                entered.append(True)
                try:
                    stack.write_reports({**registry, "source_ref": "other"}, competing, BASE)
                except (ValueError, OSError):
                    refused.append(True)
            return original_replace(source, target)
        with mock.patch.object(si.os, "replace", side_effect=interleave):
            stack.write_reports(registry, competing, BASE)
        with self.subTest(finding="CR-035-03"):
            self.assertEqual(refused, [True])
            for name, sha in json.loads((competing / "receipt.json").read_bytes())["outputs_sha256"].items():
                self.assertEqual(exact_bytes(competing / name), sha)
        # CR-035-04: baseline is captured before build; a newer valid
        # publication must survive a stale build's attempted publication.
        stale = self.root / "stale"
        stack.write_reports(registry, stale, BASE)
        before = si.preflight_output(stale, snapshot=True)[1]
        newer = {**registry, "source_ref": "newer"}
        stack.write_reports(newer, stale, BASE)
        retained = {n: (stale / n).read_bytes() for n in si.REVIEW_NAMES}
        with self.subTest(finding="CR-035-04"):
            with self.assertRaises(ValueError):
                stack.write_reports(registry, stale, BASE, expected_previous=before)
            self.assertEqual({n: (stale / n).read_bytes() for n in si.REVIEW_NAMES}, retained)
        stack.write_reports(registry, stale, BASE)
        build = stack.build_registry
        def refresh_during_build(*args, **kwargs):
            result = build(*args, **kwargs)
            stack.write_reports({**result, "source_ref": "newer-during-build"}, stale, BASE)
            return result
        with mock.patch.object(sys, "argv", ["stack.py", "--repo", str(self.repo),
                "--ref", ref, "--project", "fixture", "--out", str(stale)]), \
             mock.patch.object(stack, "build_registry", refresh_during_build):
            with self.assertRaises(SystemExit) as error:
                stack.main()
        self.assertEqual(error.exception.code, 1)
        self.assertEqual(json.loads((stale / "code-stack.json").read_bytes())["source_ref"],
                         "newer-during-build")
        for name, sha in json.loads((stale / "receipt.json").read_bytes())["outputs_sha256"].items():
            self.assertEqual(exact_bytes(stale / name), sha)
        self.assertFalse((stale / si.PUBLISH_LOCK).exists())

    def test_T08_inherited_registry_and_decisions(self):
        ref = self.commit({"package.json": '{"bin":"main.js","dependencies":{"react":"1"}}',
                           "main.js": "x\n"})
        raw = subprocess.check_output(["git", "-C", str(ROOT), "show", BASE + ":tools/stack.py"])
        legacy = types.ModuleType("baseline_v0034")
        exec(compile(raw, "baseline_v0034.py", "exec"), legacy.__dict__)
        approvals = [{"component": ".", "role": "cli", "language": "JavaScript",
                      "action": "keep", "reason": "owner choice"}]
        old = legacy.build_registry(self.repo, ref, "fixture", None, {}, approvals)
        new = self.registry(ref, approvals=approvals)
        for key in old:
            if key not in ("package_version", "evidence"):
                self.assertEqual(old[key], new[key], key)
        self.assertEqual(new["package_version"], "v0.0.3.5")
        self.assertEqual(new["template_version"], "v0.0.3")
        self.assertEqual({k: new["evidence"][k] for k in old["evidence"]}, old["evidence"])
        later = self.commit({"package.json": '{"bin":{"app":"main.js"},"dependencies":{"react":"1"}}'})
        legacy_later = legacy.build_registry(self.repo, later, "fixture", None, old, [])
        current = self.registry(later, previous=new)
        for key in ("recommendations", "approved_decisions", "refresh", "component_intelligence",
                    "technology_discovery"):
            self.assertEqual(current[key], legacy_later[key], key)

    def test_T09_schema_and_referential_integrity(self):
        plan = self.plan(context([artifact("pkg", "app", "library", "python",
                                           ["language:python"], "app/pkg")]))
        self.assertEqual(set(plan), {"schema_version", "kind", "project", "package_version",
                                     "template_version", "context_sha256", "repository_structure"})
        self.assertEqual(plan["schema_version"], 1)
        self.assertEqual(plan["kind"], "code-stack-structure-plan")
        s = section(plan)
        self.assertEqual(set(s), set(si.SECTIONS) | {"schema_version", "mode", "source",
                         "context_sha256", "rule_catalog_version", "coverage", "limitations", "analysis"})
        self.assertEqual(s["schema_version"], 1)
        self.assertEqual(s["mode"], "plan-only")
        self.assertEqual(plan["context_sha256"], s["context_sha256"])
        self.assert_refs(s)
        ref = self.commit({"main.py": "x\n"})
        reg = self.registry(ref)
        self.assertEqual(reg["schema_version"], 3)
        self.assert_source(section(reg), ref)
        report = stack.render_report(reg)
        for row in section(reg)["observed_paths"]:
            self.assertIn(stack.safe(row["path"]), report)
        self.assertIn("## Repository structure intelligence", report)

    def test_T09_adaptive_profiles_and_determinism(self):
        for inputs, wanted in (
            ((256, 8, 8, False), "comprehensive"),
            ((257, 8, 8, False), "detailed"),
            ((256, 9, 8, False), "detailed"),
            ((256, 8, 9, False), "detailed"),
            ((2048, 64, 32, False), "detailed"),
            ((2049, 64, 32, False), "standard"),
            ((2048, 65, 32, False), "standard"),
            ((2048, 64, 33, False), "standard"),
            ((1, 1, 1, True), "standard"),
        ):
            self.assertEqual(si.profile_for("auto", *inputs)[0], wanted)
        rows = [artifact("a", "a", "source"), artifact("b", "b", "test")]
        a = self.plan(context(rows))
        b = self.plan(context(reversed(rows)))
        self.assertEqual(a, b)
        for profile in ("overview", "standard", "detailed", "comprehensive"):
            s = section(self.plan(context(rows, profile=profile)))
            self.assertEqual(s["analysis"]["effective_profile"], profile)
            self.assertEqual(s, section(self.plan(context(rows, profile=profile))))
        s = section(self.plan(context(rows, profile="custom", focus={"focus_artifacts": ["b"]})))
        self.assertEqual({r["artifact_id"] for r in s["placements"]}, {"b"})
        self.assert_refs(s)

        focus_ab = section(self.plan(context(rows, profile="custom",
            focus={"focus_artifacts": ["a", "b"]})))
        focus_ba = section(self.plan(context(rows, profile="custom",
            focus={"focus_artifacts": ["b", "a"]})))
        self.assertNotEqual(focus_ab["context_sha256"], focus_ba["context_sha256"])
        self.assertEqual({r["artifact_id"] for r in focus_ab["placements"]}, {"a", "b"})
        self.assertEqual({r["artifact_id"] for r in focus_ba["placements"]}, {"a", "b"})
        with mock.patch.dict(os.environ, {"TZ": "UTC", "LC_ALL": "C"}, clear=False):
            self.assertEqual(self.plan(context(rows)), a)
        self.assert_refs(focus_ab)
        self.assert_refs(focus_ba)

        # CR-035-05: focused observed entries take priority before retention.
        ref = self.commit({"a/pyproject.toml": "[project]\nname='a'\n", "a/x.py": "x\n",
                           "b/pyproject.toml": "[project]\nname='b'\n", "b/y.py": "y\n"})
        s = section(self.registry(ref, context(profile="detailed",
            budgets={"observed_paths": 1}, focus={"focus_components": ["b"]})))
        with self.subTest(finding="CR-035-05"):
            self.assertEqual({r["component"] for r in s["observed_paths"]}, {"b"})
            self.assertIn("observed_paths", s["coverage"]["limits_hit"])
        self.assert_refs(s)
        # CR-035-09: mandatory authority/conflict work is not non-requested.
        aa = [authority("one", ".", "domain", "state", "one"),
              authority("two", ".", "domain", "state", "two")]
        s = section(self.plan(context([artifact("doc", ".", "documentation")],
                                      authorities=aa, profile="overview")))
        with self.subTest(finding="CR-035-09"):
            self.assertTrue(any(x["code"] == "R04" for x in s["review_candidates"]))
            coverage = {x["family"]: x["status"] for x in s["coverage"]["families"]}
            self.assertNotEqual(coverage["authority"], "not-requested")
            self.assertNotEqual(coverage["review"], "not-requested")
        self.assert_refs(s)

    def test_T09_presentation_receipts_and_isolation(self):
        rows = [artifact("pkg", "app", "library", "python", ["language:python"], "app/pkg")]
        plans = [self.plan(context(rows, presentation={"depth": depth, "views": ["placements"]}))
                 for depth in ("concise", "standard", "detailed")]
        facts = [{(r["id"], r["path"], r["status"], r["rule_id"]) for r in section(p)["placements"]}
                 for p in plans]
        self.assertEqual(facts[0], facts[1])
        self.assertEqual(facts[1], facts[2])
        for i, plan in enumerate(plans):
            out = self.root / ("plan-" + str(i))
            stack.write_plan(plan, out, BASE)
            receipt = json.loads((out / "structure-plan-receipt.json").read_text())
            self.assertEqual(receipt["source"], None)
            self.assertEqual(receipt["context_sha256"], plan["context_sha256"])
            for name, sha in receipt["outputs_sha256"].items():
                self.assertEqual(exact_bytes(out / name), sha)
            report = (out / "REPORT.md").read_text(encoding="utf-8")
            self.assertIn("Conflicts, uncertainty and verification", report)
            self.assertIn("Limitation:", report)
            self.assertIn("Verify:", report)
        ref = self.commit({"main.py": "x\n"})
        out = self.root / "review"
        stack.write_reports(self.registry(ref), out, BASE)
        receipt = json.loads((out / "receipt.json").read_text())
        self.assertEqual(receipt["source_commit"], ref)
        for name, sha in receipt["outputs_sha256"].items():
            self.assertEqual(exact_bytes(out / name), sha)
        (out / "REPORT.md").write_text("tampered\n")
        with self.assertRaises(ValueError):
            stack.write_reports(self.registry(ref), out, BASE)

        # Hostile explicit project text must not become active HTML or links.
        hostile = stack.build_plan(context(rows), "[click](https://example.invalid) <script>")
        safe_out = self.root / "escaped"
        stack.write_plan(hostile, safe_out, BASE)
        report = (safe_out / "REPORT.md").read_text(encoding="utf-8")
        self.assertNotIn("[click](https://example.invalid)", report)
        self.assertNotIn("<script>", report)
        self.assertIn("&lt;script&gt;", report)
        self.assertEqual(set(p.name for p in safe_out.iterdir()), set(si.PLAN_NAMES))
        self.assertNotEqual(plans[0]["context_sha256"], plans[2]["context_sha256"])

        # CR-035-10: material authority overlap warning survives hidden views.
        aa = [authority("parent", ".", "domain", "state", "parent"),
              authority("child", ".", "domain", "state", "child", "parent")]
        s = section(self.plan(context([artifact("doc", ".", "documentation")],
            authorities=aa, presentation={"views": []})))
        overlap = next(x for x in s["review_candidates"] if x["code"] == "R05")
        report = "\n".join(si.render_structure(s, stack.safe))
        self.assertIn(overlap["id"], report)
        self.assertIn("Verify the declared scope division", report)

    def test_T11_code_stack_self_analysis(self):
        def git(*args):
            return subprocess.check_output(["git", "-C", str(ROOT), *args],
                                           stderr=subprocess.PIPE).decode().strip()
        revision = git("rev-parse", "HEAD")
        before = git("status", "--porcelain")
        reg = stack.build_registry(ROOT, revision, "Code Stack self-analysis", None, {}, [])
        s = section(reg)
        self.assertEqual(s["source"]["commit"], revision)
        observed = {r["path"]: r for r in s["observed_paths"]}
        for path in ("tools/stack.py", "tools/structure_intelligence.py",
                     "tools/test_structure_intelligence.py", "README.md"):
            self.assertIn(path, observed)
            self.assertEqual(observed[path]["blob"], git("rev-parse", revision + ":" + path))
        self.assert_refs(s)
        out = self.root / "self"
        stack.write_reports(reg, out, BASE, repo=ROOT)
        receipt = json.loads((out / "receipt.json").read_text())
        self.assertEqual(receipt["source_commit"], revision)
        for name, sha in receipt["outputs_sha256"].items():
            self.assertEqual(exact_bytes(out / name), sha)
        self.assertEqual(git("status", "--porcelain"), before)
        # All retained source evidence, not just four named samples, binds
        # to the actual candidate tree and regular file modes.
        actual = {}
        for item in subprocess.check_output(["git", "-C", str(ROOT), "ls-tree", "-r", "-z", revision]).decode("utf-8").split("\0"):
            if item:
                meta, path = item.split("\t", 1)
                actual[path] = meta.split()
        for ev in s["evidence"]:
            if ev["kind"] == "source":
                self.assertEqual(ev["source_commit"], revision)
                self.assertEqual(actual[ev["path"]], [ev["mode"], "blob", ev["blob"]])
        for row in s["observed_paths"]:
            self.assertEqual(actual[row["path"]], [row["mode"], "blob", row["blob"]])


if __name__ == "__main__":
    unittest.main()
