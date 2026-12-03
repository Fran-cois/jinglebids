"""Write MANIFEST.json with SHA-256 hashes of the frozen data files."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def build_manifest():
    files = {}
    sites = DATA_DIR / "sites.csv"
    files["sites.csv"] = {"sha256": sha256_file(sites), "exists": True}
    labels = DATA_DIR / "labels.json"
    files["labels.json"] = {
        "sha256": sha256_file(labels) if labels.exists() else None,
        "exists": labels.exists(),
    }
    snapshots = DATA_DIR / "snapshots"
    if snapshots.exists():
        for path in sorted(p for p in snapshots.rglob("*") if p.is_file()):
            relative = path.relative_to(DATA_DIR).as_posix()
            files[relative] = {"sha256": sha256_file(path), "exists": True}
    return {
        "created_at": utc_now(),
        "files": files,
        "labels_note": "labels.json is absent until human confirmation; rerun freeze after confirmation",
    }


def main():
    manifest = build_manifest()
    path = DATA_DIR / "MANIFEST.json"
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {path} with {len(manifest['files'])} file entries")


if __name__ == "__main__":
    main()
