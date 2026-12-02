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
        self.positions = {}
        self.authority_index = None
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
            if "id" in row:
                self.positions[row["id"]] = (section, len(self.data[section]))
            self.data[section].append(row)
        return True

    def extend_directory(self, row, owner, evidence_id):
        if owner in row["components"]:
            return row
        if not self.charge(3):
            return row
        new = {**row, "components": sorted([*row["components"], owner]),
               "evidence_ids": sorted(set([*row["evidence_ids"], evidence_id]))}
        extra_refs = references(new) - references(row)
        extra_bytes = record_size(new) - record_size(row)
        if self.ref_units + extra_refs > self.limits["references"]:
            self.hit("references")
            return row
        if self.reserve + self.byte_units + extra_bytes > self.limits["projection_bytes"]:
            self.hit("projection_bytes")
            return row
        section, index = self.positions[row["id"]]
        self.data[section][index] = new
        self.seen[row["id"]] = (section, new)
        self.ref_units += extra_refs
        self.byte_units += extra_bytes
        return new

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
        # Mandatory checks performed outside the optional profile are partial.
        for family, section in (("constraints", "constraints"), ("authority", "authority"),
                                ("review", "review_candidates")):
            if (self.data["analysis"].get("effective_profile") in ("overview", "standard")
                    and self.family_states[family] == "not-requested" and self.data[section]):
                self.family_states[family] = "partial"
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
        # Integrity checking is prepaid by the record/reference retention charge.
        validate_references(self.data)
        # Account for exact embedded indentation and final bytes before write.
        if record_size(self.data) > self.limits["projection_bytes"]:
            raise ValueError("minimum coherent structure output exceeds projection budget")
        return self.data


def validate_references(data):
    records = {}
    for section in SECTIONS:
        if section == "diagnostics":
            continue
        for row in data[section]:
            key = row["id"]
            if key in records:
                raise ValueError("duplicate retained structure identity")
            records[key] = section
    for section in SECTIONS:
        if section == "diagnostics":
            continue
        for row in data[section]:
            for key in ("evidence_ids", "role_evidence_ids"):
                if any(records.get(ref) != "evidence" for ref in row.get(key, [])):
                    raise ValueError("dangling structure evidence reference")
            for key, target in (("authority_ids", "authority"),
                                ("constraint_ids", "constraints"),
                                ("alternative_ids", "alternatives"),
                                ("conflict_ids", "review_candidates")):
                if any(records.get(ref) != target for ref in row.get(key, [])):
                    raise ValueError("dangling typed structure reference")
            if any(ref not in records for ref in row.get("related_ids", [])):
                raise ValueError("dangling structural review reference")
            for key, target in (("parent_id", "authority"), ("placement_id", "placements")):
                if row.get(key) is not None and records.get(row[key]) != target:
                    raise ValueError("dangling structural parent or placement reference")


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
        self.variants = {}
        self.totals = {}

    def add(self, path, kind):
        parts = path.split("/")
        for n in range(1, len(parts) + 1):
            actual = "/".join(parts[:n])
            key = actual.lower()
            k = kind if n == len(parts) else "directory"
            variants = self.variants.setdefault(key, {})
            variants[(actual, k)] = variants.get((actual, k), 0) + 1
            self.totals[key] = self.totals.get(key, 0) + 1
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

    def conflict_except(self, path, kind, own_path, own_kind):
        """Check substitutes against all selected occupants except this artifact."""
        if path == ".":
            return False
        parts, own = path.split("/"), own_path.split("/")
        for n in range(1, len(parts) + 1):
            actual = "/".join(parts[:n])
            key = actual.lower()
            wanted = (actual, kind if n == len(parts) else "directory")
            incompatible = self.totals.get(key, 0) - self.variants.get(key, {}).get(wanted, 0)
            if n <= len(own):
                prefix = "/".join(own[:n])
                contribution = (prefix, own_kind if n == len(own) else "directory")
                if prefix.lower() == key and contribution != wanted:
                    incompatible -= 1
            if incompatible > 0:
                return True
        return False


def observed_inventory(projection, entries, groups, components, goals, *, focus=(), focused_only=False):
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
    # Retain bounded priority buckets while the work cap bounds scanning.
    from collections import deque
    priorities = {root: i for i, root in enumerate(focus)}
    buckets = {}
    admitted = 0
    worst = -1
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
        elif focused_only and component_root(path, roots) not in focus:
            out.excluded_entry("scope-not-requested")
        elif not focus:
            if len(eligible) < out.limits["observed_paths"]:
                eligible.append((path, entry))
            else:
                out.hit("observed_paths")
                break
        else:
            if not out.charge():
                break
            priority = priorities.get(component_root(path, roots), len(focus))
            if admitted < out.limits["observed_paths"]:
                buckets.setdefault(priority, deque()).append((path, entry))
                admitted += 1
                worst = max(worst, priority)
            else:
                out.hit("observed_paths")
                if priority < worst:
                    buckets[worst].pop()
                    if not buckets[worst]:
                        del buckets[worst]
                    buckets.setdefault(priority, deque()).append((path, entry))
                    worst = max(buckets)
    if focus and out.charge(admitted + len(buckets)):
        eligible = [item for priority in sorted(buckets) for item in buckets[priority]]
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
        for d in chain:
            dirs[d] = out.extend_directory(dirs[d], owner, ev["id"])
    if out.limited or out.excluded:
        out.family_states["hierarchy"] = "partial"
    return index, retained


# Declarative input and rule catalog. The existing goal parser remains in stack.
from language_profiles import ROLES

ARTIFACT_KINDS = frozenset(("source", "entrypoint", "library", "test", "asset",
    "content", "data", "config", "manifest", "interface", "build",
    "documentation", "tool"))
CONSTRAINT_KINDS = frozenset(("require-path", "forbid-path", "require-prefix",
    "forbid-prefix", "prefer-path", "prefer-prefix"))
PROFILES = ("auto", "overview", "standard", "detailed", "comprehensive", "custom")
VIEWS = ("hierarchy", "placements", "authority", "alternatives", "review")
RULE_SOURCES = {
    "PY01": "https://packaging.python.org/en/latest/discussions/src-layout-vs-flat-layout/",
    "JS01": "https://docs.npmjs.com/cli/v11/using-npm/workspaces/",
    "RS01": "https://doc.rust-lang.org/cargo/guide/project-layout.html",
    "GO01": "https://go.dev/doc/modules/layout",
    "CS01": "https://learn.microsoft.com/en-us/dotnet/core/project-sdk/overview",
}


def fields(value, required, optional=()):
    if (not isinstance(value, dict) or not set(required) <= set(value) or
            set(value) - set(required) - set(optional)):
        raise ValueError("invalid structure object fields")
    return value


def token(value):
    if not isinstance(value, str) or not TOKEN.fullmatch(value):
        raise ValueError("invalid structure identifier")
    return value


def text_value(value):
    if (not isinstance(value, str) or not value.strip() or
            len(value.encode("utf-8", "strict")) > 512 or
            any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in value)):
        raise ValueError("invalid structure text")
    return value


def tech_id(value):
    if (not isinstance(value, str) or len(value) > 128 or
            not re.fullmatch(r"[a-z0-9_.+#-]+:[a-z0-9@_.+#/-]+", value)):
        raise ValueError("invalid technology identity")
    return value


def enum(value, options):
    if not isinstance(value, str) or value not in options:
        raise ValueError("unsupported structure value")
    return value


def path_value(value, limits, *, root=False):
    if not portable(value, limits, root=root):
        raise ValueError("unsafe or nonportable structure path")
    return value


def role_value(value):
    return None if value is None else enum(value, set(ROLES) - {"unknown"})


def unique_array(value, cap, parser, *, sort=False):
    if not isinstance(value, list) or len(value) > cap:
        raise ValueError("invalid or oversized structure array")
    values = [parser(item) for item in value]
    if len(set(values)) != len(values):
        raise ValueError("duplicate structure array value")
    return sorted(values) if sort else values


def declarations(value, cap, parser):
    if not isinstance(value, list) or len(value) > cap:
        raise ValueError("invalid or oversized structure declarations")
    rows = [parser(item) for item in value]
    if len({row["id"] for row in rows}) != len(rows):
        raise ValueError("duplicate declaration identifier")
    return sorted(rows, key=lambda row: row["id"])


def normalize_structure(raw):
    if raw is None:
        raw = {"schema_version": 1}
    fields(raw, ("schema_version",), ("artifacts", "technologies", "constraints",
                                      "authorities", "analysis", "presentation"))
    if type(raw["schema_version"]) is not int or raw["schema_version"] != 1:
        raise ValueError("unsupported structure schema")
    a = fields(raw.get("analysis", {}), (),
               ("profile", "focus_components", "focus_artifacts", "budgets"))
    limits = normalized_limits(a.get("budgets"))
    analysis = {
        "profile": enum(a.get("profile", "auto"), PROFILES),
        "focus_components": unique_array(a.get("focus_components", []),
            limits["focus"], lambda p: path_value(p, limits, root=True)),
        "focus_artifacts": unique_array(a.get("focus_artifacts", []),
            limits["focus"], token),
        "budgets": dict(limits),
    }
    if analysis["profile"] == "custom" and not (
            analysis["focus_components"] or analysis["focus_artifacts"] or a.get("budgets")):
        raise ValueError("custom analysis requires an explicit focus or budget")
    pr = fields(raw.get("presentation", {}), (), ("depth", "views"))
    presentation = {
        "depth": enum(pr.get("depth", "standard"), ("concise", "standard", "detailed")),
        "views": unique_array(pr.get("views", list(VIEWS)), len(VIEWS),
                              lambda v: enum(v, VIEWS), sort=True),
    }

    def artifact(row):
        fields(row, ("id", "component", "kind"),
               ("role", "technology_ids", "preferred_path", "need", "path_kind"))
        component = path_value(row["component"], limits, root=True)
        kind = enum(row["kind"], ARTIFACT_KINDS)
        preferred = row.get("preferred_path")
        if preferred is not None:
            path_value(preferred, limits)
            if not scoped(preferred, component):
                raise ValueError("artifact path escapes component")
        return {"id": token(row["id"]), "component": component, "kind": kind,
                "role": role_value(row.get("role")),
                "technology_ids": unique_array(row.get("technology_ids", []),
                    limits["technologies"], tech_id, sort=True),
                "preferred_path": preferred,
                "path_kind": enum(row.get("path_kind", "file" if kind == "entrypoint"
                                             else "directory"), ("file", "directory")),
                "need": None if row.get("need") is None else text_value(row["need"])}

    artifacts = declarations(raw.get("artifacts", []), limits["artifacts"], artifact)
    artifact_by_id = {row["id"]: row for row in artifacts}

    def technology(row):
        fields(row, ("id", "component", "technology_id"), ("role",))
        return {"id": token(row["id"]),
                "component": path_value(row["component"], limits, root=True),
                "technology_id": tech_id(row["technology_id"]),
                "role": role_value(row.get("role"))}

    def constraint(row):
        fields(row, ("id", "component", "kind", "strength", "value"),
               ("artifact_id",))
        component = path_value(row["component"], limits, root=True)
        kind = enum(row["kind"], CONSTRAINT_KINDS)
        strength = enum(row["strength"], ("hard", "soft"))
        if kind.startswith("prefer-") and strength != "soft":
            raise ValueError("preference cannot be a hard constraint")
        value = path_value(row["value"], limits, root=kind.endswith("-prefix"))
        if not scoped(value, component):
            raise ValueError("constraint path escapes component")
        target = row.get("artifact_id")
        if target is not None:
            token(target)
            if target not in artifact_by_id or artifact_by_id[target]["component"] != component:
                raise ValueError("invalid scoped artifact reference")
        return {"id": token(row["id"]), "component": component, "kind": kind,
                "strength": strength, "value": value, "artifact_id": target}

    def authority(row):
        fields(row, ("id", "component", "domain", "path", "responsibility"),
               ("parent_id",))
        component = path_value(row["component"], limits, root=True)
        path = path_value(row["path"], limits)
        if not scoped(path, component):
            raise ValueError("authority path escapes component")
        parent = row.get("parent_id")
        return {"id": token(row["id"]), "component": component,
                "domain": token(row["domain"]), "path": path,
                "responsibility": token(row["responsibility"]),
                "parent_id": None if parent is None else token(parent)}

    technologies = declarations(raw.get("technologies", []), limits["technologies"], technology)
    constraints = declarations(raw.get("constraints", []), limits["constraints"], constraint)
    authorities = declarations(raw.get("authorities", []), limits["authorities"], authority)
    authority_by_id = {row["id"]: row for row in authorities}
    duplicate = set()
    for row in authorities:
        key = (row["component"], row["domain"], row["responsibility"], row["path"])
        if key in duplicate:
            raise ValueError("duplicate authority declaration")
        duplicate.add(key)
        parent = row["parent_id"]
        if parent is not None:
            p = authority_by_id.get(parent)
            if (p is None or p["domain"] != row["domain"] or
                    not scoped(row["component"], p["component"])):
                raise ValueError("invalid authority parent scope")
    # Bounded linear cycle detection; all IDs and parents were validated.
    finished = set()
    for row in authorities:
        chain = set()
        current = row["id"]
        while current is not None and current not in finished:
            if current in chain:
                raise ValueError("authority hierarchy cycle")
            chain.add(current)
            current = authority_by_id[current]["parent_id"]
        finished.update(chain)
    normalized = {"schema_version": 1, "artifacts": artifacts,
                  "technologies": technologies, "constraints": constraints,
                  "authorities": authorities, "analysis": analysis,
                  "presentation": presentation}
    if len(compact(normalized).encode("utf-8")) > limits["input_bytes"]:
        raise ValueError("normalized structure input exceeds byte limit")
    return normalized


def json_depth(raw, depth_limit):
    """Bound lexical nesting before parsing a new-mode JSON input."""
    level = 0
    quoted = escaped = False
    for c in raw:
        if quoted:
            if escaped:
                escaped = False
            elif c == 92:
                escaped = True
            elif c == 34:
                quoted = False
        elif c == 34:
            quoted = True
        elif c in (91, 123):
            level += 1
            if level > depth_limit:
                raise ValueError("structure input exceeds nesting limit")
        elif c in (93, 125):
            level -= 1
    # Syntax and balanced delimiters are validated by the JSON decoder.


def no_duplicate_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate structure JSON key")
        result[key] = value
    return result


def load_context(path, *, plan_only=False):
    """Keep the legacy goals-only interface; new-mode input is bounded.

    A legacy oversized goals-only document remains accepted by the inherited
    parser. Scan its top-level keys before materializing a new structure object.
    """
    if path is None:
        return None
    with path.open("rb") as stream:
        prefix = stream.read(LIMITS["input_bytes"] + 1)
        if len(prefix) <= LIMITS["input_bytes"]:
            # Detect new-mode keys before full parsing; the depth check applies
            # to explicit new input, not unrelated historic goals-only inputs.
            strict = plan_only or top_level_structure(prefix)
            if strict:
                json_depth(prefix, LIMITS["depth"])
                result = json.loads(prefix.decode("utf-8"), object_pairs_hook=no_duplicate_pairs,
                                    parse_constant=lambda _: (_ for _ in ()).throw(
                                        ValueError("nonfinite structure JSON number")))
                if isinstance(result, dict) and isinstance(result.get("structure"), dict):
                    limits = normalized_limits(result["structure"].get("analysis", {}).get("budgets"))
                    if len(prefix) > limits["input_bytes"]:
                        raise ValueError("explicit structure context exceeds byte budget")
                    json_depth(prefix, limits["depth"])
                return result
            return json.loads(prefix.decode("utf-8"))
        if plan_only:
            raise ValueError("source-free context exceeds byte limit")
        stream.seek(0)
        if top_level_structure_stream(stream):
            raise ValueError("explicit structure context exceeds byte limit")
        stream.seek(0)
        return json.loads(stream.read().decode("utf-8"))


def top_level_structure(raw):
    from io import BytesIO
    return top_level_structure_stream(BytesIO(raw))


def top_level_structure_stream(stream):
    """Scan only top-level key tokens; never buffer legacy value text."""
    depth = 0
    quoted = escaped = key_token = False
    key = bytearray()
    expecting_key = False
    while True:
        block = stream.read(65536)
        if not block:
            break
        for c in block:
            if quoted:
                if key_token and len(key) < 128:
                    key.append(c)
                if escaped:
                    escaped = False
                elif c == 92:
                    escaped = True
                elif c == 34:
                    quoted = False
                    if key_token:
                        try:
                            if json.loads(key.decode("utf-8")) == "structure":
                                return True
                        except (ValueError, UnicodeError):
                            pass
                    key_token = False
            elif c == 34:
                quoted = True
                key_token = depth == 1 and expecting_key
                if key_token:
                    key = bytearray(b'"')
                    expecting_key = False
            elif c in (123, 91):
                depth += 1
                if depth == 1:
                    expecting_key = c == 123
            elif c in (125, 93):
                depth -= 1
            elif c == 44 and depth == 1:
                expecting_key = True
    return False


def normalize_context(context, goals, project, *, plan_only=False):
    explicit = context is not None
    raw = context if explicit else {}
    fields(raw, (), ("goals", "structure"))
    if "structure" in raw and not isinstance(raw["structure"], dict):
        raise ValueError("structure context must be an object")
    structure = normalize_structure(raw.get("structure"))
    if plan_only and not structure["artifacts"] and not goals:
        raise ValueError("source-free planning requires artifact needs or goals")
    # Legacy ordered goals remain ordered; normalized structure sets are sorted.
    normalized = {"project": project, "goals": list(goals), "structure": structure}
    if plan_only or "structure" in raw:
        if len(compact(normalized).encode("utf-8")) > structure["analysis"]["budgets"]["input_bytes"]:
            raise ValueError("normalized explicit context exceeds byte limit")
    return structure, digest(normalized) if plan_only or "structure" in raw else None


def profile_for(requested, count, roots, tech_count, incomplete):
    if requested != "auto":
        return requested, "explicit-profile"
    if incomplete:
        return "standard", "incomplete-inherited-scope"
    if count <= 256 and roots <= 8 and tech_count <= 8:
        return "comprehensive", "small-scope"
    if count <= 2048 and roots <= 64 and tech_count <= 32:
        return "detailed", "medium-scope"
    return "standard", "large-scope"


def input_evidence(ctx_sha, section, record_id, field="record"):
    return {"id": identity("input", ctx_sha, section, record_id, field),
            "kind": "input", "input_sha256": ctx_sha, "section": section,
            "record_id": record_id, "field": field}


def rule_evidence(rule_id):
    return {"id": identity("rule", 1, rule_id), "kind": "rule",
            "catalog_version": 1, "rule_id": rule_id,
            "source_url": RULE_SOURCES.get(rule_id.split("-", 1)[0])}


def join_path(component, relative):
    if relative in ("", "."):
        return component
    return relative if component == "." else component + "/" + relative


def leaf_name(artifact):
    preferred = artifact["preferred_path"]
    return PurePosixPath(preferred).name if preferred else None


def candidate(rule, path, path_kind, benefit, drawback, verification):
    return {"rule_id": rule, "path": path, "path_kind": path_kind,
            "benefits": [benefit], "drawbacks": [drawback],
            "verification": list(verification)}


def rule_candidates(artifact, technologies, component_intent):
    """Finite conditional conventions; a proposal is not a discovered build target."""
    c = artifact["component"]
    kind = artifact["kind"]
    role = artifact["role"]
    pk = artifact["path_kind"]
    preferred = artifact["preferred_path"]
    leaf = leaf_name(artifact)
    rows = []
    def add(rule, rel, benefit, drawback, checks, path_kind=pk):
        if path_kind == pk:
            rows.append(candidate(rule, join_path(c, rel), pk, benefit, drawback, checks))
    if "language:python" in technologies and role in ("python", "cli", "service", "blender-worker"):
        if kind in ("source", "library") and pk == "directory" and leaf:
            add("PY01-flat", leaf, "Simple package layout", "Import/test isolation needs review",
                ("Verify package discovery", "Run package tests"))
            add("PY01-src", "src/" + leaf, "Separates importable source",
                "Requires packaging and test configuration", ("Verify package discovery", "Run installed-package tests"))
    if technologies.intersection(("language:javascript", "language:typescript")) and role in ("javascript", "browser", "cli", "service"):
        if kind in ("source", "library", "manifest") and pk == "directory":
            add("JS01-single", ".", "Single package boundary", "Less separation of independent packages",
                ("Verify package manifest", "Verify build and tests"))
            if leaf and component_intent["packages"] > 1:
                add("JS01-workspace", "packages/" + leaf, "Explicit package separation",
                    "Parent workspace configuration requires review",
                    ("Verify root and nested manifests", "Verify workspace build and tests"))
    if "language:rust" in technologies and role in ("native", "cli") and pk == "file":
        if kind == "library":
            add("RS01-lib", "src/lib.rs", "Conventional library target",
                "Custom manifest targets may differ", ("Verify Cargo target", "Verify build and tests"))
        if kind == "entrypoint":
            if not leaf or leaf == "main.rs" or component_intent["commands"] == 1:
                add("RS01-main", "src/main.rs", "Conventional primary executable",
                    "May not fit multiple named targets", ("Verify Cargo target", "Verify executable tests"))
            if leaf and leaf.endswith(".rs") and leaf != "main.rs":
                add("RS01-bin", "src/bin/" + leaf, "Named executable target",
                    "Target naming and manifest configuration need review",
                    ("Verify named Cargo target", "Verify executable tests"))
    if "language:go" in technologies and role in ("go", "cli", "service"):
        if kind == "entrypoint" and pk == "file":
            add("GO01-root", "main.go", "Simple command package",
                "May not fit multiple commands", ("Verify module and package", "Verify command tests"))
            if preferred and component_intent["commands"] > 1:
                parts = PurePosixPath(preferred).parts
                command = parts[-2] if leaf == "main.go" and len(parts) > 1 else PurePosixPath(leaf).stem
                if command not in (".", "cmd", c):
                    add("GO01-cmd", "cmd/" + command + "/main.go", "Separates explicit commands",
                        "Package and import layout requires review", ("Verify module/package/imports", "Verify command tests"))
        if kind == "library" and pk == "directory" and leaf and preferred and "/internal/" in "/" + preferred + "/":
            add("GO01-internal", "internal/" + leaf, "Explicit private supporting package",
                "Import scope must be checked", ("Verify module and import rules", "Verify package tests"))
    if "language:c#" in technologies and role in ("dotnet", "service") and pk == "directory":
        if kind in ("source", "library", "manifest"):
            add("CS01-local", ".", "Keeps intended project boundary",
                "Project inclusion is configuration dependent",
                ("Verify project file inclusion", "Verify build and tests"))
            if kind == "manifest" and preferred and preferred != c and leaf:
                add("CS01-separated", leaf, "Explicit separate project boundary",
                    "Project references and nested inclusion need review",
                    ("Verify project references and exclusions", "Verify build and tests"))
    if not rows:
        rule, folder = {
            "source": ("G01", "src"), "entrypoint": ("G01", "src"),
            "library": ("G01", "src"), "test": ("G02", "tests"),
            "asset": ("G03", "assets"), "content": ("G03", "content"),
            "data": ("G03", "data"), "config": ("G04", "config"),
            "build": ("G04", "build"), "manifest": ("G04", "."),
            "tool": ("G04", "tools"), "documentation": ("G05", "docs"),
            "interface": ("G05", "interfaces"),
        }[kind]
        if pk == "directory" or leaf:
            rel = folder if pk == "directory" else (leaf if folder == "." else folder + "/" + leaf)
            add(rule, rel, "Groups the explicitly requested artifact by responsibility",
                "Organization may need adjustment for project conventions",
                ("Verify declared responsibility", "Verify relevant build and usage constraints"))
            if preferred:
                rows.append(candidate(rule, preferred, pk, "Respects explicit placement intent",
                                      "Must be checked against project constraints",
                                      ("Verify intended placement and applicable project configuration",)))
    distinct = {}
    for row in rows:
        distinct.setdefault((row["path"], row["path_kind"]), row)
    return list(distinct.values())[:3]


def satisfies(path, constraint):
    kind = constraint["kind"]
    value = constraint["value"]
    match = scoped(path, value) if kind.endswith("-prefix") else path == value
    return not match if kind.startswith("forbid-") else match


def contradiction(constraints):
    """Find a positive contradiction without pairwise expansion."""
    exact = prefix = None
    hard = [c for c in constraints if c["strength"] == "hard"]
    for c in hard:
        if c["kind"] == "require-path":
            if exact is not None and exact["value"] != c["value"]:
                return [exact, c]
            exact = c
        elif c["kind"] == "require-prefix":
            if prefix is not None and not (scoped(prefix["value"], c["value"]) or
                                           scoped(c["value"], prefix["value"])):
                return [prefix, c]
            if prefix is None or scoped(c["value"], prefix["value"]):
                prefix = c
    if exact is not None and prefix is not None and not scoped(exact["value"], prefix["value"]):
        return [exact, prefix]
    for c in hard:
        if c["kind"].startswith("forbid-"):
            if exact is not None and not satisfies(exact["value"], c):
                return [exact, c]
            if prefix is not None and c["kind"] == "forbid-prefix" and scoped(prefix["value"], c["value"]):
                return [prefix, c]
    return []


def review_row(code, component, path, evidence_ids, related_ids, status,
               rationale, recommendation, verification):
    return {"id": identity("review", code, component, path, sorted(related_ids)),
            "code": code, "status": status,
            "priority": "blocking" if status == "confirmed-conflict" else
                        "review" if status == "review-candidate" else "informational",
            "component": component, "path": path,
            "related_ids": sorted(set(related_ids)),
            "evidence_ids": sorted(set(evidence_ids)), "rationale": rationale,
            "recommendation": recommendation, "verification": list(verification)}


def retain_declarations(out, ctx):
    """Retain constraints and declared authority as coherent groups.

    If a declaration group cannot fit, no later proposal may act as though the
    omitted constraints/authority had been evaluated.
    """
    cid = {}
    constraint_rows = []
    for c in ctx["constraints"]:
        if not out.charge():
            return None, {}
        ev = input_evidence(out.data["context_sha256"], "constraints", c["id"])
        row = {**c, "id": identity("constraint", c["component"], c["id"]),
               "declaration_id": c["id"], "evidence_ids": [ev["id"]]}
        cid[c["id"]] = row
        constraint_rows.extend((("evidence", ev), ("constraints", row)))
    if not out.retain(constraint_rows):
        out.family_states["constraints"] = "partial"
        return None, {}
    # Reserve the identity pass before building the declaration index.
    if not out.charge(len(ctx["authorities"])):
        out.family_states["authority"] = "partial"
        return cid, {}
    aids = {a["id"]: identity("authority", a["component"], a["domain"],
                              a["responsibility"], a["id"])
            for a in ctx["authorities"]}
    keyed = {}
    authorities = {}
    authority_rows = []
    findings = []
    for a in ctx["authorities"]:
        if not out.charge():
            out.family_states["authority"] = "partial"
            return cid, {}
        ev = input_evidence(out.data["context_sha256"], "authorities", a["id"])
        row = {"id": aids[a["id"]], "component": a["component"],
               "domain": a["domain"], "responsibility": a["responsibility"],
               "path": a["path"], "parent_id": aids.get(a["parent_id"]),
               "status": "declared", "evidence_ids": [ev["id"]], "conflict_ids": []}
        authorities[a["id"]] = row
        keyed.setdefault((a["component"], a["domain"], a["responsibility"]), []).append(row)
        authority_rows.append(("evidence", ev))
    for key, rows in sorted(keyed.items()):
        if not out.charge(len(rows)):
            out.family_states["authority"] = "partial"
            return cid, {}
        if len({row["path"] for row in rows}) > 1:
            related = [row["id"] for row in rows]
            evidence = [eid for row in rows for eid in row["evidence_ids"]]
            finding = review_row("R04", key[0], None, evidence, related,
                "confirmed-conflict", "Competing declared paths for the same scoped responsibility.",
                "Resolve the conflicting owner declarations before selecting an authoritative source.",
                ("Review domain and responsibility declarations with owner",))
            findings.append(("review_candidates", finding))
            for row in rows:
                row["conflict_ids"].append(finding["id"])
    for original in ctx["authorities"]:
        row = authorities[original["id"]]
        if not out.charge():
            out.family_states["authority"] = "partial"
            return cid, {}
        parent = authorities.get(original["parent_id"])
        if parent and parent["responsibility"] == row["responsibility"] and parent["path"] != row["path"]:
            finding = review_row("R05", row["component"], row["path"],
                row["evidence_ids"] + parent["evidence_ids"],
                [row["id"], parent["id"]], "review-candidate",
                "Explicit hierarchical declarations overlap the same responsibility.",
                "Clarify the boundary of parent and child responsibility.",
                ("Verify the declared scope division",))
            findings.append(("review_candidates", finding))
        authority_rows.append(("authority", row))
    if not out.retain(authority_rows + findings):
        out.family_states["authority"] = "partial"
        return cid, {}
    return cid, authorities


def collect_source_signals(out, entries, retained, components, discovery):
    """Index only retained evidence-backed signals; never infer runtime coupling."""
    technology = {}
    roles = {}
    component_technology = {}
    component_manifest = {}
    manifest_paths = set()
    for c in components:
        if not out.charge():
            break
        for m in c["manifests"]:
            if not out.charge():
                break
            path = m["path"]
            if path in retained and retained[path]["component"] == c["path"] and manifest_kind(PurePosixPath(path).name):
                manifest_paths.add(path)
                component_manifest.setdefault(c["path"], source_evidence(
                    out.data["source"], path, entries[path], "inherited-manifest"))
    for row in discovery.get("technologies", []):
        if not out.charge():
            break
        tid = row["technology_id"]
        component = row["component"]
        if not isinstance(tid, str) or len(tid) > 128:
            continue
        for ev in row["evidence"]:
            if not out.charge():
                break
            path = ev["path"]
            if path not in retained or retained[path]["component"] != component:
                continue
            if ev.get("source_commit") != out.data["source"]["commit"] or ev.get("blob") != entries[path][2]:
                out.diagnostic("unbound-technology-signal", component)
                continue
            bucket = technology.setdefault(path, {})
            if tid not in bucket:
                bucket[tid] = source_evidence(out.data["source"], path, entries[path],
                                              "inherited-technology")
            component_technology.setdefault(component, {}).setdefault(
                tid, bucket[tid])
    # Use the same inherited scanner role signals that component intelligence
    # consumes, not its independently capped presentation. Scope and evidence
    # remain tied to retained regular leaves from the pinned inventory.
    for c in components:
        if not out.charge():
            break
        for role, paths in c["roles"].items():
            if not out.charge():
                break
            if role not in ROLES or role == "unknown":
                continue
            for path in paths:
                if not out.charge():
                    break
                if path in retained and retained[path]["component"] == c["path"]:
                    roles.setdefault(path, {})[role] = source_evidence(
                        out.data["source"], path, entries[path], "inherited-role-signal")
            if "work_units" in out.limited:
                break
        if "work_units" in out.limited:
            break
    return technology, roles, component_technology, component_manifest, manifest_paths


def retain_manifest_candidates(out, retained, entries, paths, authorities):
    by_scope = {}
    for declared in authorities.values():
        if not out.charge():
            return
        key = (declared["component"], declared["domain"], declared["responsibility"])
        by_scope.setdefault(key, []).append(declared)
    for path in sorted(paths):
        if not out.charge():
            break
        record = retained[path]
        component = record["component"]
        ev = source_evidence(out.data["source"], path, entries[path], "inherited-manifest")
        aid = identity("authority-candidate", out.data["source"]["commit"], path)
        row = {"id": aid, "component": component, "domain": "build-configuration",
               "responsibility": "build-definition", "path": path, "parent_id": None,
               "status": "inferred-candidate", "evidence_ids": [ev["id"]],
               "conflict_ids": []}
        group = [("evidence", ev), ("authority", row)]
        # Only an explicit matching scoped declaration is relevant; a candidate
        # never becomes a competing declared authority or wins automatically.
        for declared in by_scope.get((component, row["domain"], row["responsibility"]), []):
            if not out.charge():
                break
            if declared["path"] != path:
                finding = review_row("R05", component, path,
                    [ev["id"], *declared["evidence_ids"]], [aid, declared["id"]],
                    "review-candidate", "Retained manifest signal differs from declared authority.",
                    "Review the declared source; do not override it from a manifest signal.",
                    ("Verify the intended authoritative build definition",))
                group.append(("review_candidates", finding))
        if not out.retain(group):
            break


def authority_for(out, component, path):
    if out.authority_index is None:
        index = {}
        for row in out.data["authority"]:
            if not out.charge():
                return [], "unresolved"
            index.setdefault((row["component"], row["path"]), []).append(row)
        out.authority_index = index
    matches = out.authority_index.get((component, path), []) if path is not None else []
    if not out.charge(1 + len(matches)):
        return [], "unresolved"
    ids = [row["id"] for row in matches]
    if any(row["conflict_ids"] for row in matches):
        return ids, "conflict"
    if any(row["status"] == "declared" for row in matches):
        return ids, "declared"
    return ids, "inferred-candidate" if matches else "unresolved"


def placement_base(pid, component, artifact, kind, path, status, role, role_status,
                   technologies, evidence_ids, constraint_ids, authority_ids,
                   authority_status, rule_id=None):
    return {"id": pid, "component": component, "artifact_id": artifact,
            "kind": kind, "path": path, "status": status, "role": role,
            "role_status": role_status, "role_evidence_ids": list(evidence_ids) if role else [],
            "technology_ids": sorted(technologies), "authority_ids": authority_ids,
            "authority_status": authority_status, "evidence_ids": sorted(set(evidence_ids)),
            "constraint_ids": constraint_ids, "rule_id": rule_id,
            "rationale": "", "benefits": [], "drawbacks": [], "risks": [],
            "alternative_ids": [], "alternative_unavailable": None, "verification": []}


def observed_placements(out, retained, tech, roles, constraints, ctx, index):
    by_component = {}
    if not out.charge(len(ctx["artifacts"])):
        return
    artifacts = {a["id"]: a for a in ctx["artifacts"]}
    for c in constraints.values():
        if not out.charge():
            return
        by_component.setdefault(c["component"], []).append(c)
    for path, record in retained.items():
        if not out.charge():
            break
        component = record["component"]
        ptech = tech.get(path, {})
        proles = roles.get(path, {})
        role = next(iter(proles)) if len(proles) == 1 else None
        kind = "manifest" if record["kind"] == "manifest" else ("source" if
            any(t.startswith("language:") for t in ptech) else "file")
        evidence = list(record["evidence_ids"])
        ev_rows = []
        signals = list(ptech.values()) + ([proles[role]] if role else [])
        if not out.charge(len(signals)):
            break
        for ev in signals:
            ev_rows.append(("evidence", ev))
            evidence.append(ev["id"])
        aids, astate = authority_for(out, component, path)
        if "work_units" in out.limited:
            break
        applicable = []
        violations = []
        for c in by_component.get(component, []):
            if not out.charge():
                return
            target = artifacts.get(c["artifact_id"])
            if target is not None and target["preferred_path"] != path:
                continue
            # Component-wide required exact paths are existence requirements,
            # not a requirement that every observed file share one filename.
            if target is None and c["kind"] == "require-path":
                continue
            applicable.append(c["id"])
            if c["strength"] == "hard" and not satisfies(path, c):
                violations.append(c)
        pid = identity("observed-placement", out.data["source"]["commit"], path)
        row = placement_base(pid, component, None, kind, path, "observed",
                             role, "inferred" if role else "unresolved",
                             ptech, evidence, applicable, aids, astate)
        row["role_evidence_ids"] = [proles[role]["id"]] if role else []
        row["rationale"] = "Regular tracked leaf in the inherited component scope."
        row["benefits"] = ["Preserves the existing organization as observed."]
        row["drawbacks"] = ["Purpose and runtime use require separate verification."]
        row["risks"] = ["Observed placement is not proof that the layout meets requirements."]
        row["alternative_unavailable"] = "insufficient-evidence"
        row["verification"] = ["Confirm intended responsibility and relevant project configuration."]
        records = ev_rows + [("placements", row)]
        if not out.charge(len(violations)):
            break
        for c in violations:
            finding = review_row("R03", component, path,
                row["evidence_ids"] + c["evidence_ids"], [pid, c["id"]],
                "confirmed-conflict", "Observed path contradicts an explicit hard constraint.",
                "Review the constraint or propose a different placement without moving files.",
                ("Verify owner intent against the pinned source",))
            records.append(("review_candidates", finding))
        if not out.retain(records):
            break
    # A missing exact path is only a confirmed constraint violation if the
    # applicable observed coverage is complete and all entries were considered.
    if not out.limited and not out.excluded:
        for c in constraints.values():
            if not out.charge():
                break
            if (c["kind"] == "require-path" and c["strength"] == "hard" and
                    index.nodes.get(c["value"].lower(), (None, None))[0] != c["value"]):
                finding = review_row("R07", c["component"], c["value"],
                    c["evidence_ids"], [c["id"]], "confirmed-conflict",
                    "Explicit required path is missing from complete tracked coverage.",
                    "Review the requirement and propose the missing artifact if appropriate.",
                    ("Verify the declared path against the exact source tree",))
                out.retain([("review_candidates", finding)])


def active_constraints(out, constraints, artifact):
    rows = []
    for c in constraints.values():
        if not out.charge():
            return None
        if c["component"] == artifact["component"] and c["artifact_id"] in (None, artifact["id"]):
            rows.append(c)
    return rows


def focus_key(values, key):
    try:
        return values.index(key)
    except ValueError:
        return len(values)


def proposed_placements(out, ctx, constraints, retained, index,
                        component_technology, component_manifest, effective):
    focus_c = ctx["analysis"]["focus_components"]
    focus_a = ctx["analysis"]["focus_artifacts"]
    artifacts = ctx["artifacts"]
    intents = {}
    for a in artifacts:
        if not out.charge():
            return
        intent = intents.setdefault(a["component"], {"packages": 0, "commands": 0})
        if a["kind"] in ("source", "library", "manifest") and a["path_kind"] == "directory":
            intent["packages"] += 1
        if a["kind"] == "entrypoint":
            intent["commands"] += 1
    # Prepay the ordering pass; map focus priorities once instead of
    # repeatedly scanning the ordered focus arrays for every artifact.
    if not out.charge(len(artifacts) + len(focus_a) + len(focus_c)):
        return
    priority_a = {key: i for i, key in enumerate(focus_a)}
    priority_c = {key: i for i, key in enumerate(focus_c)}
    order = sorted(artifacts, key=lambda a: (priority_a.get(a["id"], len(focus_a)),
                   priority_c.get(a["component"], len(focus_c)), a["component"], a["id"]))
    pending = []
    for a in order:
        if not out.charge():
            return
        if effective == "custom" and (focus_c or focus_a) and (
                a["component"] not in focus_c and a["id"] not in focus_a):
            out.excluded_entry("scope-not-requested")
            continue
        component = a["component"]
        ev = input_evidence(out.data["context_sha256"], "artifacts", a["id"])
        ev_rows = [ev]
        technologies = set(a["technology_ids"])
        declared_roles = set()
        for t in ctx["technologies"]:
            if not out.charge():
                break
            if t["component"] == component and (t["role"] is None or a["role"] is None or t["role"] == a["role"]):
                technologies.add(t["technology_id"])
                ev_rows.append(input_evidence(out.data["context_sha256"], "technologies", t["id"]))
                if t["role"]:
                    declared_roles.add(t["role"])
        if out.work_units >= out.limits["work_units"]:
            # Exact exhaustion is not completion when this artifact still
            # needs a placement. Never publish an unfinished candidate set.
            out.hit("work_units")
            return
        if "work_units" in out.limited:
            return
        role = a["role"] or (next(iter(declared_roles)) if len(declared_roles) == 1 else None)
        # A retained manifest plus matching retained language evidence can
        # inform a convention, never declare the owner's selection.
        if not technologies and component_manifest.get(component) and role:
            for tid, source_ev in component_technology.get(component, {}).items():
                if not out.charge():
                    break
                if tid.startswith("language:"):
                    technologies.add(tid)
                    ev_rows.append(source_ev)
            if technologies:
                ev_rows.append(component_manifest[component])
        if "work_units" in out.limited:
            return
        chosen = {**a, "role": role}
        scoped_constraints = active_constraints(out, constraints, a)
        if scoped_constraints is None:
            return
        # The contradiction helper filters hard constraints and traverses
        # them at most twice; reserve those bounded passes before evaluating.
        if not out.charge(3 * len(scoped_constraints)):
            return
        bad = contradiction(scoped_constraints)
        candidates = []
        known = {"language:python", "language:javascript", "language:typescript",
                 "language:rust", "language:go", "language:c#"}
        specialized_unknown = bool(technologies - known) or not technologies or role is None
        if specialized_unknown:
            out.diagnostic("specialized-placement-unresolved", component)
        if not bad:
            # Five specialized rule-family predicates and the generic fallback
            # are bounded; charge the catalog match pass before calling it.
            if not out.charge(6):
                return
            for c in rule_candidates(chosen, technologies, intents[component]):
                if not out.charge(len(c["path"].split("/")) + 1):
                    return
                if (not portable(c["path"], out.limits, root=c["path_kind"] == "directory") or
                        not scoped(c["path"], component) or index.conflict(c["path"], c["path_kind"])):
                    out.diagnostic("proposal-portable-path-conflict", component)
                    continue
                # Exact collision with an excluded, unretained occupied leaf.
                if c["path"] in index.leaves and c["path"] not in retained:
                    out.diagnostic("proposal-occupied-unretained", component)
                    continue
                score = 0
                valid = True
                for constraint in scoped_constraints:
                    if not out.charge():
                        return
                    match = satisfies(c["path"], constraint)
                    if constraint["strength"] == "hard" and not match:
                        valid = False
                    if constraint["strength"] == "soft" and match:
                        score += 1
                if valid:
                    c["preference_count"] = score
                    candidates.append(c)
        candidates.sort(key=lambda c: (-c["preference_count"],
            not (c["path"] in retained or c["path"].lower() in index.nodes),
            c["rule_id"], c["path"]))
        pending.append((a, role, technologies, ev_rows, scoped_constraints, bad, candidates))
    # Do not pick a winner between incompatible selected proposals. Alternatives
    # are options for the same intent, not additional chosen destinations.
    chosen_index = PathIndex()
    selected_owners = {}
    for a, role, technologies, ev_rows, cs, bad, candidates in pending:
        if not candidates:
            continue
        if not out.charge(len(candidates[0]["path"].split("/")) + 1):
            # Every selected destination must participate before any is
            # emitted; a partial collision index cannot prove safety.
            return
        selected = candidates[0]
        chosen_index.add(selected["path"], selected["path_kind"])
        selected_owners.setdefault(selected["path"].lower(), []).append(a["id"])
    for a, role, technologies, ev_rows, cs, bad, candidates in pending:
        if not out.charge():
            break
        pid = identity("placement", a["component"], a["id"])
        related = [c["id"] for c in cs]
        input_ids = [e["id"] for e in ev_rows] + [i for c in cs for i in c["evidence_ids"]]
        chosen = candidates[0] if candidates else None
        if chosen and not out.charge(len(chosen["path"].split("/"))):
            break
        collision = bool(chosen and (chosen_index.conflict(chosen["path"], chosen["path_kind"]) or
            (chosen["path_kind"] == "file" and len(selected_owners.get(chosen["path"].lower(), [])) > 1)))
        if collision:
            chosen = None
        path = chosen["path"] if chosen else None
        aids, astate = authority_for(out, a["component"], path)
        if "work_units" in out.limited:
            break
        row = placement_base(pid, a["component"], a["id"], a["kind"], path,
            "proposed" if chosen else "unresolved", role, "declared" if role else "unresolved",
            technologies, input_ids, related, aids, astate,
            chosen["rule_id"] if chosen else None)
        records = [("evidence", e) for e in ev_rows]
        if chosen:
            rule = rule_evidence(chosen["rule_id"])
            records.append(("evidence", rule))
            row["evidence_ids"] = sorted(set(row["evidence_ids"] + [rule["id"]]))
            row["rationale"] = "Conditional placement for the explicitly declared artifact and scoped constraints."
            row["benefits"] = chosen["benefits"]
            row["drawbacks"] = chosen["drawbacks"]
            row["risks"] = ["Verify project configuration; placement is not proof of compatibility.",
                            "Path availability is conditional when observed coverage is incomplete."]
            row["verification"] = chosen["verification"]
            alternatives = candidates[1:] if effective in ("detailed", "comprehensive", "custom") else []
            for alt in alternatives:
                if not out.charge(len(alt["path"].split("/")) + len(chosen["path"].split("/")) + 1):
                    break
                if chosen_index.conflict_except(alt["path"], alt["path_kind"],
                                                chosen["path"], chosen["path_kind"]):
                    continue
                if alt["path_kind"] == "file" and any(
                        x != a["id"] for x in selected_owners.get(alt["path"].lower(), [])):
                    continue
                arule = rule_evidence(alt["rule_id"])
                alt_id = identity("alternative", pid, alt["rule_id"], alt["path"])
                alternative = {"id": alt_id, "placement_id": pid, "path": alt["path"],
                    "status": "proposed", "rule_id": alt["rule_id"],
                    "evidence_ids": sorted(set(input_ids + [arule["id"]])),
                    "constraint_ids": related, "rationale": "Distinct conditional arrangement for the same artifact.",
                    "benefits": alt["benefits"], "drawbacks": alt["drawbacks"],
                    "risks": ["Verify configuration and constraints before adoption."],
                    "verification": alt["verification"]}
                row["alternative_ids"].append(alt_id)
                records.extend((("evidence", arule), ("alternatives", alternative)))
            if not row["alternative_ids"]:
                row["alternative_unavailable"] = ("not-requested" if effective in ("overview", "standard")
                    else "budget" if out.limited else "no-distinct-candidate")
            records.append(("proposals", {"id": identity("proposal", pid, path),
                "path": path, "kind": a["kind"], "component": a["component"],
                "placement_id": pid, "status": "proposed"}))
        else:
            row["rationale"] = ("Explicit hard constraints conflict." if bad else
                "Proposed paths collide across declared artifacts." if collision else
                "No supported safe placement established from retained evidence and constraints.")
            row["benefits"] = ["Avoids an unsupported layout decision."]
            row["drawbacks"] = ["A placement remains unresolved."]
            row["risks"] = ["Do not infer compatibility or availability from missing evidence."]
            row["verification"] = ["Clarify explicit artifact intent and constraints before adoption."]
            row["alternative_unavailable"] = ("conflict" if bad or collision or cs else
                                              "budget" if out.limited else "insufficient-evidence")
            if bad or collision:
                ids = [c["id"] for c in bad] + [pid]
                finding = review_row("R02" if bad else "R01", a["component"], None,
                    input_ids, ids, "confirmed-conflict", row["rationale"],
                    "Resolve conflicting declarations before selecting a placement.", row["verification"])
                records.append(("review_candidates", finding))
            elif effective in ("detailed", "comprehensive", "custom"):
                records.append(("review_candidates", review_row("R06", a["component"], None,
                    input_ids, [pid], "unresolved", row["rationale"],
                    "Supply explicit requirements or evidence.", row["verification"])))
        records.append(("placements", row))
        if not out.retain(records):
            break


def source_free_goal_rows(out, goals, ctx):
    if ctx["artifacts"]:
        return
    for goal in goals:
        if not out.charge():
            break
        if not portable(goal["component"], out.limits, root=True):
            raise ValueError("source-free goal component is not portable")
        text_value(goal["need"])
        ev = input_evidence(out.data["context_sha256"], "goals",
                            goal["component"] + ":" + goal["role"])
        pid = identity("goal-placement", goal["component"], goal["role"])
        row = placement_base(pid, goal["component"], None, "unresolved", None,
            "unresolved", goal["role"], "declared", [], [ev["id"]], [], [], "unresolved")
        row.update({"rationale": "Goal does not declare an artifact or selected technology.",
                    "benefits": ["Preserves the declared requirement."],
                    "drawbacks": ["No specific placement is established."],
                    "risks": ["Do not invent an implementation from a goal."],
                    "alternative_unavailable": "insufficient-evidence",
                    "verification": ["Declare artifact needs and selected technologies."]})
        if not out.retain([("evidence", ev), ("placements", row)]):
            break


def build_structure(source, entries, groups, components, discovery, architecture,
                    goals, context, project):
    # The inherited architecture projection is passed by the registry for
    # compatibility, but its output limits must not affect this projection.
    plan_only = source is None
    ctx, context_sha = normalize_context(context, goals, project, plan_only=plan_only)
    limits = ctx["analysis"]["budgets"]
    tech_ids = set()
    if plan_only:
        for a in ctx["artifacts"]:
            tech_ids.update(a["technology_ids"])
        tech_ids.update(t["technology_id"] for t in ctx["technologies"])
        roots = len({a["component"] for a in ctx["artifacts"] + ctx["technologies"] +
                     ctx["authorities"] + ctx["constraints"]} | {g["component"] for g in goals})
        count = len(ctx["artifacts"])
        incomplete = False
    else:
        count = len(entries)
        roots = len(components)
        incomplete = any(c["status"] == "partial" for c in discovery.get("coverage", []))
        for row in discovery.get("technologies", []):
            tech_ids.add(row["technology_id"])
            if len(tech_ids) > 32:
                break
    requested = ctx["analysis"]["profile"]
    effective, reason = profile_for(requested, count, roots, len(tech_ids), incomplete)
    out = Projection("plan-only" if plan_only else "repository", source, context_sha,
        limits, {"requested_profile": requested, "effective_profile": effective,
                 "reason": reason,
                 "focus": {"components": ctx["analysis"]["focus_components"],
                           "artifacts": ctx["analysis"]["focus_artifacts"]},
                 "presentation": ctx["presentation"]})
    families = (FAMILIES[:2] if effective == "overview" else
                FAMILIES[:4] if effective == "standard" else FAMILIES)
    for family in families:
        out.family_states[family] = "evaluated"
    # The focus lookup pass is needed only for explicitly requested focus.
    # Charge declaration entries and focus keys before indexing them.
    focus_count = len(ctx["analysis"]["focus_components"]) + len(ctx["analysis"]["focus_artifacts"])
    if focus_count and not out.charge(2 * len(ctx["artifacts"]) + len(ctx["technologies"]) + 2 * focus_count):
        return out.finish()
    known_components = {a["component"] for a in ctx["artifacts"]} if focus_count else set()
    if focus_count:
        known_components.update(a["component"] for a in ctx["technologies"])
    for c in components:
        if not out.charge():
            break
        if focus_count:
            known_components.add(c["path"])
    for focus in ctx["analysis"]["focus_components"]:
        if focus not in known_components:
            out.diagnostic("unresolved-focus-component", focus)
    known_artifacts = {a["id"] for a in ctx["artifacts"]}
    for focus in ctx["analysis"]["focus_artifacts"]:
        if focus not in known_artifacts:
            out.diagnostic("unresolved-focus-artifact")
    focus_components = list(ctx["analysis"]["focus_components"])
    by_artifact_id = {a["id"]: a["component"] for a in ctx["artifacts"]} if focus_count else {}
    for aid in ctx["analysis"]["focus_artifacts"]:
        component = by_artifact_id.get(aid)
        if component is not None and component not in focus_components:
            focus_components.append(component)
    index, retained = (PathIndex(), {}) if plan_only else observed_inventory(
        out, entries, groups, components, goals, focus=focus_components,
        focused_only=effective == "custom" and bool(focus_components))
    constraints, authorities = retain_declarations(out, ctx)
    if constraints is None:
        out.family_states["basic-placement"] = "partial"
        return out.finish()
    if ctx["authorities"] and not authorities:
        out.family_states["authority"] = "partial"
        out.family_states["basic-placement"] = "partial"
        return out.finish()
    technology, roles, component_tech, component_manifests, manifest_paths = (
        ({}, {}, {}, {}, set()) if plan_only else
        collect_source_signals(out, entries, retained, components, discovery))
    if not plan_only:
        if effective != "overview":
            retain_manifest_candidates(out, retained, entries, manifest_paths, authorities)
        observed_placements(out, retained, technology, roles, constraints, ctx, index)
    if ctx["artifacts"]:
        proposed_placements(out, ctx, constraints, retained, index,
                            component_tech, component_manifests, effective)
    elif plan_only:
        source_free_goal_rows(out, goals, ctx)
    return out.finish()


# Report and publication safety. Product analysis remains network-free; the
# inherited Git entry point supplies read-only destination ownership checks.
import os
from pathlib import Path
import shutil
import stat
import tempfile

REVIEW_NAMES = ("code-stack.json", "REPORT.md", "receipt.json")
PLAN_NAMES = ("structure-plan.json", "REPORT.md", "structure-plan-receipt.json")
UNSET = object()
PUBLISH_LOCK = ".code-stack-publish.lock"


def render_structure(section, safe):
    """Render a bounded view of retained records, never a second analysis."""
    limit = section["analysis"]["limits"]["report_bytes"]
    presentation = section["analysis"]["presentation"]
    lines = []
    size = 0

    def add(line, *, required=True, reserve=0):
        nonlocal size
        needed = len(line.encode("utf-8")) + 1
        if size + needed + reserve > limit:
            if required:
                raise ValueError("mandatory structure report information exceeds byte budget")
            return False
        lines.append(line)
        size += needed
        return True

    def refs(ids):
        return ", ".join(safe(i) for i in ids) or "none"

    add("")
    add("## Repository structure intelligence")
    add("")
    add("Mode: " + safe(section["mode"]) + "; rule catalog " + str(section["rule_catalog_version"]))
    add("Analysis: " + safe(section["analysis"]["effective_profile"]) +
        " (" + safe(section["analysis"]["reason"]) + ")")
    add("Coverage: " + safe(section["coverage"]["status"]))
    add("Input identity: " + safe(section["context_sha256"] or "no explicit structure context"))
    if section["source"]:
        add("Source: " + safe(section["source"]["commit"]))
    else:
        add("Source: none; explicit context-only proposals, not observed implementation.")
    for family in section["coverage"]["families"]:
        add("- " + safe(family["family"]) + " · " + safe(family["status"]))
    for key, count in section["coverage"]["retained_counts"].items():
        add("- Retained " + safe(key) + ": " + str(count))
    for key, count in section["coverage"]["excluded_counts"].items():
        add("- Excluded " + safe(key) + ": " + str(count))
    for cap in section["coverage"]["limits_hit"]:
        add("- Limit reached: " + safe(cap))
    for item in section["diagnostics"]:
        add("- Diagnostic: " + safe(item["code"]) + " · " +
            safe(item["scope"] or "scope not specified") + " · " + str(item["count"]))
    for limitation in section["limitations"]:
        add("- Limitation: " + safe(limitation))

    # Material conflict/uncertainty and verification cannot be suppressed
    # by selecting a concise view or omitting an optional presentation table.
    add("")
    add("### Conflicts, uncertainty and verification")
    for row in section["review_candidates"]:
        if row["status"] in ("confirmed-conflict", "unresolved") or row["code"] in ("R04", "R05"):
            add("- " + safe(row["id"]) + " · " + safe(row["status"]) +
                " · " + safe(row["component"]) + " · " + safe(row["rationale"]) +
                " · Recommendation: " + safe(row["recommendation"]) +
                " · Evidence: " + refs(row["evidence_ids"]) +
                " · Verify: " + safe("; ".join(row["verification"])))
    for row in section["placements"]:
        add("- " + safe(row["id"]) + " · " + safe(row["status"]) +
            " · " + safe(row["path"] or "unresolved path") +
            " · role " + safe(row["role_status"]) +
            " · authority " + safe(row["authority_status"]) +
            " · alternative " + safe(row["alternative_unavailable"] or "retained") +
            " · Evidence: " + refs(row["evidence_ids"]) +
            " · Verify: " + safe("; ".join(row["verification"])))

    # Optional full rows can be omitted only with a truthful count.
    # Reserve a short notice for every view; never truncate a row.
    views = {
        "hierarchy": ("directories", "observed_paths", "proposals"),
        "placements": ("placements", "constraints"),
        "authority": ("authority",),
        "alternatives": ("alternatives",),
        "review": ("review_candidates",),
    }
    depth = presentation["depth"]
    reserve = 4096
    for view in VIEWS:
        if view not in presentation["views"]:
            add("- View not requested: " + safe(view))
            continue
        sections = views[view]
        total = sum(len(section[name]) for name in sections)
        if not add("", required=False, reserve=reserve) or not add(
                "### " + view.title(), required=False, reserve=reserve):
            add("- View " + view + ": " + str(total) + " rows available in structured output.")
            continue
        shown = 0
        for name in sections:
            for row in section[name]:
                pieces = [safe(row["id"]), safe(name),
                          safe(row.get("path") or row.get("component") or "not specified")]
                for key in ("kind", "status", "role", "domain", "responsibility", "rule_id"):
                    if row.get(key) is not None:
                        pieces.append(key + " " + safe(row[key]))
                if row.get("evidence_ids"):
                    pieces.append("evidence " + refs(row["evidence_ids"]))
                if depth != "concise":
                    for key in ("rationale", "recommendation"):
                        if row.get(key):
                            pieces.append(safe(row[key]))
                    for key in ("benefits", "drawbacks", "risks", "verification"):
                        if row.get(key):
                            pieces.append(key + ": " + safe("; ".join(row[key])))
                if depth == "detailed":
                    for key in ("components", "constraint_ids", "authority_ids",
                                "alternative_ids", "related_ids", "conflict_ids"):
                        if row.get(key):
                            pieces.append(key + ": " + refs(row[key]))
                if add("- " + " · ".join(pieces), required=False, reserve=reserve):
                    shown += 1
        if shown < total:
            add("- " + str(total - shown) + " optional rows omitted from this view; see structured records.")
    return lines


def unsafe_stat(info):
    return (stat.S_ISLNK(info.st_mode) or
            bool(getattr(info, "st_file_attributes", 0) &
                 getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)))


def optional_stat(path):
    try:
        return path.lstat()
    except FileNotFoundError:
        return None


def safe_directory(path):
    path = Path(path)
    if ".." in path.parts:
        raise ValueError("output path must not contain parent traversal")
    absolute = Path(os.path.abspath(path))
    for candidate in reversed((absolute, *absolute.parents)):
        info = optional_stat(candidate)
        if info is not None and (unsafe_stat(info) or not stat.S_ISDIR(info.st_mode)):
            raise ValueError("output ancestor is not a safe directory")
    return absolute


def file_digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            result.update(chunk)
    return result.hexdigest()


def existing_review(output, expected_project=None, expected_repository=UNSET, *, snapshot=False):
    """Check byte consistency, not authenticity, of a prior report trio."""
    known = set(REVIEW_NAMES + PLAN_NAMES)
    found = set()
    if output.exists():
        with os.scandir(output) as iterator:
            for item in iterator:
                if item.name.lower() in {name.lower() for name in known}:
                    if item.name not in known:
                        raise ValueError("portable output filename collision")
                    info = Path(item.path).lstat()
                    if unsafe_stat(info) or not stat.S_ISREG(info.st_mode):
                        raise ValueError("unsafe existing report file")
                    found.add(item.name)
    if not found:
        return None
    if found != set(REVIEW_NAMES):
        raise ValueError("incomplete or incompatible report set; use a new output directory")
    registry_bytes = (output / "code-stack.json").read_bytes()
    receipt_bytes = (output / "receipt.json").read_bytes()
    old = json.loads(registry_bytes.decode("utf-8"))
    receipt = json.loads(receipt_bytes.decode("utf-8"))
    if (not isinstance(old, dict) or old.get("schema_version") != 3 or
            not isinstance(receipt, dict) or receipt.get("receipt_version") != 1 or
            receipt.get("result") != "pass" or
            receipt.get("source_commit") != old.get("source_commit") or
            receipt.get("source_repository") != old.get("source_repository") or
            receipt.get("source_ref") != old.get("source_ref") or
            receipt.get("package_version") != old.get("package_version") or
            (expected_project is not None and old.get("project") != expected_project) or
            (expected_repository is not UNSET and old.get("source_repository") != expected_repository)):
        raise ValueError("incompatible prior review identity or receipt")
    digests = receipt.get("outputs_sha256")
    actual = {"code-stack.json": hashlib.sha256(registry_bytes).hexdigest(),
              "REPORT.md": file_digest(output / "REPORT.md")}
    if not isinstance(digests, dict) or digests != actual:
        raise ValueError("prior review output digest mismatch")
    if snapshot:
        return (old, tuple(actual[name] for name in REVIEW_NAMES[:2]) +
                (hashlib.sha256(receipt_bytes).hexdigest(),))
    return old


def preflight_output(output, *, plan_only=False, project=None, repository=UNSET, snapshot=False):
    path = safe_directory(output)
    if plan_only:
        if optional_stat(path) is not None:
            raise ValueError("source-free planning requires a brand-new output directory")
        return path, None
    return path, existing_review(path, project, repository, snapshot=snapshot)


def git_path(raw):
    # Git emits one LF terminator. Do not strip filesystem whitespace.
    if not raw.endswith(b"\n"):
        raise ValueError("Git filesystem path lacks its output terminator")
    return raw[:-1].decode("utf-8", "strict")


def target_output_safety(repo, revision, output):
    from audit import git, decode_paths
    # These are read-only Git queries for write isolation, not observations
    # about the target's technical organization.
    bare = git(repo, "rev-parse", "--is-bare-repository").decode().strip() == "true"
    root = Path(git_path(git(repo, "rev-parse", "--show-toplevel"))) if not bare else Path(repo)
    root = root.resolve()
    git_dir = Path(git_path(git(repo, "rev-parse", "--absolute-git-dir"))).resolve()
    common = Path(git_path(git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")))
    if not common.is_absolute():
        common = Path(repo) / common
    metadata = (git_dir, common.resolve())
    # Check the original path for symlink/reparse ancestors BEFORE resolving.
    # Both Git's root and the output must use the same canonical filesystem
    # namespace (including Windows short/long path aliases).
    output = safe_directory(output).resolve()
    candidates = (output, *(output / name for name in (*REVIEW_NAMES, PUBLISH_LOCK)))
    def fold(path):
        return tuple(part.casefold() for part in path.parts)
    def overlaps(a, b):
        return a[:len(b)] == b or b[:len(a)] == a
    for candidate in candidates:
        if any(fold(candidate)[:len(fold(meta))] == fold(meta) for meta in metadata):
            raise ValueError("output would enter Git metadata")
    if bare:
        return
    relative = []
    for candidate in candidates:
        try:
            rel = candidate.relative_to(root)
        except ValueError:
            # Windows case-insensitive relative matching is supplied by Path;
            # on Linux portable aliases still cannot overwrite existing files.
            if fold(candidate)[:len(fold(root))] != fold(root):
                continue
            rel = Path(*candidate.parts[len(root.parts):])
        relative.append((candidate == output, fold(rel)))
    if not relative:
        return
    # Index and exact pinned tree are both consulted only for output safety.
    tracked = (decode_paths(git(root, "ls-files", "-z")) +
               decode_paths(git(root, "ls-tree", "-r", "-z", "--name-only", revision)))
    for path in tracked:
        parts = tuple(p.casefold() for p in path.split("/"))
        for is_directory, rel in relative:
            if (rel[:len(parts)] == parts or
                    (not is_directory and overlaps(rel, parts))):
                raise ValueError("output would replace tracked source or collide with a tracked path")


def publish_files(files, output, *, plan_only=False, project=None,
                  repository=UNSET, safety=None, expected_previous=UNSET):
    """Receipt-last bounded publication, without a crash-atomicity claim."""
    names = PLAN_NAMES if plan_only else REVIEW_NAMES
    if tuple(files) != names or not all(isinstance(files[name], str) for name in names):
        raise ValueError("invalid output artifact set")
    output, previous = preflight_output(output, plan_only=plan_only,
                                       project=project, repository=repository, snapshot=True)
    if expected_previous is not UNSET and previous != expected_previous:
        raise ValueError("output changed since review build; reconcile before refreshing")
    if safety is not None:
        safety(output)
    created = False
    if plan_only:
        output.mkdir(exist_ok=False)
        created = True
    else:
        output.mkdir(parents=True, exist_ok=True)
    safe_directory(output)
    receipt_name = names[-1]
    lock = None
    try:
        if not plan_only:
            # Atomic exclusive mkdir for cooperating POSIX/Windows writers.
            # Never remove or take over another writer's existing lock.
            candidate = output / PUBLISH_LOCK
            candidate.mkdir(exist_ok=False)
            lock = candidate
            if safety is not None:
                safety(output)
            current = existing_review(output, project, repository, snapshot=True)
            if current != previous:
                raise ValueError("output changed before acquiring publication ownership")
        with tempfile.TemporaryDirectory(dir=output) as stage_name:
            stage = Path(stage_name)
            for name in names:
                (stage / name).write_bytes(files[name].encode("utf-8"))
            backups = stage / "prior"
            if previous is not None:
                backups.mkdir()
                for name in names:
                    shutil.copyfile(output / name, backups / name)
            # Validate again immediately before first final-file mutation.
            safe_directory(output)
            if safety is not None:
                safety(output)
            current = existing_review(output, project, repository, snapshot=True) if not plan_only else None
            if current != previous:
                raise ValueError("output changed during preflight")
            if plan_only and any(optional_stat(output / name) is not None for name in PLAN_NAMES):
                raise ValueError("plan destination changed during preflight")
            try:
                if previous is not None:
                    (output / receipt_name).unlink()
                for name in names:
                    os.replace(stage / name, output / name)
            except OSError:
                # A failed publication must not leave a success receipt for
                # mismatched output bytes. Best effort restore the verified
                # prior set, with its receipt again written last.
                try:
                    (output / receipt_name).unlink(missing_ok=True)
                except OSError:
                    pass
                if previous is not None:
                    try:
                        for name in names:
                            os.replace(backups / name, output / name)
                    except OSError:
                        try:
                            (output / receipt_name).unlink(missing_ok=True)
                        except OSError:
                            pass
                elif plan_only:
                    for name in names:
                        try:
                            (output / name).unlink(missing_ok=True)
                        except OSError:
                            pass
                raise
    except (OSError, ValueError):
        if created:
            # Remove only an empty directory created by this operation.
            try:
                output.rmdir()
            except OSError:
                pass
        raise
    finally:
        if lock is not None:
            lock.rmdir()
