"""Bounded, static repository structure reasoning for CS-RSI-005.

The inherited scan supplies observations and component ownership. This module
does not read source files, resolve dependencies, execute target code or perform
network operations. Proposed organization is never evidence of implementation.
"""
import hashlib
import json
from bisect import bisect_left
from pathlib import PurePosixPath
import re

from scan import component_root, manifest_kind, regular

LIMITS = {
    "observed_paths": 4096, "directories": 2048, "proposals": 1024,
    "alternatives": 2048, "diagnostics": 1024, "references": 16384,
    "projection_bytes": 4 * 1024 * 1024, "input_bytes": 256 * 1024,
    "artifacts": 256, "technologies": 128, "constraints": 512,
    "authorities": 256, "focus": 64, "placements": 4096,
    "authority_review": 2048, "evidence": 8192, "depth": 32,
    "path_chars": 512, "segment_chars": 128, "work_units": 131072,
    "report_bytes": 2 * 1024 * 1024,
}
FAMILIES = ("hierarchy", "basic-placement", "constraints", "authority",
            "alternatives", "review")
SECTIONS = ("observed_paths", "directories", "proposals", "placements",
            "alternatives", "constraints", "authority", "review_candidates",
            "evidence", "diagnostics")
LIMITATIONS = (
    "Static evidence and explicit declarations only; no runtime compatibility or dependency proof.",
    "Placement and improvements are proposals; no target file changes or adoption decisions.",
    "Missing records under partial or non-requested coverage do not prove absence.",
    "Directory records derive from retained regular tracked leaves, not working-tree directories.",
    "Receipt integrity is not authenticity or proof of architectural correctness.",
)
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
PATH = re.compile(r"[A-Za-z0-9._ +@#()/,-]+")
DEVICE = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])", re.I)
TECH = re.compile(r"[a-z0-9_.+#-]+:[a-z0-9_.+#-]+(?:/[a-z0-9_.+#-]+)*")


def compact(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True,
                      separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(compact(value).encode("utf-8")).hexdigest()


def identity(kind, *parts):
    return kind + ":" + digest([kind, *parts])


def scoped(path, root):
    return root == "." or path == root or path.startswith(root + "/")


def portable(path, limits=LIMITS, *, root=False):
    if root and path == ".":
        return True
    if (not isinstance(path, str) or not path or
            len(path) > limits["path_chars"] or not PATH.fullmatch(path) or
            path.startswith("/") or path.endswith("/")):
        return False
    parts = path.split("/")
    return (len(parts) <= limits["depth"] and
            all(part and part not in (".", "..") and
                len(part) <= limits["segment_chars"] and
                not part.endswith((" ", ".")) and
                not DEVICE.fullmatch(part.split(".", 1)[0]) and
                part.lower() != ".git" for part in parts))


def normalized_limits(overrides=None):
    limits = dict(LIMITS)
    if overrides is None:
        return limits
    if not isinstance(overrides, dict):
        raise ValueError("analysis budgets must be an object")
    for key, value in overrides.items():
        if (key not in limits or type(value) is not int or
                not 0 < value <= LIMITS[key]):
            raise ValueError("analysis budget must be positive and within the hard ceiling")
        limits[key] = value
    return limits


def references(value):
    """Count explicit retained reference slots, including external input/rule IDs."""
    if isinstance(value, dict):
        total = 0
        for key, item in value.items():
            if key.endswith("_ids") and isinstance(item, list):
                total += len(item)
            elif (key.endswith("_id") or key == "parent") and isinstance(item, str):
                total += 1
            else:
                total += references(item)
        return total
    if isinstance(value, list):
        return sum(references(item) for item in value)
    return 0


def record_size(row):
    """Conservative incremental bound for embedded pretty-printed JSON.

    The projection is a child of a registry/plan wrapper; the deepest added
    base indent is eight spaces. Include a comma/newline per record.
    """
    value = json.dumps(row, sort_keys=True, ensure_ascii=True,
                       indent=2, allow_nan=False)
    return len(value.encode("utf-8")) + 8 * (value.count("\n") + 1) + 2


class Projection:
    def __init__(self, mode, source, context_sha, limits, analysis):
        self.limits = limits
        self.data = {
            "schema_version": 1, "mode": mode, "source": source,
            "context_sha256": context_sha, "rule_catalog_version": 1,
            **{name: [] for name in SECTIONS},
            "coverage": {"status": "supported", "families": [],
                         "limits_hit": [], "excluded_counts": {},
                         "retained_counts": {}},
            "limitations": list(LIMITATIONS), "analysis": analysis,
        }
        self.data["analysis"]["limits"] = dict(limits)
        self.data["analysis"]["work_units"] = 0
        self.work_units = 0
        self.ref_units = 0
        self.seen = {}
        self.limited = set()
        self.excluded = {}
        self.family_states = {name: "not-requested" for name in FAMILIES}
        self.diagnostic_counts = {}
        self.byte_units = 0
        # Reserve a bounded envelope for counters, six coverage families,
        # limit names, the mandatory limit diagnostic and final indentation.
        self.reserve = record_size(self.data) + 4096
        if self.reserve > limits["projection_bytes"]:
            raise ValueError("minimum structure metadata exceeds projection byte budget")

    def hit(self, name):
        self.limited.add(name)

    def charge(self, count=1):
        if self.work_units + count > self.limits["work_units"]:
            self.hit("work_units")
            return False
        self.work_units += count
        return True

    def excluded_entry(self, reason):
        self.excluded[reason] = self.excluded.get(reason, 0) + 1

    def diagnostic(self, code, scope=None, count=1):
        if scope is not None and not portable(scope, self.limits, root=True):
            scope = None
        key = (code, scope)
        if key not in self.diagnostic_counts:
            # Reserve the last diagnostic slot for truncation.
            if len(self.diagnostic_counts) >= self.limits["diagnostics"] - 1:
                self.hit("diagnostics")
                return
        self.diagnostic_counts[key] = self.diagnostic_counts.get(key, 0) + count

    def retain(self, records):
        """Retain a whole coherent group or none of it, before adding records."""
        pending = []
        new_ids = {}
        counts = {}
        bytes_needed = 0
        refs_needed = 0
        for section, row in records:
            if not self.charge(1 + references(row)):
                return False
            key = row.get("id")
            if key is not None:
                old = self.seen.get(key, new_ids.get(key))
                if old is not None:
                    if old != (section, row):
                        raise ValueError("structure record identity collision")
                    continue
                new_ids[key] = (section, row)
            counts[section] = counts.get(section, 0) + 1
            bytes_needed += record_size(row)
            refs_needed += references(row)
            pending.append((section, row))
        for section, count in counts.items():
            if section in self.limits and (
                    len(self.data[section]) + count > self.limits[section]):
                self.hit(section)
                return False
        if (sum(len(self.data[n]) + counts.get(n, 0)
                for n in ("authority", "review_candidates"))
                > self.limits["authority_review"]):
            self.hit("authority_review")
            return False
        if self.ref_units + refs_needed > self.limits["references"]:
            self.hit("references")
            return False
        if self.reserve + self.byte_units + bytes_needed > self.limits["projection_bytes"]:
            self.hit("projection_bytes")
            return False
        self.ref_units += refs_needed
        self.byte_units += bytes_needed
        self.seen.update(new_ids)
        for section, row in pending:
            self.data[section].append(row)
        return True

    def finish(self):
        # Diagnostic storage is bounded above and separately accounted; never
        # discard the fact that a limit or an exclusion was encountered.
        for (code, scope), count in sorted(self.diagnostic_counts.items(),
                                           key=lambda item: (item[0][0], item[0][1] or "")):
            if not self.retain([("diagnostics", {"code": code, "scope": scope,
                                                 "count": count})]):
                self.hit("diagnostics")
                break
        if self.limited:
            self.data["diagnostics"].append(
                {"code": "structure-output-limit", "scope": None, "count": 1})
        for section in SECTIONS:
            if section != "diagnostics":
                self.data[section].sort(key=lambda row: row["id"])
        partial = bool(self.limited or self.excluded or self.data["diagnostics"])
        for family, state in self.family_states.items():
            if state == "partial" or state == "unsupported":
                partial = True
            if self.limited and state == "evaluated":
                self.family_states[family] = "partial"
        self.data["coverage"] = {
            "status": "partial" if partial else "supported",
            "families": [{"family": name, "status": self.family_states[name]}
                         for name in FAMILIES],
            "limits_hit": sorted(self.limited),
            "excluded_counts": dict(sorted(self.excluded.items())),
            "retained_counts": {**{name: len(self.data[name]) for name in SECTIONS},
                                "references": self.ref_units},
        }
        self.data["analysis"]["work_units"] = self.work_units
        # Account for exact embedded indentation and final bytes before write.
        if record_size(self.data) > self.limits["projection_bytes"]:
            raise ValueError("minimum coherent structure output exceeds projection budget")
        return self.data


def source_evidence(source, path, entry, locator="inherited-tracked-entry"):
    return {"id": identity("source", source["commit"], path, entry[0],
                           entry[2], locator),
            "kind": "source", "source_commit": source["commit"],
            "path": path, "mode": entry[0], "blob": entry[2],
            "locator": locator}


def in_sorted(values, path):
    pos = bisect_left(values, path)
    return pos < len(values) and values[pos] == path


class PathIndex:
    """Bounded case-insensitive path occupancy, not a runtime relationship graph."""
    def __init__(self):
        self.nodes = {}
        self.conflicts = set()
        self.leaves = {}

    def add(self, path, kind):
        parts = path.split("/")
        for n in range(1, len(parts) + 1):
            actual = "/".join(parts[:n])
            key = actual.lower()
            k = kind if n == len(parts) else "directory"
            previous = self.nodes.get(key)
            if previous is not None and previous != (actual, k):
                self.conflicts.add(key)
            else:
                self.nodes[key] = (actual, k)
        self.leaves[path] = kind

    def conflict(self, path, kind):
        if path == ".":
            return False
        parts = path.split("/")
        for n in range(1, len(parts) + 1):
            actual = "/".join(parts[:n])
            key = actual.lower()
            k = kind if n == len(parts) else "directory"
            if key in self.conflicts:
                return True
            previous = self.nodes.get(key)
            if previous is not None and previous != (actual, k):
                return True
        return False


def observed_inventory(projection, entries, groups, components, goals):
    """Build a bounded occupancy index and retain exact source-backed leaves.

    Ownership uses the inherited root set, not retained intelligence profiles.
    A goal-only root does not create an observed directory.
    """
    out = projection
    out.family_states["hierarchy"] = "evaluated"
    roots = set()
    for row in components:
        if not out.charge():
            out.family_states["hierarchy"] = "partial"
            return PathIndex(), {}
        roots.add(row["path"])
    for goal in goals:
        if not out.charge():
            out.family_states["hierarchy"] = "partial"
            return PathIndex(), {}
        roots.add(goal["component"])
    index = PathIndex()
    eligible = []
    for path, entry in entries.items():
        if not out.charge():
            break
        if not portable(path, out.limits):
            out.excluded_entry("unsafe-path")
            continue
        parts = path.split("/")
        if not out.charge(len(parts)):
            break
        # Occupancy includes safe excluded entries: they are not available
        # first-party destinations even when they are not emitted as evidence.
        index.add(path, "file")
        if not regular(entry):
            out.excluded_entry("nonregular-entry")
        elif (in_sorted(groups["generated"], path) or
              in_sorted(groups["vendored"], path)):
            out.excluded_entry("generated-or-vendor")
        elif len(eligible) < out.limits["observed_paths"]:
            eligible.append((path, entry))
        else:
            out.hit("observed_paths")
            # Stop the new-module scan at its bounded retained input ceiling.
            # Coverage explicitly becomes partial; no global availability claim.
            break
    dirs = {}
    retained = {}
    for path, entry in eligible:
        parts = path.split("/")
        if not out.charge(len(parts)):
            break
        if index.conflict(path, "file"):
            out.excluded_entry("portable-path-conflict")
            out.diagnostic("portable-path-conflict")
            continue
        owner = component_root(path, roots)
        if not portable(owner, out.limits, root=True):
            out.excluded_entry("unsafe-component")
            continue
        ev = source_evidence(out.data["source"], path, entry)
        row = {"id": identity("path", out.data["source"]["commit"], path),
               "path": path, "mode": entry[0], "blob": entry[2],
               "component": owner,
               "kind": "manifest" if manifest_kind(parts[-1]) else "file",
               "evidence_ids": [ev["id"]]}
        # Retain one evidence-backed directory chain with each leaf. Existing
        # directory profiles already have valid evidence; do not expand their
        # references for every descendant.
        chain = ["."] + ["/".join(parts[:i]) for i in range(1, len(parts))]
        pending = []
        for d in chain:
            if d in dirs:
                continue
            parent = None if d == "." else PurePosixPath(d).parent.as_posix()
            pending.append({"id": identity("directory", out.data["source"]["commit"], d),
                            "path": d, "parent": parent,
                            "components": [owner], "evidence_ids": [ev["id"]]})
        group = [("evidence", ev), ("observed_paths", row)]
        group.extend(("directories", d) for d in pending)
        if not out.retain(group):
            continue
        retained[path] = row
        for d in pending:
            dirs[d["path"]] = d
    if out.limited or out.excluded:
        out.family_states["hierarchy"] = "partial"
    return index, retained
