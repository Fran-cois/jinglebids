"""Load frozen sites, snapshots and human-confirmed labels."""
import csv
import json
from pathlib import Path

from review.types import Page, SiteSnapshot

DATA_DIR = Path(__file__).resolve().parent


def _read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_sites(split="all", source="keenable", data_dir=None):
    """Return frozen site snapshots in sites.csv order.

    split is "all", "dev" or "heldout"; source is "keenable" or "raw".
    data_dir defaults to review/data; another use case passes its own folder
    (same layout: sites.csv, labels.json, snapshots/).
    """
    base = Path(data_dir) if data_dir else DATA_DIR
    if split not in ("all", "dev", "heldout"):
        raise ValueError("split must be all, dev or heldout")
    if source not in ("keenable", "raw"):
        raise ValueError("source must be keenable or raw")
    rows = []
    with (base / "sites.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    snapshots = []
    for row in rows:
        if split != "all" and row["split"] != split:
            continue
        site_dir = base / "snapshots" / row["site_id"] / source
        metadata = _read_json(site_dir / "pages.json")
        pages = []
        for item in metadata:
            text = (site_dir / item["text_file"]).read_text(encoding="utf-8")
            pages.append(Page(
                url=item["url"],
                role=item["role"],
                text=text,
                sha256=item["sha256"],
                fetched_at=item["fetched_at"],
            ))
        errors_path = site_dir / "fetch_errors.json"
        errors = tuple(_read_json(errors_path)) if errors_path.exists() else ()
        snapshots.append(SiteSnapshot(
            site_id=row["site_id"],
            url=row["url"],
            source=source,
            pages=tuple(pages),
            fetch_errors=errors,
        ))
    return snapshots


def load_labels(data_dir=None):
    """Load human-confirmed labels; raise FileNotFoundError until they exist."""
    path = (Path(data_dir) if data_dir else DATA_DIR) / "labels.json"
    if not path.exists():
        raise FileNotFoundError(f"{path} is missing; labels need human confirmation")
    return _read_json(path)
