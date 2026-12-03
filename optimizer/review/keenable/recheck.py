"""Recheck one store page: live fetch, hash comparison, variant C only if the page changed.

python3 -m review.keenable.recheck --url URL --site-id ID [--monitor-id ID] [--snapshots DIR]
"""
import argparse
import dataclasses
import json
import sys

from review.checkers.run import review
from review.checkers.snapshot_io import now_iso, read_snapshot, sha256
from review.keenable import client
from review.types import Page, SiteSnapshot

DEFAULT_SNAPSHOTS = "review/data/snapshots"


def load_snapshot(site_id, root):
    try:
        from review.data.loader import load_sites  # Task 1
        for s in load_sites("all", "keenable"):
            if s.site_id == site_id:
                return s
    except Exception:
        pass
    return read_snapshot(root, site_id, "keenable")


def _norm(u):
    return (u or "").strip().rstrip("/").lower()


def recheck(url, site_id, root=DEFAULT_SNAPSHOTS, monitor_id=None, callers=None):
    snap = load_snapshot(site_id, root)
    old = next((p for p in snap.pages if _norm(p.url) == _norm(url)), None)
    live = client.fetch([url], max_age_hours=0)[0]
    out = {"site_id": site_id, "url": url, "old_sha256": old.sha256 if old else None}
    if live["error"]:
        return dict(out, changed=None, new_sha256=None, error=f"live fetch failed: {live['error']}")
    new_sha = sha256(live["content"])
    out.update(new_sha256=new_sha, changed=(old is None or old.sha256 != new_sha))
    if monitor_id:
        try:
            v = client.request("GET", f"/v1/monitors/{monitor_id}/versions")
            rows = v.get("data") or v.get("versions") or v.get("results") or []
            out["monitor_latest"] = rows[0] if rows else None
        except client.KeenableError as e:
            out["monitor_error"] = str(e)
    if out["changed"]:
        role = old.role if old else "other"
        page = Page(url=url, role=role, text=live["content"], sha256=new_sha, fetched_at=now_iso())
        pages = tuple(p for p in snap.pages if _norm(p.url) != _norm(url))
        pages = (page,) + pages if role == "home" else pages + (page,)
        res = review(SiteSnapshot(snap.site_id, snap.url, snap.source, pages, snap.fetch_errors), "C",
                     callers=callers)
        out["result"] = dataclasses.asdict(res)
    else:
        out["result"] = None
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="review.keenable.recheck")
    ap.add_argument("--url", required=True)
    ap.add_argument("--site-id", required=True)
    ap.add_argument("--monitor-id")
    ap.add_argument("--snapshots", default=DEFAULT_SNAPSHOTS)
    a = ap.parse_args(argv)
    print(json.dumps(recheck(a.url, a.site_id, a.snapshots, a.monitor_id), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
