"""Portable v0.0.2 offline negative tests. No release or external trust claims."""
import contextlib
import io
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import library


class HardeningTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "host"
        for kind, singular in (("ideas", "idea"), ("features", "feature")):
            (self.root / kind / "records").mkdir(parents=True)
            schema = self.root / kind / "schema" / "v1"
            schema.mkdir(parents=True)
            src = ROOT / kind / "schema" / "v1" / (singular + ".schema.json")
            (schema / src.name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
            (self.root / kind / "INDEX.md").write_text(
                library.index(kind, {}), encoding="utf-8")

    def example(self, kind):
        return json.loads((ROOT / "templates" / (kind + ".example.json")).read_text(encoding="utf-8"))

    def write(self, kind, row):
        (self.root / kind / "records" / (row["id"] + ".json")).write_text(
            json.dumps(row, indent=2) + "\n", encoding="utf-8")

    def test_baseline_still_valid(self):
        self.assertEqual(library.run(ROOT, "check"), 0)

    def test_roundtrip(self):
        self.write("ideas", self.example("idea"))
        feature = self.example("feature")
        feature["idea_ids"] = ["IDEA-000001"]
        self.write("features", feature)
        self.assertEqual(library.run(self.root, "build"), 0)
        self.assertEqual(library.run(self.root, "check"), 0)

    def test_bad_idea_types_fail_without_exception(self):
        for field, bad in (
            ("lifecycle_status", ["adopted"]),
            ("testing", ["tested"]),
            ("related_ideas", 42),
            ("evidence", ["not-an-object"]),
        ):
            with self.subTest(field=field):
                row = self.example("idea")
                row[field] = bad
                self.write("ideas", row)
                errors, _, _ = library.validate(self.root)
                self.assertTrue(any("expected " in e for e in errors), errors)

    def test_bad_feature_types_fail_without_exception(self):
        for field, bad in (
            ("idea_ids", 42),
            ("testing", ["tested"]),
            ("evidence", ["not-an-object"]),
        ):
            with self.subTest(field=field):
                row = self.example("feature")
                row[field] = bad
                self.write("features", row)
                errors, _, _ = library.validate(self.root)
                self.assertTrue(any("expected " in e for e in errors), errors)

    def test_premature_outcome_rejected(self):
        for kind in ("idea", "feature"):
            with self.subTest(kind=kind):
                row = self.example(kind)
                row["testing"] = {"status": "planned", "outcome": "pass", "refs": ["claim"]}
                self.write(kind + "s", row)
                errors, _, _ = library.validate(self.root)
                self.assertIn("premature testing outcome", " ".join(errors))

    def test_unsupported_schema_keywords_rejected(self):
        for kind, singular, keyword, value in (
            ("ideas", "idea", "$ref", "https://untrusted.invalid/schema.json"),
            ("features", "feature", "oneOf", [{"minLength": 4}]),
        ):
            with self.subTest(keyword=keyword):
                p = self.root / kind / "schema" / "v1" / (singular + ".schema.json")
                spec = json.loads(p.read_text(encoding="utf-8"))
                if kind == "ideas":
                    spec[keyword] = value
                else:
                    spec["properties"]["title"][keyword] = value
                p.write_text(json.dumps(spec), encoding="utf-8")
                errors, _, _ = library.validate(self.root)
                self.assertIn("unsupported schema keyword " + keyword, " ".join(errors))

    def test_evidence_paths_reject_windows_drives_controls_and_traversal(self):
        for value in ("C:secret", "C:/secret", "foo:bar", "../outside",
                      "a//b", "a\\b", "x\nname", "x?name", "/etc/passwd"):
            with self.subTest(value=value):
                self.assertFalse(library.safe_repo_path(value))
        self.assertTrue(library.safe_repo_path("src/examples/Example File.md"))

    def _link_or_skip(self, path, target):
        try:
            path.symlink_to(target)
        except (OSError, NotImplementedError) as exc:
            self.skipTest("symlinks unavailable here: " + str(exc))

    def test_build_rejects_symlinked_index_without_overwriting_target(self):
        target = Path(self.temp.name) / "external-index.md"
        target.write_text("UNCHANGED", encoding="utf-8")
        p = self.root / "ideas/INDEX.md"
        p.unlink()
        self._link_or_skip(p, target)
        self.assertEqual(library.run(self.root, "build"), 1)
        self.assertEqual(target.read_text(encoding="utf-8"), "UNCHANGED")

    def test_rejects_symlink_record(self):
        target = Path(self.temp.name) / "external-record.json"
        target.write_text(json.dumps(self.example("idea")), encoding="utf-8")
        self._link_or_skip(self.root / "ideas/records/IDEA-000001.json", target)
        errors, _, _ = library.validate(self.root)
        self.assertIn("symlink record entry forbidden", " ".join(errors))

    def test_rejects_schema_symlink_before_open(self):
        target = Path(self.temp.name) / "external-schema.json"
        target.write_text("not a JSON schema", encoding="utf-8")
        p = self.root / "ideas/schema/v1/idea.schema.json"
        p.unlink()
        self._link_or_skip(p, target)
        errors, _, _ = library.validate(self.root)
        self.assertIn("symlink component forbidden", " ".join(errors))

    def test_oversized_record_rejected(self):
        row = self.example("idea")
        row["summary"] = "X" * (library.MAX_RECORD_BYTES + 1)
        self.write("ideas", row)
        errors, _, _ = library.validate(self.root)
        self.assertIn("oversize record", " ".join(errors))

    def test_nonfinite_json_constant_rejected(self):
        path = self.root / "ideas/records/IDEA-000001.json"
        path.write_text('{"id":"IDEA-000001","title":NaN}', encoding="utf-8")
        errors, _, _ = library.validate(self.root)
        self.assertIn("bad JSON", " ".join(errors))

    def test_schema_maxlength_bad_contract_is_rejected(self):
        p = self.root / "features/schema/v1/feature.schema.json"
        spec = json.loads(p.read_text(encoding="utf-8"))
        spec["properties"]["title"]["minLength"] = 10
        spec["properties"]["title"]["maxLength"] = 2
        p.write_text(json.dumps(spec), encoding="utf-8")
        errors, _, _ = library.validate(self.root)
        self.assertIn("maxLength below minLength", " ".join(errors))

    def test_markdown_title_is_escaped_as_data(self):
        tick = chr(96)
        raw = "[Click](https://example.invalid) *bold* " + tick + "code" + tick
        rendered = library.index("ideas", {
            "IDEA-000001": {"title": raw, "lifecycle_status": "captured",
                            "implementation_status": "not_planned"}
        })
        self.assertNotIn(raw, rendered)
        self.assertIn(r"\[Click\]\(https://example.invalid\)", rendered)
        self.assertIn(r"\*bold\*", rendered)
        self.assertIn("\\" + tick + "code" + "\\" + tick, rendered)



    def priority_bad_input(self, raw):
        folder = self.root / "prioritization"
        folder.mkdir(exist_ok=True)
        path = folder / "assessments.json"
        path.write_bytes(raw)
        before = {p.relative_to(self.root): p.read_bytes()
                  for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(library.prioritize(self.root), 1)
        self.assertEqual(before, {p.relative_to(self.root): p.read_bytes()
                                 for p in self.root.rglob("*") if p.is_file()})

    def priority_document(self):
        return {"schema_version": 1, "basis": library.priority_catalog(self.root)[0],
                "weights": dict(library.PRIORITY_WEIGHTS), "assessments": []}

    def test_priority_rejects_invalid_json_and_weights(self):
        for raw in (b'{"schema_version":1,"schema_version":2}', b'{"x":NaN}',
                    b'"\xff"', b'"\x00"', b'[' * 110 + b']' * 110,
                    b'{"x":"\\ud800"}', b'{}', b'\xef\xbb\xbf{}'):
            with self.subTest(raw=raw[:40]):
                self.priority_bad_input(raw)
        for bad in (-1, 101, True, 48.0):
            doc = self.priority_document()
            doc["weights"]["importance"] = bad
            self.priority_bad_input(json.dumps(doc).encode("utf-8"))

    def test_priority_rejects_invalid_or_duplicate_dependencies(self):
        row = self.example("idea")
        self.write("ideas", row)
        doc = self.priority_document()
        ident = row["id"]
        entry = {"idea_id": ident, "assessment_status": "draft", "disposition": "active",
                 "importance": "high", "urgency": "moderate", "foundational_value": "major",
                 "complexity": "medium", "risk": "low", "readiness": "ready", "confidence": "high",
                 "prerequisites": [], "external_blockers": [], "unresolved_material_risk": False,
                 "reasoning": {k: "Synthetic rationale" for k in library.PRIORITY_REASON_KEYS},
                 "source_references": [f"ideas/records/{ident}.json"]}
        for targets in ([ident], ["IDEA-999999"], ["../outside"], [ident, ident]):
            entry["prerequisites"] = targets
            doc["assessments"] = [entry]
            self.priority_bad_input(json.dumps(doc).encode("utf-8"))
        entry["prerequisites"] = []
        doc["assessments"] = [entry, entry]
        self.priority_bad_input(json.dumps(doc).encode("utf-8"))
        doc["assessments"] = [entry]
        entry["risk"] = []
        self.priority_bad_input(json.dumps(doc).encode("utf-8"))
        entry["risk"] = "low"
        entry["source_references"] = ["../outside"]
        self.priority_bad_input(json.dumps(doc).encode("utf-8"))

    def test_priority_oversize_and_wrong_type(self):
        self.priority_bad_input(b"x" * (library.PRIORITY_MAX_BYTES + 1))
        path = self.root / "prioritization/assessments.json"
        path.unlink()
        path.mkdir()
        self.assertEqual(library.prioritize(self.root), 1)
        self.assertTrue(path.is_dir())

    def test_priority_catalog_rejects_linked_ancestor(self):
        # The root itself is a regular directory reached through a linked
        # ancestor. The existing default validator is intentionally unchanged.
        outer = Path(self.temp.name)
        target = outer / "target"
        target.mkdir()
        actual = target / "catalog"
        self.root.rename(actual)
        link = outer / "linked"
        try:
            link.symlink_to(target, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("directory symlinks unavailable")
        self.assertEqual(library.prioritize(link / "catalog"), 1)
        self.assertEqual(library.prioritize(actual, basis_only=True), 0)
        self.assertTrue(actual.is_dir())

    def test_priority_linked_input_rejected(self):
        folder = self.root / "prioritization"
        folder.mkdir()
        outside = Path(self.temp.name) / "outside.json"
        outside.write_text("{}", encoding="utf-8")
        path = folder / "assessments.json"
        try:
            path.hardlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("hard links unavailable")
        self.assertEqual(library.prioritize(self.root), 1)
        self.assertEqual(outside.read_text(encoding="utf-8"), "{}")



    def capture_doc(self):
        return {"schema_version": 1,
                "basis": dict(library.priority_catalog(self.root)[0], target_kind="local"),
                "sources": [{"id": "S000001", "kind": "document", "description": "Synthetic",
                             "locator": None, "attribution": "unknown"}], "items": []}

    def capture_row(self):
        return {"id": "C000001", "classification": "new_idea", "source_ids": ["S000001"],
                "match_disposition": "new", "candidate_ids": [], "target_id": "IDEA-000001",
                "summary": "Synthetic proposal", "rationale": "Synthetic reason", "uncertainties": [],
                "review_state": "retain", "operation": "create_idea", "payload": {"record": self.example("idea")}}

    def capture_bad(self, raw):
        path = self.root / "capture/proposal.json"
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(raw)
        before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(library.capture(self.root, "json"), 1)
        self.assertEqual(before, {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_capture_malformed_and_resource_limits(self):
        for raw in (b'{"x":1,"x":2}', b'{"x":NaN}', b'"\xff"', b'"\x00"',
                    b'{"x":"\\ud800"}', b'\xef\xbb\xbf{}', b'{}\r',
                    b'[' * 100 + b']' * 100, b'x' * (library.CAPTURE_MAX_BYTES + 1)):
            with self.subTest(raw=raw[:25]):
                self.capture_bad(raw)
        for field, value in (("schema_version", True), ("schema_version", 2),
                             ("sources", [{}] * 129), ("items", [{}] * 257)):
            doc = self.capture_doc()
            doc[field] = value
            self.capture_bad(json.dumps(doc).encode())
        doc = self.capture_doc()
        doc["sources"][0]["description"] = "x" * (library.CAPTURE_MAX_TEXT + 1)
        self.capture_bad(json.dumps(doc).encode())

    def test_capture_strict_operations_and_protected_fields(self):
        for field, value in (("source_ids", ["S000002"]), ("target_id", "../outside"),
                             ("target_id", "IDEA-１２３４５６"), ("operation", "apply"),
                             ("classification", []), ("review_state", "approved"),
                             ("match_disposition", "unresolved"), ("unknown", True)):
            doc = self.capture_doc()
            row = self.capture_row()
            row[field] = value
            doc["items"] = [row]
            self.capture_bad(json.dumps(doc).encode())
        for field, value in (("lifecycle_status", "adopted"), ("implementation_status", "implemented"),
                             ("testing", {"status": "tested", "outcome": "pass"}), ("importance", "high"),
                             ("evidence", [{"claim": "fabricated"}]), ("decision", {})):
            doc = self.capture_doc()
            row = self.capture_row()
            row["payload"]["record"][field] = value
            doc["items"] = [row]
            self.capture_bad(json.dumps(doc).encode())
        self.write("ideas", self.example("idea"))
        for field in ("id", "origin", "decision", "testing", "evidence", "importance", "implementation_status"):
            doc = self.capture_doc()
            row = self.capture_row()
            row.update(match_disposition="refinement", candidate_ids=["IDEA-000001"],
                       operation="refine_record", payload={"fields": {field: "invalid"}})
            doc["items"] = [row]
            self.capture_bad(json.dumps(doc).encode())

    def test_capture_duplicate_ids_and_creation_collision(self):
        doc = self.capture_doc()
        row = self.capture_row()
        doc["items"] = [row, row]
        self.capture_bad(json.dumps(doc).encode())
        doc["items"] = [row, dict(row, id="C000002")]
        self.capture_bad(json.dumps(doc).encode())
        doc["items"] = [row]
        doc["sources"] *= 2
        self.capture_bad(json.dumps(doc).encode())
        self.write("ideas", self.example("idea"))
        doc = self.capture_doc()
        doc["items"] = [row]
        self.capture_bad(json.dumps(doc).encode())

    def test_capture_unsafe_paths_and_ancestor(self):
        path = self.root / "capture"
        path.write_text("unrelated host file", encoding="utf-8")
        self.assertEqual(library.capture(self.root), 1)
        self.assertEqual(path.read_text(encoding="utf-8"), "unrelated host file")
        path.unlink()
        path.mkdir()
        outside = Path(self.temp.name) / "outside.json"
        outside.write_text("{}", encoding="utf-8")
        proposal = path / "proposal.json"
        try:
            proposal.hardlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("hard links unavailable")
        self.assertEqual(library.capture(self.root), 1)
        self.assertEqual(outside.read_text(encoding="utf-8"), "{}")
        proposal.unlink()
        self._link_or_skip(proposal, outside)
        self.assertEqual(library.capture(self.root), 1)
        proposal.unlink()
        outer = Path(self.temp.name)
        actual = outer / "actual"
        actual.mkdir()
        self.root.rename(actual / "catalog")
        link = outer / "linked"
        try:
            link.symlink_to(actual, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("directory links unavailable")
        self.assertEqual(library.capture(link / "catalog"), 1)

    def test_capture_dossier_projected_size_and_competing_operations(self):
        row = self.example("idea")
        self.write("ideas", row)
        path = self.root / "context/ideas/IDEA-000001.md"
        path.parent.mkdir(parents=True)
        head = "# IDEA-000001 — Context\n\n[Canonical record](../../ideas/records/IDEA-000001.json)\n\n"
        path.write_bytes(head.encode() + b"x" * (library.MAX_DOSSIER_BYTES - len(head.encode())))
        doc = self.capture_doc()
        item = self.capture_row()
        item.update(match_disposition="refinement", candidate_ids=[row["id"]], operation="append_context",
                    payload={"body": "x"})
        doc["items"] = [item]
        self.capture_bad(json.dumps(doc).encode())
        doc["items"] = [item, dict(item, id="C000002")]
        self.capture_bad(json.dumps(doc).encode())



    def test_capture_malformed_intrinsic_payloads_fail_for_all_review_and_basis_states(self):
        import contextlib
        import io

        self.write("ideas", self.example("idea"))
        self.write("features", self.example("feature"))
        for op, kind, fields in (
            ("refine_record", "idea", {"summary": []}),
            ("refine_record", "idea", {"title": "x"}),
            ("refine_record", "idea", {"categories": []}),
            ("refine_record", "idea", {"categories": ["same", "same"]}),
            ("refine_record", "idea", {"benefits": [1]}),
            ("refine_record", "feature", {"acceptance_criteria": "not a list"}),
            ("refine_record", "feature", {"acceptance_criteria": []}),
            ("create_idea", "idea", {"kind": "invalid"}),
            ("create_idea", "idea", {"origin": {"created_by": "human"}}),
            ("create_idea", "idea", {"origin": {"created_by": "unknown", "source": "Synthetic"}}),
            ("create_idea", "idea", {"related_ideas": ["IDEA-000002"]}),
            ("create_feature", "feature", {"title": []}),
            ("create_feature", "feature", {"idea_ids": [1]}),
        ):
            for review in ("pending", "reject", "defer", "retain"):
                for stale in (False, True):
                    with self.subTest(op=op, kind=kind, fields=fields, review=review, stale=stale):
                        doc = self.capture_doc()
                        row = self.capture_row()
                        row["review_state"] = review
                        if stale:
                            doc["basis"]["digest"] = "0" * 64
                        if op == "refine_record":
                            target = "IDEA-000001" if kind == "idea" else "FEAT-000001"
                            row.update(operation=op, target_id=target, match_disposition="refinement",
                                       candidate_ids=[target], payload={"fields": fields})
                        else:
                            record = self.example(kind)
                            record["id"] = "IDEA-000002" if kind == "idea" else "FEAT-000002"
                            record.update(fields)
                            row.update(operation=op, target_id=record["id"], payload={"record": record})
                        doc["items"] = [row]
                        output = io.StringIO()
                        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
                            self.capture_bad(json.dumps(doc).encode())
                        self.assertEqual(output.getvalue(), "")

    def test_capture_proposal_link_limit_is_still_enforced(self):
        links = [f"IDEA-{i:06d}" for i in range(2, 259)]
        for op in ("create_idea", "create_feature", "add_relationships"):
            for count in (256, 257):
                with self.subTest(op=op, count=count):
                    row = self.capture_row()
                    if op == "add_relationships":
                        row.update(operation=op, match_disposition="refinement",
                                   candidate_ids=["IDEA-000001"], payload={"idea_ids": links[:count]})
                    elif op == "create_feature":
                        record = self.example("feature")
                        record["idea_ids"] = links[:count]
                        row.update(operation=op, target_id=record["id"], payload={"record": record})
                    else:
                        row["payload"]["record"]["related_ideas"] = links[:count]
                    if count == 256:
                        library.capture_validate_items([row], {"S000001"})
                    else:
                        with self.assertRaises(ValueError):
                            library.capture_validate_items([row], {"S000001"})



    def search_negative_cli(self, *flags, expected=1, action="search"):
        import subprocess
        command = [sys.executable, "-B", str(ROOT / "tools/library.py"), action,
                   "--root", str(self.root), *flags]
        result = subprocess.run(command, capture_output=True)
        self.assertEqual(result.returncode, expected, result.stderr.decode("utf-8", errors="replace"))
        self.assertEqual(result.stdout, b"")
        self.assertTrue(result.stderr)
        return result.stderr.decode("utf-8", errors="replace")

    def test_search_invalid_queries_fail_without_success_output(self):
        cases = [
            ("--term", ""), ("--term", "two words"), ("--term", "x" * 1025),
            ("--phrase", " "), ("--field", "unknown"), ("--field", "context"),
            ("--filter", "bad=high"), ("--filter", "importance=urgent"), ("--filter", "category="),
            ("--filter", "associated_feature=IDEA-000001"), ("--id", "../outside"),
            ("--id", "idea-000001"), ("--limit", "0"), ("--limit", "501"), ("--offset", "-1"),
            ("--offset", "1"), ("--expect-basis", "invalid"), ("--source-sha", "b" * 39),
            ("--sort", "relevance", "--direction", "desc"), ("--categories", "--sort", "id"),
            ("--categories", "--excerpt"), ("--title", "old"), ("--context",), ("--basis",),
            ("--expect-empty",), tuple(["--term", "x"] * 33), tuple(["--filter", "kind=other"] * 65),
        ]
        for flags in cases:
            with self.subTest(flags=flags[:2]):
                self.search_negative_cli(*flags, expected=2)
        self.search_negative_cli("--filter", "related_id=IDEA-999999")
        for action in ("check", "build", "reconcile", "relationships", "prioritize", "capture"):
            self.search_negative_cli("--term", "x", expected=2, action=action)

    def test_search_validates_unselected_bad_records_and_dossiers(self):
        self.write("ideas", self.example("idea"))
        self.search_negative_cli("--id", "IDEA-000001", "--expect-basis", "0" * 64)
        bad = self.root / "features/records/FEAT-000001.json"
        bad.write_text('{"id":"FEAT-000001","id":"FEAT-000002"}', encoding="utf-8")
        self.search_negative_cli("--id", "IDEA-000001")
        bad.unlink()
        path = self.root / "context/ideas/IDEA-000001.md"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"bad dossier")
        self.search_negative_cli("--id", "IDEA-000001")
        path.write_bytes(b"x" * (library.MAX_DOSSIER_BYTES + 1))
        self.search_negative_cli("--id", "IDEA-000001")

    def test_search_linked_inputs_fail_closed(self):
        row = self.example("idea")
        self.write("ideas", row)
        path = self.root / "ideas/records/IDEA-000001.json"
        outside = Path(self.temp.name) / "outside.json"
        outside.write_bytes(path.read_bytes())
        path.unlink()
        try:
            path.hardlink_to(outside)
        except (OSError, NotImplementedError):
            # Existing shared hard-link regression covers unsupported filesystems.
            path.write_bytes(outside.read_bytes())
            return
        self.search_negative_cli("--id", row["id"])
        self.assertEqual(outside.read_bytes(), path.read_bytes())

    def test_search_markdown_inert_previews_and_output_limit(self):
        import contextlib
        import io
        row = self.example("idea")
        row["title"] = "<script>alert(1)</script> https://example.invalid \x1b[31m"
        row["summary"] = "# heading\n[click](https://example.invalid) | control"
        self.write("ideas", row)
        args = library.argparse.Namespace(term=None, phrase=None, field=None, filter=None, id=None,
                                         sort=None, direction=None, categories=False, excerpt=False,
                                         include_context=False, limit=None, offset=None, expect_basis=None,
                                         expect_query=None, source_sha=None, match=None, format="markdown")
        parser = library.argparse.ArgumentParser()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(library.search(self.root, args, parser), 0)
        text = "\n".join(line for line in output.getvalue().splitlines() if not line.startswith("    "))
        self.assertNotIn("<script>", text)
        self.assertNotIn("\x1b", text)
        self.assertNotIn("\n# heading", text)
        self.assertNotIn("](https://example.invalid)", text)
        old = library.SEARCH_MAX_OUTPUT
        try:
            library.SEARCH_MAX_OUTPUT = 100
            output = io.StringIO()
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(library.search(self.root, args, parser), 1)
            self.assertEqual(output.getvalue(), "")
        finally:
            library.SEARCH_MAX_OUTPUT = old

    def test_search_schema_extension_does_not_invent_feature_categories(self):
        path = self.root / "features/schema/v1/feature.schema.json"
        schema = json.loads(path.read_text(encoding="utf-8"))
        schema["properties"]["categories"] = {"type": "array", "items": {"type": "string"}}
        path.write_text(json.dumps(schema), encoding="utf-8")
        row = self.example("feature")
        row["categories"] = ["Synthetic extension"]
        self.write("features", row)
        self.assertEqual(library.validate(self.root)[0], [])
        basis, ideas, features, refs = library.priority_catalog(self.root)
        query = {"id": None, "expressions": [{"kind": "term", "value": "synthetic"}],
                 "match": "all", "fields": ["categories"], "include_context": False,
                 "filters": {}, "sort": "relevance", "direction": "asc", "mode": "records",
                 "excerpt": False, "limit": 100, "source_sha": None}
        self.assertEqual(library.search_report(self.root, basis, ideas, features, refs, query, 0)["results"], [])



    def test_search_incompatible_custom_schema_reports_clean_diagnostic(self):
        path = self.root / "ideas/schema/v1/idea.schema.json"
        schema = json.loads(path.read_text(encoding="utf-8"))
        schema["properties"]["testing"] = {"type": "string"}
        path.write_text(json.dumps(schema), encoding="utf-8")
        row = self.example("idea")
        row["testing"] = "incompatible host extension"
        self.write("ideas", row)
        diagnostic = self.search_negative_cli("--id", row["id"])
        self.assertIn("unsupported custom catalog structure", diagnostic)
        self.assertNotIn("Traceback", diagnostic)



    def compare_negative(self, *flags, expected=1):
        import subprocess
        result = subprocess.run([sys.executable, str(ROOT / "tools/library.py"), "compare",
                                 "--before-root", str(self.root), "--after-root", str(self.root),
                                 "--format", "json", *flags], capture_output=True)
        self.assertEqual(result.returncode, expected, result.stderr.decode("utf-8", errors="replace"))
        self.assertEqual(result.stdout, b"")
        self.assertNotIn(b"Traceback", result.stderr)
        return result.stderr.decode("utf-8", errors="replace")

    def test_compare_incompatible_empty_schema_and_unsafe_inputs(self):
        path = self.root / "ideas/schema/v1/idea.schema.json"
        original = path.read_bytes()
        spec = json.loads(original)
        spec["properties"]["title"]["type"] = "integer"
        path.write_text(json.dumps(spec), encoding="utf-8")
        self.assertIn("incompatible standard v1", self.compare_negative("--allow-schema-drift"))
        path.write_bytes(original)
        bad = self.root / "ideas/records/IDEA-999999.json"
        bad.write_text('{"id": "IDEA-999999", "id": "IDEA-999999"}', encoding="utf-8")
        self.assertIn("before catalog", self.compare_negative("--id", "IDEA-000001"))
        bad.unlink()
        bad.mkdir()
        self.compare_negative()

    def test_compare_usage_and_legacy_isolation(self):
        import subprocess
        for flags in (("--root", str(self.root)), ("--term", "x"), ("--context-excerpts",),
                      ("--before-sha", "bad"), ("--limit", "0"), ("--offset", "1")):
            with self.subTest(flags=flags):
                self.compare_negative(*flags, expected=2)
        for command in ("check", "build", "reconcile", "relationships", "prioritize", "capture", "search"):
            run = subprocess.run([sys.executable, str(ROOT / "tools/library.py"), command,
                                  "--before-root", str(self.root)], capture_output=True)
            self.assertEqual(run.returncode, 2)
        run = subprocess.run([sys.executable, str(ROOT / "tools/library.py"), "compare"], capture_output=True)
        self.assertEqual(run.returncode, 2)

    def test_compare_output_limit_no_partial_report(self):
        import contextlib
        import io
        args = library.argparse.Namespace(before_root=self.root, after_root=self.root, before_sha=None,
            after_sha=None, id=None, record_type=None, change=None, domain=None, include_unchanged=False,
            details=False, context_excerpts=False, allow_schema_drift=False, limit=None, offset=None,
            expect_before_basis=None, expect_after_basis=None, expect_comparison=None, format="json")
        old = library.COMPARE_MAX_OUTPUT
        try:
            library.COMPARE_MAX_OUTPUT = 100
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(library.compare(args, library.argparse.ArgumentParser()), 1)
            self.assertEqual(out.getvalue(), "")
        finally:
            library.COMPARE_MAX_OUTPUT = old


    def test_compare_schema_const_type_drift_rejected_even_empty(self):
        path = self.root / "ideas/schema/v1/idea.schema.json"
        spec = json.loads(path.read_text(encoding="utf-8"))
        spec["properties"]["schema_version"]["const"] = 1.0
        path.write_text(json.dumps(spec), encoding="utf-8")
        self.assertIn("incompatible standard v1", self.compare_negative("--allow-schema-drift"))

    def test_compare_after_input_invalid_despite_filter(self):
        import shutil
        import subprocess
        after = Path(self.temp.name) / "after"
        shutil.copytree(self.root, after)
        row = self.example("idea")
        path = after / "ideas/records" / (row["id"] + ".json")
        row["related_ideas"] = ["IDEA-999999"]
        path.write_text(json.dumps(row), encoding="utf-8")
        result = subprocess.run([sys.executable, str(ROOT / "tools/library.py"), "compare",
            "--before-root", str(self.root), "--after-root", str(after), "--id", "FEAT-999999"],
            capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b"")
        self.assertIn(b"after catalog", result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)


    def test_compare_optional_standard_field_cannot_become_required(self):
        path = self.root / "ideas/schema/v1/idea.schema.json"
        spec = json.loads(path.read_text(encoding="utf-8"))
        spec["required"].append("decision")
        path.write_text(json.dumps(spec), encoding="utf-8")
        self.assertIn("incompatible required properties",
                      self.compare_negative("--allow-schema-drift"))
        # The same schema on both sides, even with no records, must fail.
        self.assertIn("incompatible required properties", self.compare_negative())

    def test_compare_rejects_records_missing_from_fingerprinted_inventory(self):
        from unittest.mock import patch
        # Model the precise enumeration/validation window without relying on
        # thread timing. Exercise actual inventory and fingerprint code.
        idea = self.example("idea")
        self.write("ideas", idea)
        original_validate = library.validate
        for kind, side in (("idea", "before"), ("feature", "after")):
            with self.subTest(kind=kind, side=side):
                row = self.example(kind)
                if kind == "idea":
                    row["id"] = "IDEA-000002"
                else:
                    row["idea_ids"] = [idea["id"]]
                section = kind + "s"
                path = self.root / section / "records" / (row["id"] + ".json")
                self.assertFalse(path.exists())

                def validate_with_insert(root):
                    self.write(section, row)
                    return original_validate(root)

                try:
                    with patch.object(library, "validate", side_effect=validate_with_insert):
                        with self.assertRaisesRegex(ValueError,
                                side + " catalog: catalog record membership changed"):
                            library.compare_load(self.root, side, None)
                    self.assertTrue(path.is_file())
                    # Once stable, the same record is valid and fingerprinted.
                    stable = library.compare_load(self.root, side, None)
                    self.assertIn(row["id"], stable["rows"])
                    self.assertIn(path.relative_to(self.root).as_posix(), stable["files"])
                finally:
                    if path.exists():
                        path.unlink()


    def test_history_invalid_descriptors_and_legacy_isolation(self):
        import subprocess
        base = [sys.executable, str(ROOT / "tools/library.py")]
        good = json.dumps({"root": str(self.root)})
        for bad in ('{"root":"a","root":"b"}', '{"root":""}', '{"root":"a","gap_before":true}',
                    '{"root":"a","source_time":"2026-02-30T12:00:00Z"}',
                    '{"root":"a","source_sha":"not-a-sha"}', '{"root":"a","unknown":true}'):
            result = subprocess.run(base + ["history", "--snapshot", bad, "--snapshot", good], capture_output=True)
            self.assertEqual((result.returncode, result.stdout), (2, b""), bad)
        for action in ("check", "build", "reconcile", "relationships", "prioritize", "capture", "search", "compare"):
            result = subprocess.run(base + [action, "--snapshot", good], capture_output=True)
            self.assertEqual(result.returncode, 2)
        for flags in (["--root", str(self.root)], ["--offset", "1"], ["--context-excerpts"], ["--id", "FEAT-000001"]):
            result = subprocess.run(base + ["history", "--snapshot", good, "--snapshot", good] + flags, capture_output=True)
            self.assertEqual((result.returncode, result.stdout), (2, b""))

    def test_history_complete_validation_and_consistent_claims(self):
        import shutil
        import subprocess
        after = Path(self.temp.name) / "after"
        shutil.copytree(self.root, after)
        row = self.example("idea")
        self.write("ideas", row)
        def run(claim):
            descriptors = [{"root": str(x), **({"source_sha": "a" * 40} if claim else {})}
                           for x in (self.root, after)]
            return subprocess.run([sys.executable, str(ROOT / "tools/library.py"), "history",
                "--snapshot", json.dumps(descriptors[0]), "--snapshot", json.dumps(descriptors[1]),
                "--id", "IDEA-999999"], capture_output=True)
        result = run(True)
        self.assertEqual((result.returncode, result.stdout), (1, b""))
        self.assertIn(b"inconsistent claimed source", result.stderr)
        row["related_ideas"] = ["IDEA-999999"]
        (after / "ideas/records" / (row["id"] + ".json")).write_text(json.dumps(row), encoding="utf-8")
        result = run(False)
        self.assertEqual((result.returncode, result.stdout), (1, b""))
        self.assertIn(b"observation 2", result.stderr)

    def test_history_resource_refusal_has_no_partial_stdout(self):
        import contextlib
        import io
        from unittest.mock import patch
        descriptor = json.dumps({"root": str(self.root)})
        argv = ["--snapshot", descriptor, "--snapshot", descriptor, "--format", "json"]
        for name, limit in (("HISTORY_MAX_OUTPUT", 100), ("HISTORY_MAX_BYTES", 1)):
            out = io.StringIO()
            with patch.object(library, name, limit), contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(library.history(argv), 1)
            self.assertEqual(out.getvalue(), "")



    def test_history_remaining_aggregate_limits_and_snapshot_bounds(self):
        import contextlib
        import io
        from unittest.mock import patch
        idea = self.example("idea")
        other = dict(idea, id="IDEA-000002", related_ideas=[])
        idea["related_ideas"] = [other["id"]]
        self.write("ideas", idea)
        self.write("ideas", other)
        descriptor = json.dumps({"root": str(self.root)})
        argv = ["--snapshot", descriptor, "--snapshot", descriptor, "--format", "json"]
        for name, limit in (("HISTORY_MAX_RECORDS", 3), ("HISTORY_MAX_EDGES", 1),
                            ("HISTORY_MAX_RECURRENCE", 1)):
            output = io.StringIO()
            diagnostic = io.StringIO()
            with patch.object(library, name, limit), contextlib.redirect_stdout(output), contextlib.redirect_stderr(diagnostic):
                self.assertEqual(library.history(argv), 1, name)
            self.assertEqual(output.getvalue(), "")
            self.assertIn("limit", diagnostic.getvalue())
        parser = library.history_parser()
        for count in (1, 33):
            args = parser.parse_args(["--snapshot", descriptor] * count)
            with self.assertRaises(ValueError):
                library.history_request(args)
        args = parser.parse_args(["--snapshot", descriptor] * 32)
        descriptors, query = library.history_request(args)
        self.assertEqual(len(descriptors), 32)
        self.assertEqual(query["to_observation"], 32)

    def test_history_sequence_binding_exact_fields_and_relocation(self):
        import hashlib
        import shutil
        source = self.root
        relocated = Path(self.temp.name) / "relocated"
        shutil.copytree(source, relocated)
        def report(roots, gap=False):
            args = library.history_parser().parse_args([
                "--snapshot", json.dumps({"root": str(roots[0])}),
                "--snapshot", json.dumps({"root": str(roots[1]), "gap_before": gap}),
                "--format", "json"])
            descriptors, query = library.history_request(args)
            return library.history_report(descriptors, query, 0)
        first = report([source, source])
        moved = report([source, relocated])
        self.assertEqual(first["sequence_digest"], moved["sequence_digest"])
        self.assertEqual(len(first["sequence"]), 2)
        payload = [{k: v for k, v in item.items() if k not in ("idea_count", "feature_count")}
                   for item in first["sequence"]]
        expected = hashlib.sha256(("provenistem-history-sequence-sha256-v1\0" +
                                  json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True))
                                 .encode("utf-8")).hexdigest()
        self.assertEqual(first["sequence_digest"]["digest"], expected)
        self.assertNotEqual(report([source, relocated], True)["sequence_digest"], first["sequence_digest"])
        self.assertNotIn("root", first["sequence"][0])


    def traceability_negative_cli(self, *flags, expected=2, action="traceability"):
        import subprocess
        command = [sys.executable, "-B", str(ROOT / "tools/library.py"), action,
                   "--root", str(self.root), *flags]
        result = subprocess.run(command, capture_output=True)
        self.assertEqual(result.returncode, expected,
                         result.stderr.decode("utf-8", errors="replace"))
        self.assertEqual(result.stdout, b"")
        self.assertTrue(result.stderr)
        return result.stderr.decode("utf-8", errors="replace")

    def test_traceability_invalid_queries_fail_without_success_output(self):
        cases = [
            ("--id", "../outside"), ("--id", "idea-000001"),
            ("--filter", "unknown=value"),
            ("--filter", "lifecycle_status=unknown"),
            ("--filter", "originating_idea=FEAT-000001"),
            ("--filter", "has_evidence=yes"),
            ("--gap", "unknown"),
            ("--limit", "0"), ("--limit", "501"), ("--offset", "-1"),
            ("--offset", "1"),
            ("--offset", "1", "--expect-basis", "a" * 64),
            ("--expect-basis", "invalid"), ("--expect-query", "invalid"),
            tuple(["--filter", "has_evidence=true"] * 65),
        ]
        for flags in cases:
            with self.subTest(flags=flags[:2]):
                self.traceability_negative_cli(*flags, expected=2)
        self.traceability_negative_cli("--id", "IDEA-999999", expected=1)
        self.traceability_negative_cli("--filter", "originating_idea=IDEA-999999", expected=1)
        self.traceability_negative_cli("--gap", "testing_incomplete", expected=2, action="search")

    def test_traceability_validates_unselected_records_before_reporting(self):
        valid = self.example("feature")
        invalid = self.example("feature")
        invalid["id"] = "FEAT-000002"
        invalid["testing"] = "malformed testing state"
        self.write("features", valid)
        self.write("features", invalid)
        self.traceability_negative_cli("--id", valid["id"], expected=1)

    def test_traceability_output_and_request_limits_fail_without_partial_output(self):
        output = io.StringIO()
        diagnostic = io.StringIO()
        with patch.object(library, "TRACEABILITY_MAX_OUTPUT", 1):
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(diagnostic):
                self.assertEqual(library.traceability(
                    ["--root", str(self.root), "--format", "json"]), 1)
        self.assertEqual(output.getvalue(), "")
        self.assertIn("4 MiB", diagnostic.getvalue())

        parser = library.traceability_parser()
        args = parser.parse_args(["--root", str(self.root)])
        with patch.object(library, "TRACEABILITY_MAX_QUERY", 1):
            with self.assertRaisesRegex(ValueError, "128 KiB"):
                library.traceability_request(args)

    def test_traceability_rejects_incompatible_standard_schema_even_when_empty(self):
        path = self.root / "features/schema/v1/feature.schema.json"
        schema = json.loads(path.read_text(encoding="utf-8"))
        schema["properties"]["schema_version"]["const"] = 2
        path.write_text(json.dumps(schema), encoding="utf-8")
        self.traceability_negative_cli("--format", "json", expected=1)


if __name__ == "__main__":
    unittest.main()
