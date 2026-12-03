"""Command line interface for the benchmark harness."""
import argparse
import csv
import importlib
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from review.types import ITEMS, SOURCE_FOR, ItemResult, ReviewResult
from .cost import PRICES_PATH, cost_for_usage, load_prices, sha256_file, usage_as_dicts
from .fakes import fake_grade, fake_labels, fake_review, fake_sites, fake_splits
from .metrics import write_gate, write_roi, write_summary
from .power import write_power


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_variants(text: str) -> list[dict]:
    entries = []
    for raw in text.split(","):
        raw = raw.strip()
        if not raw:
            continue
        if "=" in raw:
            name, spec_path = raw.split("=", 1)
        else:
            name, spec_path = raw, None
        if not name:
            raise ValueError("empty variant name")
        entries.append({"name": name, "spec_path": spec_path})
    if not entries:
        raise ValueError("at least one variant is required")
    return entries


def _safe_file_part(value: str, label: str) -> None:
    if not value or "/" in value or "\\" in value or value in (".", "..") or ".." in value:
        raise ValueError(f"{label} is not safe for a file name: {value}")


def _git_commit() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=5,
        )
        return out.stdout.strip() if out.returncode == 0 and out.stdout.strip() else "unknown"
    except Exception:
        return "unknown"


def _data_manifest_hash() -> str | None:
    return sha256_file(os.path.join("review", "data", "MANIFEST.json"))


def _load_real_dependencies():
    try:
        loader = importlib.import_module("review.data.loader")
        grader = importlib.import_module("review.score.grader")
    except ImportError as exc:
        raise RuntimeError(
            "real benchmark runs need review.data.loader and review.score.grader; "
            "use --fake for fixture runs"
        ) from exc
    try:
        checkers = importlib.import_module("review.checkers.run")
    except ImportError:
        checkers = None
    return loader, grader, checkers


def _split_map(data_dir=None) -> dict:
    path = os.path.join(str(data_dir), "sites.csv") if data_dir else os.path.join("review", "data", "sites.csv")
    out = {}
    try:
        with open(path, encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                if row.get("site_id"):
                    out[row["site_id"]] = row.get("split") or "unknown"
    except OSError:
        pass
    return out


def _fake_sites_for(split: str, limit: int | None) -> list:
    sites = fake_sites()
    splits = fake_splits()
    if split != "all":
        sites = [s for s in sites if splits.get(s.site_id) == split]
    if limit is not None:
        sites = sites[:limit]
    return sites


def _load_problem(path):
    """Problem JSON plus its item IDs and data folder (from the "data_dir" key, relative to the repo)."""
    with open(path, encoding="utf-8") as f:
        problem = json.load(f)
    items = tuple(it["id"] for it in problem["items"])
    data_dir = problem.get("data_dir")
    if not data_dir:
        raise ValueError(f"{path} has no data_dir key")
    return problem, items, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), data_dir)


def _load_sites_by_source(entries: list[dict], split: str, limit: int | None, fake: bool, data_dir=None) -> dict:
    if fake:
        return {"keenable": _fake_sites_for(split, limit)}
    loader, _, _ = _load_real_dependencies()
    sources = []
    for entry in entries:
        name = entry["name"]
        if name not in SOURCE_FOR:
            raise ValueError(f"unknown variant without --fake: {name}")
        source = SOURCE_FOR[name]
        if source not in sources:
            sources.append(source)
    by_source = {}
    for source in sources:
        sites = loader.load_sites(split, source=source, data_dir=data_dir) if data_dir else loader.load_sites(split, source=source)
        if limit is not None:
            sites = sites[:limit]
        by_source[source] = sites
    return by_source


def _items_verdicts(result: ReviewResult, items=ITEMS) -> dict:
    verdicts = {}
    for item in items:
        value = (result.items or {}).get(item)
        if isinstance(value, dict):
            verdicts[item] = value.get("verdict") or "unsure"
        elif value is not None:
            verdicts[item] = getattr(value, "verdict", "unsure")
        else:
            verdicts[item] = "unsure"
    return verdicts


def _fallback_result(site_id: str, variant: str, message: str, items=ITEMS) -> ReviewResult:
    return ReviewResult(
        site_id=site_id,
        variant=variant,
        items={item: ItemResult(item=item, verdict="unsure", evidence="", decided_by="") for item in items},
        usage=[],
        latency_s=0.0,
        error=message,
    )


def _run_one(task: dict) -> dict:
    entry = task["entry"]
    site = task["site"]
    variant = entry["name"]
    problem = task.get("problem")
    items = task.get("items") or ITEMS
    started_at = utc_now()
    start = time.perf_counter()
    try:
        if task["fake"]:
            result = fake_review(site, variant)
        elif variant in ("F", "F_nok"):
            if not entry.get("spec_path"):
                raise ValueError(f"{variant} requires a spec path such as {variant}=PATH")
            forge_run = importlib.import_module("forge.run")
            result = forge_run.review(site, entry["spec_path"], variant=variant, item_ids=items)
        elif problem is not None:
            result = task["checkers"].review_problem(site, variant, problem)
        else:
            if task["checkers"] is None:
                raise RuntimeError("review.checkers.run is required for non-Forge real variants")
            result = task["checkers"].review(site, variant)
        elapsed = time.perf_counter() - start
    except Exception as exc:
        elapsed = time.perf_counter() - start
        result = _fallback_result(site.site_id, variant, f"{type(exc).__name__}: {exc}", items)

    verdicts = _items_verdicts(result, items)
    try:
        if task["fake"]:
            graded = fake_grade(result, task["labels"])
        elif problem is not None:
            graded = task["grader"].grade(result, task["labels"], items=items)
        else:
            graded = task["grader"].grade(result, task["labels"])
    except Exception as exc:
        graded = {
            "correct": {item: False for item in items},
            "n_correct": 0,
            "n_unsure": sum(1 for v in verdicts.values() if v == "unsure"),
            "all_correct": False,
        }
        result.error = (result.error + "; " if result.error else "") + f"grading failed: {type(exc).__name__}: {exc}"

    usage = usage_as_dicts(result.usage)
    cost = cost_for_usage(usage, task["prices"])
    latency = float(result.latency_s or 0.0)
    if latency <= 0.0:
        latency = elapsed
    split = task["split_map"].get(site.site_id)
    if split is None:
        split = task["requested_split"] if task["requested_split"] != "all" else "unknown"
    return {
        "run_id": task["run_id"],
        "kind": "measured",
        "fixture": bool(task["fake"]),
        "variant": variant,
        "site_id": site.site_id,
        "split": split,
        "rep": task["rep"],
        "items": verdicts,
        "correct": graded.get("correct") or {},
        "n_correct": int(graded.get("n_correct") or 0),
        "n_labeled": int(graded.get("n_labeled", len(items))),
        "n_unsure": int(graded.get("n_unsure") or 0),
        "all_correct": bool(graded.get("all_correct")),
        "usage": usage,
        "cost_usd": cost,
        "latency_s": latency,
        "error": result.error or "",
        "started_at": started_at,
        "fetch_error_count": len(getattr(site, "fetch_errors", ()) or ()),
        "page_count": len(getattr(site, "pages", ()) or ()),
    }


def command_run(args) -> int:
    _safe_file_part(args.run_id, "run id")
    if args.reps < 1:
        raise ValueError("--reps must be at least 1")
    if args.workers < 1:
        raise ValueError("--workers must be at least 1")
    if args.limit is not None and args.limit < 1:
        raise ValueError("--limit must be at least 1 when supplied")
    entries = parse_variants(args.variants)
    if args.fake:
        bad = [e["name"] for e in entries if not e["name"].startswith("fake_")]
        if bad:
            raise ValueError("--fake accepts only variants whose names start with fake_: " + ",".join(bad))
    started = utc_now()
    loader = grader = checkers = None
    problem = items = data_dir = None
    if getattr(args, "problem", None):
        problem, items, data_dir = _load_problem(args.problem)
    labels = {}
    if args.fake:
        labels = fake_labels()
    else:
        loader, grader, checkers = _load_real_dependencies()
        labels = loader.load_labels(data_dir) if data_dir else loader.load_labels()
    prices = load_prices(PRICES_PATH)
    sites_by_source = _load_sites_by_source(entries, args.split, args.limit, args.fake, data_dir)
    split_map = fake_splits() if args.fake else _split_map(data_dir or getattr(loader, "DATA_DIR", None))
    tasks = []
    lookups = {
        source: {site.site_id: site for site in sites}
        for source, sites in sites_by_source.items()
    }
    ordered_site_ids = []
    for sites in sites_by_source.values():
        for site in sites:
            if site.site_id not in ordered_site_ids:
                ordered_site_ids.append(site.site_id)
    for rep in range(1, args.reps + 1):
        for site_id in ordered_site_ids:
            for entry in entries:
                source = "keenable" if args.fake else SOURCE_FOR[entry["name"]]
                site = lookups.get(source, {}).get(site_id)
                if site is None:
                    continue
                tasks.append({
                    "entry": entry,
                    "site": site,
                    "rep": rep,
                    "fake": args.fake,
                    "labels": labels,
                    "grader": grader,
                    "checkers": checkers,
                    "prices": prices,
                    "split_map": split_map,
                    "requested_split": args.split,
                    "run_id": args.run_id,
                    "problem": problem,
                    "items": items,
                })
    if not tasks:
        raise ValueError("no sites matched the requested split and limit")
    if args.workers and args.workers > 1:
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            rows = list(pool.map(_run_one, tasks))
    else:
        rows = [_run_one(task) for task in tasks]

    run_dir = os.path.join("bench", "results", args.run_id)
    os.makedirs(run_dir, exist_ok=True)
    rows_path = os.path.join(run_dir, "rows.jsonl")
    with open(rows_path, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, sort_keys=True) + "\n")
    ended = utc_now()
    manifest = {
        "run_id": args.run_id,
        "fake": bool(args.fake),
        "variants": entries,
        "split": args.split,
        "reps": args.reps,
        "limit": args.limit,
        "workers": args.workers,
        "git_commit": _git_commit(),
        "data_manifest_sha256": None if args.fake else (
            sha256_file(os.path.join(data_dir, "sites.csv")) if data_dir else _data_manifest_hash()),
        "problem": getattr(args, "problem", None),
        "models": _model_names(args.fake),
        "prices_file": PRICES_PATH,
        "prices_file_sha256": sha256_file(PRICES_PATH),
        "cost_notes": [
            "claude-haiku-5-5 is costed at the official up to 100000 prompt token tier",
            "Keenable fetch and search are costed at the configured official list price; monitors are not priced",
        ],
        "started_at": started,
        "ended_at": ended,
        "row_count": len(rows),
    }
    with open(os.path.join(run_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, sort_keys=True)
        f.write("\n")
    print(f"wrote {rows_path}")
    print(f"wrote {os.path.join(run_dir, 'manifest.json')}")
    print(f"rows {len(rows)}")
    return 0


def _model_names(fake: bool) -> dict:
    if fake:
        return {"big": "fake", "light": "fake"}
    import os as _os
    return {
        "big": _os.environ.get("REVIEW_BIG_MODEL", "verda:kimi-k3-1-pro"),
        "light": _os.environ.get("REVIEW_LIGHT_MODEL", "verda:deepseek-4-1-flash-1017"),
        "forge_agent": _os.environ.get("FORGE_AGENT_MODEL", "default"),
    }


def command_regrade(args) -> int:
    """Re-score stored verdicts against the current labels.json (no model calls)."""
    from review.data import loader
    from review.score.grader import grade
    labels = loader.load_labels()
    rows_path = os.path.join(args.run_dir, "rows.jsonl")
    rows = [json.loads(line) for line in open(rows_path, encoding="utf-8") if line.strip()]
    for row in rows:
        result = ReviewResult(site_id=row["site_id"], variant=row["variant"],
                              items={k: {"verdict": v} for k, v in (row.get("items") or {}).items()},
                              usage=[])
        graded = grade(result, labels)
        row["correct"] = graded["correct"]
        row["n_correct"] = graded["n_correct"]
        row["n_labeled"] = graded.get("n_labeled", len(ITEMS))
        row["n_unsure"] = graded["n_unsure"]
        row["all_correct"] = graded["all_correct"]
    with open(rows_path, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, sort_keys=True) + "\n")
    meta = labels.get("_meta", {}) if isinstance(labels, dict) else {}
    man_path = os.path.join(args.run_dir, "manifest.json")
    if os.path.exists(man_path):
        man = json.load(open(man_path, encoding="utf-8"))
        man["regraded_at"] = utc_now()
        man["labels_meta"] = meta
        man["data_manifest_sha256"] = _data_manifest_hash()
        with open(man_path, "w", encoding="utf-8") as f:
            json.dump(man, f, indent=2, sort_keys=True)
            f.write("\n")
    print(f"regraded {len(rows)} rows in {rows_path}")
    return 0


def command_summarize(args) -> int:
    summaries = write_summary(args.run_dir)
    print(f"wrote {os.path.join(args.run_dir, 'summary.csv')}")
    print(f"variants {len(summaries)}")
    return 0


def command_gate(args) -> int:
    _safe_file_part(args.candidate, "candidate")
    result = write_gate(args.run_dir, args.baseline, args.candidate, args.critical_item)
    path = os.path.join(args.run_dir, f"gate_{args.candidate}.json")
    print(f"wrote {path}")
    print(f"eligible {str(result['eligible']).lower()}")
    return 0


def _parse_volumes(text: str) -> list[int]:
    values = []
    for part in text.split(","):
        part = part.strip()
        if part:
            values.append(int(part))
    if not values:
        raise ValueError("at least one volume is required")
    if any(v < 1 for v in values):
        raise ValueError("volumes must be positive")
    return values


def command_roi(args) -> int:
    if (args.approved_stores is None) != (args.daily_change_rate is None):
        raise ValueError("--approved-stores and --daily-change-rate must be supplied together")
    if args.daily_change_rate is not None and not 0.0 <= args.daily_change_rate <= 1.0:
        raise ValueError("--daily-change-rate is a fraction between 0 and 1")
    if args.approved_stores is not None and args.approved_stores < 1:
        raise ValueError("--approved-stores must be positive")
    if args.price_eur < 0:
        raise ValueError("--price-eur cannot be negative")
    if args.usd_per_eur is not None and args.usd_per_eur <= 0:
        raise ValueError("--usd-per-eur must be positive when supplied")
    result = write_roi(
        args.run_dir,
        args.baseline,
        args.candidate,
        _parse_volumes(args.volumes),
        args.price_eur,
        approved_stores=args.approved_stores,
        daily_change_rate=args.daily_change_rate,
        usd_per_eur=args.usd_per_eur,
    )
    print(f"wrote {os.path.join(args.run_dir, 'roi.json')}")
    print(f"savings_per_site_usd {result['measured']['savings_per_site_usd']}")
    return 0


def command_power(args) -> int:
    result = write_power(args.run_dir, args.plist, args.idle_seconds)
    print(f"wrote {os.path.join(args.run_dir, 'power.json')}")
    print(f"joules_per_site {result['joules_per_site']}")
    print("remote_model_energy unknown")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python3 -m bench.run")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run")
    run.add_argument("--variants", required=True)
    run.add_argument("--split", choices=("dev", "heldout", "all"), required=True)
    run.add_argument("--reps", type=int, required=True)
    run.add_argument("--limit", type=int)
    run.add_argument("--workers", type=int, default=1)
    run.add_argument("--run-id", required=True)
    run.add_argument("--fake", action="store_true")
    run.add_argument("--problem", help="problem.json with a data_dir key: items, cases and labels come from it")
    run.set_defaults(func=command_run)

    regrade = sub.add_parser("regrade")
    regrade.add_argument("--run-dir", required=True)
    regrade.set_defaults(func=command_regrade)

    summ = sub.add_parser("summarize")
    summ.add_argument("--run-dir", required=True)
    summ.set_defaults(func=command_summarize)

    gate = sub.add_parser("gate")
    gate.add_argument("--run-dir", required=True)
    gate.add_argument("--baseline", required=True)
    gate.add_argument("--candidate", required=True)
    gate.add_argument("--critical-item", default="acceptable_product",
                      help="item whose fail verdicts the candidate must keep (default acceptable_product)")
    gate.set_defaults(func=command_gate)

    roi = sub.add_parser("roi")
    roi.add_argument("--run-dir", required=True)
    roi.add_argument("--baseline", required=True)
    roi.add_argument("--candidate", required=True)
    roi.add_argument("--volumes", required=True)
    roi.add_argument("--price-eur", type=float, required=True)
    roi.add_argument("--approved-stores", type=int)
    roi.add_argument("--daily-change-rate", type=float)
    roi.add_argument("--usd-per-eur", type=float)
    roi.set_defaults(func=command_roi)

    for name in ("power", "energy"):
        power = sub.add_parser(name)
        power.add_argument("--run-dir", required=True)
        power.add_argument("--plist", required=True)
        power.add_argument("--idle-seconds", type=float, required=True)
        power.set_defaults(func=command_power)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
