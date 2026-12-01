"""Synthetic cross-adopter compatibility fixtures; no private records copied."""
import contextlib
import io
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import library
import adopter


class AdopterProfiles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.host = self.root / "host"
        for section, singular in (("ideas", "idea"), ("features", "feature")):
            (self.host / section / "records").mkdir(parents=True)
            dst = self.host / section / "schema/v1"
            dst.mkdir(parents=True)
            original = ROOT / section / "schema/v1" / (singular + ".schema.json")
            (dst / original.name).write_bytes(original.read_bytes())
            (self.host / section / "INDEX.md").write_text(
                library.index(section, {}), encoding="utf-8")

    def example(self, kind):
        return json.loads((ROOT / "templates" / (kind + ".example.json")).read_text(encoding="utf-8"))

    def put(self, section, row):
        path = self.host / section / "records" / (row["id"] + ".json")
        path.write_text(json.dumps(row, indent=2), encoding="utf-8")

    def test_synthetic_host_schema_extension_and_maxlength(self):
        schema_path = self.host / "features/schema/v1/feature.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        schema["properties"]["limitations"] = {
            "type": "array", "items": {"type": "string", "minLength": 1}
        }
        schema["properties"]["project_milestone"] = {
            "type": "string", "minLength": 1, "maxLength": 80
        }
        schema_path.write_text(json.dumps(schema), encoding="utf-8")
        feature = self.example("feature")
        feature["limitations"] = ["No automatically synchronized external service"]
        feature["project_milestone"] = "Synthetic host milestone"
        self.put("features", feature)
        self.assertEqual(library.run(self.host, "build"), 0)
        self.assertEqual(library.run(self.host, "check"), 0)
        feature["project_milestone"] = "x" * 81
        self.put("features", feature)
        self.assertIn("text too long", " ".join(library.validate(self.host)[0]))

    def test_synthetic_populated_host_not_bound_to_default_counts(self):
        # Representative synthetic records: no actual adopter data or source repository.
        for i in range(1, 21):
            row = self.example("idea")
            row["id"] = f"IDEA-{i:06d}"
            row["title"] = f"Synthetic idea {i}"
            self.put("ideas", row)
        for i in range(1, 28):
            row = self.example("feature")
            row["id"] = f"FEAT-{i:06d}"
            row["title"] = f"Synthetic feature {i}"
            if i <= 12:
                row["implementation_status"] = "implemented"
                row["lifecycle_status"] = "implemented"
                row["evidence"] = [{
                    "kind": "implementation", "claim": "Synthetic code reference only",
                    "source_sha": "a" * 40, "source_path": "src/example.py",
                    "receipt": "Synthetic fixture, not evidence of implementation",
                }]
            elif i <= 14:
                row["implementation_status"] = "in_progress"
                row["lifecycle_status"] = "in_progress"
            if i % 2:
                row["idea_ids"] = [f"IDEA-{((i-1) % 20)+1:06d}"]
            self.put("features", row)
        self.assertEqual(library.run(self.host, "build"), 0)
        self.assertEqual(library.run(self.host, "check"), 0)
        problems, ideas, features = library.validate(self.host)
        self.assertEqual(problems, [])
        self.assertEqual((len(ideas), len(features)), (20, 27))

    def test_no_clobber_plan_on_existing_host(self):
        self.put("ideas", self.example("idea"))
        self.put("features", self.example("feature"))
        (self.host / "docs").mkdir()
        local = self.host / "docs/ADOPTION.md"
        local.write_text("HOST-OWNED", encoding="utf-8")
        before = local.read_bytes()
        record_before = (self.host / "ideas/records/IDEA-000001.json").read_bytes()
        result = adopter.plan(ROOT, self.host)
        actions = {r["path"]: r["action"] for r in result["entries"]}
        self.assertEqual(actions["docs/ADOPTION.md"], "REVIEW_LOCAL_DIFFERENCE")
        self.assertEqual(actions["ideas/records/.gitkeep"], "ADD")
        self.assertEqual(result["writes"], False)
        self.assertEqual(local.read_bytes(), before)
        self.assertEqual((self.host / "ideas/records/IDEA-000001.json").read_bytes(), record_before)

    def test_planner_includes_all_portable_regression_suites(self):
        expected = {
            "test_library.py",
            "test_one_way_boundary.py",
            "test_hardening.py",
            "test_adopter_profiles.py",
            "test_v002_six_team_repairs.py",
            "test_modularity_contract.py", "test_unicode_index_integrity.py",
        }
        listed = {
            p.name for p in adopter.candidates(ROOT)
            if p.parts[0] == "tests"
        }
        self.assertEqual(listed, expected)
        clean = self.root / "fresh-adopter"
        plan = adopter.plan(ROOT, clean)
        self.assertEqual(plan["status"], "NEW_DESTINATION")
        self.assertFalse(plan["writes"])
        self.assertIn(
            {"path": "tests/test_v002_six_team_repairs.py", "action": "ADD"},
            plan["entries"],
        )
        self.assertFalse(clean.exists())

    def test_documented_basic_copy_has_all_relative_links(self):
        for document in ("README.md", "docs/ADOPTION.md"):
            with self.subTest(document=document):
                text = (ROOT / document).read_text(encoding="utf-8")
                line = next(line for line in text.splitlines()
                            if "Copy " in line and "\x60ideas/\x60" in line)
                # The first sentence defines the basic copy inventory.
                inventory = re.findall(r"\x60([A-Za-z0-9_./-]+)\x60",
                                       line.split("Copy ", 1)[1].split(". ", 1)[0])
                dest = self.root / ("manual-" + Path(document).stem)
                dest.mkdir()
                for item in inventory:
                    src = ROOT / item
                    if src.is_dir():
                        shutil.copytree(src, dest / item)
                    else:
                        shutil.copy2(src, dest / item)
                for required in ("README.md", "LICENSE", "PROVENISTEM-LICENSE.md",
                                 "PROVENISTEM-NOTICE.md", "docs/LIFECYCLE.md",
                                 "docs/ISOLATION.md", "templates/idea.example.json",
                                 "templates/feature.example.json"):
                    self.assertTrue((dest / required).is_file(), required)
                self.assertEqual((dest / "LICENSE").read_bytes(),
                                 (ROOT / "LICENSE").read_bytes())
                for md in dest.rglob("*.md"):
                    for link in re.findall(r"\[[^\]]+\]\(([^)]+)\)",
                                           md.read_text(encoding="utf-8")):
                        if "://" in link or link.startswith("#"):
                            continue
                        target = (md.parent / link.split("#", 1)[0]).resolve()
                        self.assertTrue(target.is_relative_to(dest.resolve()))
                        self.assertTrue(target.is_file(), f"{md.name}: {link}")
                self.assertFalse((dest / "tools").exists())
                self.assertFalse((dest / "tests").exists())

    def test_planned_copy_contains_complete_portable_package(self):
        dest = self.root / "planned-copy"
        plan = adopter.plan(ROOT, dest)
        self.assertEqual(plan["status"], "NEW_DESTINATION")
        self.assertFalse(plan["writes"])
        self.assertFalse(dest.exists())
        expected = {"README.md", "LICENSE", "LIBRARY-AGENT-GUIDE.md",
                    "PROVENISTEM-LICENSE.md", "PROVENISTEM-NOTICE.md"}
        for folder in ("ideas", "features", "templates", "docs", "tools", "tests"):
            expected.update(p.relative_to(ROOT).as_posix() for p in (ROOT / folder).rglob("*")
                            if p.is_file() and "__pycache__" not in p.parts
                            and p.suffix != ".pyc")
        actual = {entry["path"] for entry in plan["entries"]}
        self.assertEqual(actual, expected)
        for entry in plan["entries"]:
            self.assertEqual(entry["action"], "ADD")
            target = dest / entry["path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / entry["path"], target)
        self.assertEqual((dest / "LICENSE").read_bytes(), (ROOT / "LICENSE").read_bytes())
        self.assertEqual(library.run(dest, "check"), 0)
        for md in dest.rglob("*.md"):
            for link in re.findall(r"\[[^\]]+\]\(([^)]+)\)",
                                   md.read_text(encoding="utf-8")):
                if "://" not in link and not link.startswith("#"):
                    self.assertTrue((md.parent / link.split("#", 1)[0]).is_file(),
                                    f"{md.name}: {link}")

    def test_incomplete_source_basic_inventory_is_blocked(self):
        required = ("LICENSE", "PROVENISTEM-LICENSE.md", "PROVENISTEM-NOTICE.md",
                    "README.md", "LIBRARY-AGENT-GUIDE.md",
                    "ideas/INDEX.md", "ideas/README.md",
                    "ideas/schema/v1/idea.schema.json", "ideas/records/.gitkeep",
                    "features/INDEX.md", "features/README.md",
                    "features/schema/v1/feature.schema.json", "features/records/.gitkeep",
                    "templates/idea.example.json", "templates/feature.example.json",
                    "docs/ADOPTION.md", "docs/ISOLATION.md", "docs/LIFECYCLE.md",
                    "docs/ONE-WAY-BOUNDARY.md", "docs/PROVENANCE.md",
                    "docs/PORTABILITY-AND-MODULE-CONTRACT.md",
                    "docs/PORTABILITY-AND-MODULE-CONTRACT.json", "docs/PRODUCT-SCOPE-LOCK.md")
        source = self.root / "source-basic"
        shutil.copytree(ROOT, source)
        dest = self.root / "destination-basic"
        dest.mkdir()
        sentinel = dest / "owner.txt"
        sentinel.write_bytes(b"HOST")
        for relative in required:
            path = source / relative
            original = path.read_bytes()
            path.unlink()
            for wrong_type in (False, True):
                with self.subTest(relative=relative, wrong_type=wrong_type):
                    if wrong_type:
                        path.mkdir()
                    before = {p.relative_to(source): p.read_bytes()
                              for p in source.rglob("*") if p.is_file()}
                    output = io.StringIO()
                    with contextlib.redirect_stdout(output):
                        code = adopter.main([str(dest), "--source", str(source)])
                    result = json.loads(output.getvalue())
                    try:
                        self.assertEqual(code, 2)
                        self.assertEqual(result["status"], "BLOCKED")
                        self.assertFalse(result["writes"])
                        self.assertIn(relative, result["error"])
                        self.assertNotIn("entries", result)
                        self.assertEqual(sentinel.read_bytes(), b"HOST")
                        self.assertEqual(list(dest.iterdir()), [sentinel])
                        self.assertEqual(before, {p.relative_to(source): p.read_bytes()
                                                  for p in source.rglob("*") if p.is_file()})
                    finally:
                        if wrong_type:
                            path.rmdir()
            path.write_bytes(original)

    def test_incomplete_source_optional_inventory_is_blocked(self):
        source = self.root / "source-optional"
        shutil.copytree(ROOT, source)
        dest = self.root / "destination-optional"
        paths = [p for group in ("tools", "tests") for p in (source / group).iterdir()
                 if p.is_file() and p.suffix == ".py"]
        self.assertEqual(len(paths), 10)
        for path in paths:
            relative = path.relative_to(source).as_posix()
            original = path.read_bytes()
            path.unlink()
            for wrong_type in (False, True):
                with self.subTest(relative=relative, wrong_type=wrong_type):
                    if wrong_type:
                        path.mkdir()
                    output = io.StringIO()
                    with contextlib.redirect_stdout(output):
                        code = adopter.main([str(dest), "--source", str(source)])
                    result = json.loads(output.getvalue())
                    try:
                        self.assertEqual(code, 2)
                        self.assertEqual(result["status"], "BLOCKED")
                        self.assertFalse(result["writes"])
                        self.assertIn(relative, result["error"])
                        self.assertNotIn("entries", result)
                        self.assertFalse(dest.exists())
                    finally:
                        if wrong_type:
                            path.rmdir()
            path.write_bytes(original)

    def test_source_profiles_preserve_complete_copy_sets(self):
        source = self.root / "source-profiles"
        shutil.copytree(ROOT, source)
        dest = self.root / "destination-profiles"
        def planned(profile=None):
            output = io.StringIO()
            args = [str(dest), "--source", str(source)]
            if profile is not None:
                args.extend(["--profile", profile])
            with contextlib.redirect_stdout(output):
                code = adopter.main(args)
            self.assertFalse(dest.exists())
            result = json.loads(output.getvalue())
            self.assertFalse(result["writes"])
            return code, result

        for profile, count in ((None, 33), ("full", 33),
                               ("tools", 26), ("basic", 23)):
            with self.subTest(profile=profile):
                code, result = planned(profile)
                self.assertEqual(code, 0)
                self.assertEqual(result["status"], "NEW_DESTINATION")
                entries = result["entries"]
                self.assertEqual(len(entries), count)
                self.assertTrue(all(e["action"] == "ADD" for e in entries))
                paths = {e["path"] for e in entries}
                self.assertIn("LICENSE", paths)
                self.assertEqual(any(p.startswith("tools/") for p in paths), count >= 26)
                self.assertEqual(any(p.startswith("tests/") for p in paths), count == 33)
        shutil.rmtree(source / "tests")
        self.assertEqual(len(planned()[1]["entries"]), 26)
        code, result = planned("full")
        self.assertEqual((code, result["status"]), (2, "BLOCKED"))
        self.assertIn("tests/", result["error"])
        self.assertNotIn("entries", result)
        shutil.rmtree(source / "tools")
        self.assertEqual(len(planned()[1]["entries"]), 23)
        for profile in ("tools", "full"):
            code, result = planned(profile)
            self.assertEqual((code, result["status"]), (2, "BLOCKED"))
            self.assertNotIn("entries", result)

    def test_auto_profile_rejects_present_incomplete_groups(self):
        source = self.root / "source-groups"
        shutil.copytree(ROOT, source)
        dest = self.root / "destination-groups"
        shutil.rmtree(source / "tools")
        # A test-bearing source must also contain the helper profile.
        with self.assertRaisesRegex(ValueError, "tools/"):
            adopter.plan(source, dest)
        shutil.rmtree(source / "tests")
        for group in ("tools", "tests"):
            with self.subTest(group=group):
                path = source / group
                path.write_bytes(b"NOT A DIRECTORY")
                with self.assertRaisesRegex(ValueError, "required source file"):
                    adopter.plan(source, dest)
                self.assertEqual(path.read_bytes(), b"NOT A DIRECTORY")
                path.unlink()
        self.assertFalse(dest.exists())

    def test_new_destination_below_file_is_blocked(self):
        parent = self.root / "host-file"
        parent.write_bytes(b"HOST")
        for dest in (parent / "provenistem", parent / "missing" / "provenistem"):
            with self.subTest(dest=dest):
                with self.assertRaisesRegex(ValueError, "ancestor is not a directory"):
                    adopter.plan(ROOT, dest)
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    self.assertEqual(adopter.main([str(dest), "--source", str(ROOT)]), 2)
                result = json.loads(output.getvalue())
                self.assertEqual(result["status"], "BLOCKED")
                self.assertFalse(result["writes"])
                self.assertIn(str(parent), result["error"])
                self.assertNotIn("entries", result)
                self.assertEqual(parent.read_bytes(), b"HOST")
                self.assertFalse(dest.exists())

    def test_new_destination_below_missing_directories_is_available(self):
        dest = self.root / "absent" / "nested" / "provenistem"
        result = adopter.plan(ROOT, dest)
        self.assertEqual(result["status"], "NEW_DESTINATION")
        self.assertFalse(result["writes"])
        self.assertTrue(result["entries"])
        self.assertTrue(all(entry["action"] == "ADD" for entry in result["entries"]))
        self.assertFalse((self.root / "absent").exists())

    def test_existing_destination_blocked_intermediates(self):
        for relative in ("ideas", "features", "templates", "ideas/schema",
                         "features/records", "docs", "tools", "tests"):
            with self.subTest(relative=relative):
                dest = self.root / ("blocked-" + relative.replace("/", "-"))
                blocker = dest / relative
                blocker.parent.mkdir(parents=True)
                blocker.write_bytes(b"HOST")
                before = {p.relative_to(dest): p.read_bytes()
                          for p in dest.rglob("*") if p.is_file()}
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    code = adopter.main([str(dest), "--source", str(ROOT)])
                result = json.loads(output.getvalue())
                self.assertEqual(code, 2)
                self.assertEqual(result["status"], "BLOCKED")
                self.assertFalse(result["writes"])
                self.assertIn(str(blocker), result["error"])
                self.assertNotIn("entries", result)
                self.assertEqual(before, {p.relative_to(dest): p.read_bytes()
                                         for p in dest.rglob("*") if p.is_file()})

    def test_existing_destination_missing_intermediates_allowed(self):
        dest = self.root / "empty-existing"
        dest.mkdir()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(adopter.main([str(dest), "--source", str(ROOT)]), 0)
        result = json.loads(output.getvalue())
        self.assertEqual(result["status"], "EXISTING_DESTINATION")
        self.assertFalse(result["writes"])
        self.assertTrue(result["entries"])
        self.assertTrue(all(e["action"] == "ADD" for e in result["entries"]))
        self.assertEqual(list(dest.iterdir()), [])

    def test_existing_destination_leaf_directory_conflict_unchanged(self):
        dest = self.root / "leaf-conflict"
        (dest / "LICENSE").mkdir(parents=True)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(adopter.main([str(dest), "--source", str(ROOT)]), 1)
        result = json.loads(output.getvalue())
        self.assertEqual(result["status"], "EXISTING_DESTINATION")
        self.assertFalse(result["writes"])
        self.assertIn({"path": "LICENSE", "action": "CONFLICT_DIRECTORY"},
                      result["entries"])
        self.assertEqual(list(dest.iterdir()), [dest / "LICENSE"])

    def test_clean_host_plan_never_writes(self):
        dest = self.root / "brand-new-root"
        result = adopter.plan(ROOT, dest)
        self.assertEqual(result["status"], "NEW_DESTINATION")
        self.assertFalse(result["writes"])
        self.assertFalse(dest.exists())
        self.assertTrue(any(x["path"] == "tools/library.py" for x in result["entries"]))

    def test_existing_symlink_cannot_be_planned_over(self):
        replacement = self.root / "external"
        replacement.mkdir()
        target = self.host / "templates"
        try:
            target.symlink_to(replacement, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(str(exc))
        with self.assertRaises(ValueError):
            adopter.plan(ROOT, self.host)

    def test_indexes_have_exact_lf_bytes_after_build(self):
        row = self.example("idea")
        row["title"] = "Synthetic \u00e9vidence example"
        self.put("ideas", row)
        self.assertEqual(library.run(self.host, "build"), 0)
        for section in ("ideas", "features"):
            raw = (self.host / section / "INDEX.md").read_bytes()
            self.assertTrue(raw.endswith(b"\n"))
            self.assertNotIn(b"\r", raw, "Index must use LF, not platform CRLF")

    def test_schema_unsupported_keyword_is_still_rejected(self):
        schema_path = self.host / "features/schema/v1/feature.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        schema["properties"]["title"]["if"] = {"minLength": 10}
        schema_path.write_text(json.dumps(schema), encoding="utf-8")
        self.assertIn("unsupported schema keyword if", " ".join(library.validate(self.host)[0]))

    def test_empty_host_fixture_is_supported(self):
        problems, ideas, features = library.validate(self.host)
        self.assertEqual(problems, [])
        self.assertEqual(len(ideas) + len(features), 0)
        self.assertEqual(library.run(self.host, "check"), 0)


    def test_legal_notice_tampering_blocks_all_profiles(self):
        source = self.root / "source-legal"
        shutil.copytree(ROOT, source)
        host = self.root / "legal-host"
        host.mkdir()
        sentinel = host / "LICENSE"
        sentinel.write_bytes(b"HOST OWNED")
        for name in adopter.LICENSE_DIGESTS:
            path = source / name
            original = path.read_bytes()
            try:
                path.write_bytes(original + b"tampered")
                for profile in adopter.PROFILES:
                    with self.subTest(name=name, profile=profile):
                        with self.assertRaisesRegex(ValueError, name):
                            adopter.plan(source, host, profile)
                        self.assertEqual(sentinel.read_bytes(), b"HOST OWNED")
                        self.assertEqual(list(host.iterdir()), [sentinel])
            finally:
                path.write_bytes(original)

    def test_legal_upgrade_plan_preserves_host_notices_and_records(self):
        host = self.host
        self.put("ideas", self.example("idea"))
        (host / "LICENSE").write_bytes((ROOT / "LICENSE").read_bytes())
        (host / "PROVENISTEM-NOTICE.md").write_bytes(b"HOST OWNED NOTICE")
        before = {p.relative_to(host): p.read_bytes()
                  for p in host.rglob("*") if p.is_file()}
        for profile in adopter.PROFILES:
            with self.subTest(profile=profile):
                result = adopter.plan(ROOT, host, profile)
                actions = {e["path"]: e["action"] for e in result["entries"]}
                self.assertFalse(result["writes"])
                self.assertEqual(actions["LICENSE"], "SAME")
                self.assertEqual(actions["PROVENISTEM-LICENSE.md"], "ADD")
                self.assertEqual(actions["PROVENISTEM-NOTICE.md"], "REVIEW_LOCAL_DIFFERENCE")
                self.assertEqual(before, {p.relative_to(host): p.read_bytes()
                                          for p in host.rglob("*") if p.is_file()})

    def test_context_is_excluded_from_all_copy_profiles_and_host_preserved(self):
        source = self.root / "context-source"
        shutil.copytree(ROOT, source)
        self.put("ideas", self.example("idea"))
        for root, marker in ((source, b"SYNTHETIC SOURCE CONTEXT"),
                             (self.host, b"SYNTHETIC HOST CONTEXT")):
            path = root / "context/ideas/IDEA-000001.md"
            path.parent.mkdir(parents=True)
            path.write_bytes(marker)
            (root / "context/README.md").write_bytes(marker)
        def snapshot(root):
            return {p.relative_to(root): p.read_bytes()
                    for p in root.rglob("*") if p.is_file()}
        before_source, before_host = snapshot(source), snapshot(self.host)
        for profile, count in (("basic", 23), ("tools", 26), ("full", 33), ("auto", 33)):
            with self.subTest(profile=profile):
                files = adopter.candidates(source, profile)
                self.assertEqual(len(files), count)
                self.assertFalse(any(p.parts[0] == "context" for p in files))
                for dest in (self.host, self.root / "not-created"):
                    result = adopter.plan(source, dest, profile)
                    self.assertFalse(result["writes"])
                    self.assertFalse(any(e["path"].startswith("context/")
                                         for e in result["entries"]))
                self.assertEqual(snapshot(source), before_source)
                self.assertEqual(snapshot(self.host), before_host)
                self.assertFalse((self.root / "not-created").exists())

    def test_context_host_collision_does_not_change_adoption_plan(self):
        before = adopter.plan(ROOT, self.host)
        path = self.host / "context"
        path.write_bytes(b"SYNTHETIC UNRELATED HOST FILE")
        for profile in adopter.PROFILES:
            result = adopter.plan(ROOT, self.host, profile)
            self.assertFalse(result["writes"])
            self.assertFalse(any(e["path"].startswith("context")
                                 for e in result["entries"]))
        self.assertEqual(adopter.plan(ROOT, self.host), before)
        self.assertEqual(path.read_bytes(), b"SYNTHETIC UNRELATED HOST FILE")


    def test_priority_host_input_isolation_all_profiles(self):
        source = self.root / "source"
        shutil.copytree(ROOT, source, ignore=shutil.ignore_patterns("__pycache__"))
        for base in (source, self.host):
            folder = base / "prioritization"
            folder.mkdir()
            (folder / "assessments.json").write_bytes(b"SYNTHETIC HOST-OWNED DATA")
        for profile in adopter.PROFILES:
            result = adopter.plan(source, self.host, profile)
            self.assertFalse(result["writes"])
            self.assertFalse(any(e["path"].startswith("prioritization")
                                 for e in result["entries"]))
        for base in (source, self.host):
            self.assertEqual((base / "prioritization/assessments.json").read_bytes(),
                             b"SYNTHETIC HOST-OWNED DATA")



    def test_capture_namespace_is_host_owned_for_all_profiles(self):
        source = self.root / "capture-source"
        shutil.copytree(ROOT, source, ignore=shutil.ignore_patterns("__pycache__"))
        for base, marker in ((source, b"synthetic source"), (self.host, b"synthetic host")):
            folder = base / "capture"
            folder.mkdir()
            (folder / "proposal.json").write_bytes(marker)
        for profile, count in (("basic", 23), ("tools", 26), ("full", 33), ("auto", 33)):
            self.assertEqual(len(adopter.candidates(source, profile)), count)
            result = adopter.plan(source, self.host, profile)
            self.assertFalse(result["writes"])
            self.assertFalse(any(e["path"].startswith("capture") for e in result["entries"]))
        self.assertEqual((source / "capture/proposal.json").read_bytes(), b"synthetic source")
        self.assertEqual((self.host / "capture/proposal.json").read_bytes(), b"synthetic host")



    def test_search_uses_existing_profiles_and_ignores_host_packets(self):
        self.put("ideas", self.example("idea"))
        for namespace, filename in (("capture", "proposal.json"), ("prioritization", "assessments.json")):
            folder = self.host / namespace
            folder.mkdir()
            (folder / filename).write_text("SYNTHETIC HOST-OWNED NOT A SEARCH SOURCE", encoding="utf-8")
        before = {p.relative_to(self.host): p.read_bytes()
                  for p in self.host.rglob("*") if p.is_file()}
        args = library.argparse.Namespace(term=["synthetic"], phrase=None, field=None, filter=None, id=None,
                                         sort=None, direction=None, categories=False, excerpt=False,
                                         include_context=False, limit=None, offset=None, expect_basis=None,
                                         expect_query=None, source_sha=None, match=None, format="json")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(library.search(self.host, args, library.argparse.ArgumentParser()), 0)
        self.assertEqual(json.loads(output.getvalue())["results"], [])
        for profile, count in (("basic", 23), ("tools", 26), ("full", 33), ("auto", 33)):
            files = adopter.candidates(ROOT, profile)
            self.assertEqual(len(files), count)
            self.assertFalse(any("search" in p.parts for p in files))
            self.assertEqual("tools/library.py" in {p.as_posix() for p in files}, profile != "basic")
            self.assertFalse(adopter.plan(ROOT, self.host, profile)["writes"])
        self.assertEqual({p.relative_to(self.host): p.read_bytes()
                          for p in self.host.rglob("*") if p.is_file()}, before)



    def test_compare_explicit_host_extensions_and_existing_profiles(self):
        import subprocess
        before = self.root / "before"
        shutil.copytree(self.host, before)
        schema_path = self.host / "ideas/schema/v1/idea.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        schema["properties"]["host_data"] = {}
        schema_path.write_text(json.dumps(schema), encoding="utf-8")
        row = self.example("idea")
        self.put("ideas", row)
        row["host_data"] = {"a/b~c": [True, None, 1]}
        self.put("ideas", row)
        (before / "ideas/records" / (row["id"] + ".json")).write_text(json.dumps(self.example("idea")), encoding="utf-8")
        cmd = [sys.executable, str(ROOT / "tools/library.py"), "compare", "--before-root", str(before),
               "--after-root", str(self.host), "--format", "json"]
        failure = subprocess.run(cmd, capture_output=True)
        self.assertEqual(failure.returncode, 1)
        self.assertEqual(failure.stdout, b"")
        ok = subprocess.run(cmd + ["--allow-schema-drift", "--details"], capture_output=True)
        self.assertEqual(ok.returncode, 0, ok.stderr.decode("utf-8", errors="replace"))
        report = json.loads(ok.stdout)
        self.assertEqual(report["schema_comparison"]["idea"]["classification"], "compatible_drift")
        self.assertEqual(report["results"][0]["domains"], ["extensions"])
        self.assertEqual(report["results"][0]["field_changes"][0]["path"], "/host_data")
        for profile, count in (("basic", 23), ("tools", 26), ("full", 33), ("auto", 33)):
            self.assertEqual(len(adopter.candidates(ROOT, profile)), count)
            self.assertFalse(adopter.plan(ROOT, self.host, profile)["writes"])


    def test_compare_extension_exact_numbers_null_empty_and_pointer(self):
        import subprocess
        before = self.root / "before"
        path = self.host / "ideas/schema/v1/idea.schema.json"
        schema = json.loads(path.read_text(encoding="utf-8"))
        schema["properties"]["a/b~c"] = {}
        schema["properties"]["other"] = {}
        path.write_text(json.dumps(schema), encoding="utf-8")
        shutil.copytree(self.host, before)
        row = self.example("idea")
        row["a/b~c"] = None
        row["other"] = []
        (before / "ideas/records" / (row["id"] + ".json")).write_text(json.dumps(row), encoding="utf-8")
        row["a/b~c"] = True
        row["other"] = 1
        self.put("ideas", row)
        cmd = [sys.executable, str(ROOT / "tools/library.py"), "compare", "--before-root", str(before),
               "--after-root", str(self.host), "--details", "--format", "json"]
        result = subprocess.run(cmd, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", errors="replace"))
        changes = {f["path"]: f for f in json.loads(result.stdout)["results"][0]["field_changes"]}
        self.assertEqual(changes["/a~1b~0c"]["before"]["state"], "null")
        self.assertEqual(changes["/a~1b~0c"]["after"]["type"], "boolean")
        self.assertEqual(changes["/other"]["before"]["state"], "empty")
        self.assertEqual(changes["/other"]["after"]["type"], "number")


    def test_history_existing_profiles_and_host_preservation(self):
        self.put("ideas", self.example("idea"))
        folder = self.host / "capture"
        folder.mkdir()
        (folder / "proposal.json").write_text("Synthetic host-owned data", encoding="utf-8")
        before = {p.relative_to(self.host): p.read_bytes() for p in self.host.rglob("*") if p.is_file()}
        descriptor = json.dumps({"root": str(self.host)})
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(library.history(["--snapshot", descriptor, "--snapshot", descriptor,
                                              "--include-unchanged", "--format", "json"]), 0)
        self.assertEqual(json.loads(output.getvalue())["results"][0]["classification"], "unchanged")
        for profile, count in (("basic", 23), ("tools", 26), ("full", 33), ("auto", 33)):
            self.assertEqual(len(adopter.candidates(ROOT, profile)), count)
            self.assertFalse(adopter.plan(ROOT, self.host, profile)["writes"])
        self.assertEqual({p.relative_to(self.host): p.read_bytes() for p in self.host.rglob("*") if p.is_file()}, before)


    def test_traceability_existing_profiles_and_host_preservation(self):
        idea = self.example("idea")
        feature = self.example("feature")
        feature["idea_ids"] = [idea["id"]]
        self.put("ideas", idea)
        self.put("features", feature)
        packet = self.host / "capture/proposal.json"
        packet.parent.mkdir(parents=True)
        packet.write_text("Synthetic host-owned proposal.", encoding="utf-8")

        def snapshot(root):
            return {p.relative_to(root): p.read_bytes()
                    for p in root.rglob("*") if p.is_file()}

        before = snapshot(self.host)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(library.traceability(
                ["--root", str(self.host), "--format", "json"]), 0)
        report = json.loads(output.getvalue())
        self.assertEqual([row["id"] for row in report["features"]], [feature["id"]])
        self.assertEqual(snapshot(self.host), before)

        self.assertNotIn(Path("tools/library.py"), adopter.candidates(ROOT, "basic"))
        for profile, count in (("tools", 26), ("full", 33), ("auto", 33)):
            with self.subTest(profile=profile):
                files = adopter.candidates(ROOT, profile)
                self.assertEqual(len(files), count)
                self.assertIn(Path("tools/library.py"), files)
                self.assertFalse(adopter.plan(ROOT, self.host, profile)["writes"])
        self.assertEqual(snapshot(self.host), before)


if __name__ == "__main__":
    unittest.main()
