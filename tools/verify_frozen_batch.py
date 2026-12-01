"""Read-only native replay of the frozen Code Stack archive batch."""
import hashlib
import json
from pathlib import Path
import subprocess
ROOT = Path(__file__).resolve().parents[1]
def read(path):
    return json.loads(path.read_text(encoding="utf-8"))
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def run(args):
    return subprocess.check_output([str(x) for x in args], cwd=ROOT)
def main():
    freeze = read(ROOT / "freeze.json")
    pins = read(ROOT / "archive-pins.json")
    catalog = read(ROOT / "catalog.json")
    assert freeze["versions"] == pins["versions"]
    assert len(pins["versions"]) == 4
    assert run(["git", "status", "--porcelain"]) == b""
    for item in freeze["frozen_files"]:
        path = ROOT / item["path"]
        assert run(["git", "hash-object", path]).decode().strip() == item["blob"], item
        entry = run(["git", "ls-tree", "HEAD", "--", item["path"]]).decode().strip()
        assert entry == f'{item["mode"]} blob {item["blob"]}\t{item["path"]}', item
    for row in pins["versions"]:
        version = row["version"]
        folder = ROOT / "evidence" / version
        receipt = read(folder / "receipt.json")
        recorded = read(folder / "verification.json")
        assert receipt["source_commit"] == row["source_commit"] and receipt["mcp_verified"] is True
        assert digest(folder / "graph.json") == row["graph_sha256"]
        assert digest(ROOT / row["archive_path"]) == row["archive_sha256"]
        assert digest(folder / "receipt.json") == recorded["verify"]["receipt_sha256"]
        cat = next(x for x in catalog["versions"] if x["version"] == version)
        assert cat["archive_status"] == "native_verified_published" and cat["archive_sha256"] == row["archive_sha256"]
        opts = ["--archive", ROOT / "archives", "--project", pins["repository"], "--version", version, "--source", row["source_commit"], "--archive-sha256", row["archive_sha256"]]
        result = json.loads(run(["node", ROOT / "veraphifiy.mjs", "verify", *opts]))
        assert result == recorded["verify"]
        assert len(recorded["lookups"]) == row["implementation_lookups"]
        for lookup in recorded["lookups"]:
            result = json.loads(run(["node", ROOT / "veraphifiy.mjs", "lookup", *opts, "--feature", lookup["feature"]]))
            assert result == lookup["result"]
        print(f'{version}: archive, graph, receipt and {row["implementation_lookups"]} native lookups verified')
    for row in catalog["historical_originals"]:
        assert run(["git", "hash-object", ROOT / row["path"]]).decode().strip() == row["sha"]
    for version in ("v0.0.1", "v0.0.2", "v0.0.3"):
        path = ROOT / "historical" / version
        assert digest(path / "graph.json") == read(path / "receipt.json")["graph_sha256"]
    assert run(["git", "status", "--porcelain"]) == b""
    print("Frozen batch read-only replay passed")
if __name__ == "__main__":
    main()
