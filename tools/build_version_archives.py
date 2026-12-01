"""Build and verify native Veraphify archives for the four pinned Code Stack snapshots."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
REPO = "vixttha/Code-Stack"
PRODUCER = "6af3c2025be3f51e02dca4e4502088c526aae6d1"
EXPECTED = {
    "v0.0.1": "1d9c7142599193c43f70769e0f8388761c7d1bd5",
    "v0.0.2": "0d291a47f5ab8f6ea3f9b64aecc82aa3617be052",
    "v0.0.3": "61a894a2fe8157a2a23c4e2ea2ecf850a9e700de",
    "v0.0.3.1": "da61fb92b41f024481b739709757954bdd56ded1",
}

def run(args, cwd=None):
    return subprocess.check_output([str(x) for x in args], cwd=cwd)

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def read(path):
    return json.loads(path.read_text(encoding="utf-8"))

def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise ValueError(f"Refusing to overwrite {path}")
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")

def verify_originals(source, catalog):
    for original in catalog["historical_originals"]:
        path = ROOT / original["path"]
        version, name = path.parts[-2:]
        original_path = f"graphify/{version}/{name}"
        sha = EXPECTED[version]
        assert path.read_bytes() == run(["git", "show", f"{sha}:{original_path}"], source)
        assert run(["git", "hash-object", path]).decode().strip() == original["sha"]
    for version in list(EXPECTED)[:3]:
        folder = ROOT / "historical" / version
        receipt = read(folder / "receipt.json")
        assert digest(folder / "graph.json") == receipt["graph_sha256"]
        graph = read(folder / "graph.json")
        assert len(graph["nodes"]) == receipt["nodes"]
        assert len(graph["links"]) == receipt["edges"]
        for path, blob in receipt["source_blobs"].items():
            assert run(["git", "rev-parse", f"{EXPECTED[version]}:{path}"], source).decode().strip() == blob

def main():
    catalog = read(ROOT / "catalog.json")
    assert {v["version"]: v["source_commit"] for v in catalog["versions"]} == EXPECTED
    if (ROOT / "archive-pins.json").exists() or list((ROOT / "archives").glob("*.json")):
        raise ValueError("Existing archives or pins: refusing replacement")
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        source = work / "source"
        kit = work / "kit"
        for path in (source, kit):
            path.mkdir()
            run(["git", "init", "-q"], path)
        for sha in EXPECTED.values():
            run(["git", "fetch", "-q", "--no-tags", "--depth=1", f"https://github.com/{REPO}.git", sha], source)
            assert run(["git", "rev-parse", f"{sha}^{{commit}}"], source).decode().strip() == sha
        run(["git", "fetch", "-q", "--no-tags", "--depth=1", "https://github.com/vixttha/Blender-Agent-Refinement-Toolkit.git", PRODUCER], kit)
        run(["git", "checkout", "-q", "--detach", PRODUCER], kit)
        assert run(["git", "rev-parse", "HEAD"], kit).decode().strip() == PRODUCER
        producer = kit / "versions" / "v0.0.8"
        env = work / "venv"
        run([sys.executable, "-m", "venv", env])
        python = env / "bin" / "python"
        run([python, "-m", "pip", "install", "--require-hashes", "--no-deps", "--only-binary=:all:", "-r", producer / "requirements.txt"])
        run([python, "-m", "pip", "check"])
        os.environ["PATH"] = str(env / "bin") + os.pathsep + os.environ["PATH"]
        os.environ["GRAPHIFY_QUERY_LOG_DISABLE"] = "1"
        os.environ["PYTHONHASHSEED"] = "0"
        verify_originals(source, catalog)
        archive = ROOT / "archives"
        cli = ROOT / "veraphifiy.mjs"
        pins = []
        for row in catalog["versions"]:
            version = row["version"]
            sha = EXPECTED[version]
            manifest_path = ROOT / "manifests" / (version + ".json")
            manifest = read(manifest_path)
            assert manifest["source_commit"] == sha and manifest["repository"] == REPO
            assert len(manifest["features"]) == row["features"]
            out = ROOT / "evidence" / version
            if out.exists():
                raise ValueError("Evidence directory exists")
            print(f"Building {version} at {sha}", flush=True)
            print(run([python, producer / "evidence_map.py", manifest_path, out], source).decode(), flush=True)
            receipt = read(out / "receipt.json")
            assert receipt["mcp_verified"] is True and receipt["source_commit"] == sha
            assert receipt["repository"] == REPO and digest(out / "graph.json") == receipt["graph_sha256"]
            # Independently rebuild and compare the graph and receipt.
            print(run([python, producer / "evidence_map.py", manifest_path, out, "--check"], source).decode(), flush=True)
            opts = ["--archive", archive, "--project", REPO, "--version", version, "--source", sha]
            before = {p.name: digest(p) for p in archive.glob("*.json")}
            imported = json.loads(run(["node", cli, "import", *opts, "--checkout", source, "--evidence", out]))
            pin = imported["archive_sha256"]
            assert all(digest(archive / name) == h for name, h in before.items())
            added = set(p.name for p in archive.glob("*.json")) - set(before)
            assert len(added) == 1
            entry = archive / added.pop()
            assert digest(entry) == pin
            verified = json.loads(run(["node", cli, "verify", *opts, "--archive-sha256", pin]))
            assert verified["archive_sha256"] == pin
            lookups = []
            for feature in manifest["features"]:
                if "implemented_in" not in feature:
                    continue
                identity = "feature:" + feature["id"]
                lookup = json.loads(run(["node", cli, "lookup", *opts, "--archive-sha256", pin, "--feature", identity]))
                expected = []
                for ref in feature["implemented_in"]:
                    lines = run(["git", "show", f"{sha}:{ref['path']}"], source).decode().splitlines()
                    matches = [i for i, line in enumerate(lines, 1) if line.strip() == ref["anchor"]]
                    assert len(matches) == 1
                    expected.append({"path": ref["path"], "line": matches[0]})
                assert lookup["citations"] == expected
                lookups.append({"feature": identity, "result": lookup})
            write(out / "verification.json", {"import": imported, "verify": verified, "lookups": lookups, "run_id": os.environ.get("GITHUB_RUN_ID"), "run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT"), "build_commit": os.environ.get("GITHUB_SHA")})
            pins.append({"version": version, "source_commit": sha, "archive_path": entry.relative_to(ROOT).as_posix(), "archive_sha256": pin, "graph_sha256": receipt["graph_sha256"], "nodes": receipt["nodes"], "edges": receipt["edges"], "features": len(manifest["features"]), "implementation_lookups": len(lookups), "status": row["status"]})
        assert len(list(archive.glob("*.json"))) == len(EXPECTED)
        for pin in pins:
            assert digest(ROOT / pin["archive_path"]) == pin["archive_sha256"]
            verified = json.loads(run(["node", cli, "verify", "--archive", archive, "--project", REPO, "--version", pin["version"], "--source", pin["source_commit"], "--archive-sha256", pin["archive_sha256"]]))
            assert verified["archive_sha256"] == pin["archive_sha256"]
        verify_originals(source, catalog)
        write(ROOT / "archive-pins.json", {"schema_version": 1, "repository": REPO, "producer_commit": PRODUCER, "veraphify_version": "v0.0.9", "build_commit": os.environ.get("GITHUB_SHA"), "run_id": os.environ.get("GITHUB_RUN_ID"), "run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT"), "versions": pins})
        print(json.dumps(pins, indent=2), flush=True)

if __name__ == "__main__":
    main()
