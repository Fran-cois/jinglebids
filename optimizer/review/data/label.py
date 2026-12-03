"""Terminal tool for human confirmation of proposed labels."""
import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from review.types import ITEMS

DATA_DIR = Path(__file__).resolve().parent
LABELS_PATH = DATA_DIR / "labels.json"
PROPOSED_PATH = DATA_DIR / "labels.proposed.json"


def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def read_sites():
    with (DATA_DIR / "sites.csv").open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def read_json(path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_labels(labels, confirmed_by):
    labels["_meta"] = {"confirmed_by": confirmed_by, "confirmed_at": utc_now()}
    temporary = LABELS_PATH.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(labels, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(LABELS_PATH)


def proposal_value(proposal, item):
    value = proposal.get(item, {})
    if isinstance(value, str):
        return {"verdict": value, "evidence_url": "", "quote": "", "proposed_by": "unknown"}
    return value


def confirm_site(site, proposals, labels, confirmed_by):
    site_id = site["site_id"]
    print("\n" + "=" * 78)
    print(f"Site {site_id}: {site['url']}")
    print(f"Included because: {site['why_included']} [{site['split']}]")
    site_labels = labels.setdefault(site_id, {})
    for index, item in enumerate(ITEMS, 1):
        proposal = proposal_value(proposals.get(site_id, {}), item)
        proposed = proposal.get("verdict", "")
        print("-" * 78)
        print(f"{index}/7 {item}: proposal is {proposed}")
        print(f"Evidence URL: {proposal.get('evidence_url', '')}")
        print(f"Quote: {proposal.get('quote', '')}")
        while True:
            try:
                answer = input("Enter=accept, p=pass, f=fail, s=skip, q=save and quit > ").strip().lower()
            except EOFError:
                answer = "q"
            if answer == "q":
                write_labels(labels, confirmed_by)
                print(f"Saved {LABELS_PATH}")
                return False
            if answer == "s":
                write_labels(labels, confirmed_by)
                print("skipped; saved")
                break
            if answer in ("", "p", "f"):
                verdict = proposed if answer == "" else ("pass" if answer == "p" else "fail")
                if verdict not in ("pass", "fail"):
                    print("No usable proposal; choose p, f, s or q.")
                    continue
                site_labels[item] = verdict
                write_labels(labels, confirmed_by)
                print(f"confirmed {item}: {verdict}; saved")
                break
            print("Please press Enter, p, f, s or q.")
    if not site_labels:
        labels.pop(site_id, None)
        write_labels(labels, confirmed_by)
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(description="Confirm proposed store-review labels.")
    parser.add_argument("--site", help="confirm only one site ID")
    args = parser.parse_args(argv)

    if not PROPOSED_PATH.exists():
        raise SystemExit(f"missing {PROPOSED_PATH}; run python3 -m review.data.propose first")
    proposals = read_json(PROPOSED_PATH, {})
    labels = read_json(LABELS_PATH, {})
    labels.pop("_meta", None)
    confirmed_by = input("Your name or initials for _meta.confirmed_by: ").strip()
    if not confirmed_by:
        raise SystemExit("a confirmer name is required")

    sites = read_sites()
    if args.site:
        sites = [site for site in sites if site["site_id"] == args.site]
        if not sites:
            raise SystemExit(f"unknown site ID: {args.site}")
    for site in sites:
        if not confirm_site(site, proposals, labels, confirmed_by):
            return 0
    write_labels(labels, confirmed_by)
    print(f"Done. Saved {LABELS_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
