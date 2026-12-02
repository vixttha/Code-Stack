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
                return result
            return json.loads(prefix.decode("utf-8"))
        if plan_only:
            raise ValueError("source-free context exceeds byte limit")
        stream.seek(0)
        if top_level_structure_stream(stream):
            raise ValueError("explicit structure context exceeds byte limit")
        stream.seek(0)
        return json.load(stream)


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
    return structure, digest(normalized) if explicit or plan_only else None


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
