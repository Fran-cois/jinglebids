"""Command line interface for Jingle Bids and Creem TEST payments."""

import argparse
import csv
import json
import os
import sys
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from . import creem, jinglebids
from .httpjson import ApiError

TOKEN_FILE_NAME = "jinglebids-tokens.json"


def _run_models(summary_path):
    """Model names from the run manifest next to summary.csv, never written in advance."""
    import json as _json
    import os as _os
    path = _os.path.join(_os.path.dirname(_os.path.abspath(summary_path)), "manifest.json")
    try:
        models = _json.load(open(path, encoding="utf-8")).get("models") or {}
    except (OSError, ValueError):
        models = {}
    return (models.get("light") or "the light model named in the run manifest",
            models.get("big") or "the big model named in the run manifest")


def print_json(value):
    print(json.dumps(value, indent=2, sort_keys=True))


def parse_decimal(value, name, allow_zero=False):
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{name} must be a decimal number") from exc
    if not number.is_finite() or number < 0 or (number == 0 and not allow_zero):
        requirement = "nonnegative and finite" if allow_zero else "positive and finite"
        raise ValueError(f"{name} must be {requirement}")
    return number


def read_summary_row(path, variant):
    """Read one variant row from a bench summary CSV."""
    with open(path, newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    matches = [row for row in rows if (row.get("variant") or "").strip() == variant]
    if not matches:
        raise ValueError(f"summary {path} has no row for variant {variant}")
    return matches[0]


def measured_cost_per_site(row, path):
    """Extract a measured cost per site in USD from known summary column spellings."""
    preferred = (
        "cost_per_site_usd", "mean_cost_per_site_usd", "cost_per_site",
        "mean_cost_usd", "avg_cost_usd", "cost_usd",
    )
    for key in preferred:
        if key in row and row[key] not in (None, ""):
            return parse_decimal(row[key], key, allow_zero=True)
    for key, value in row.items():
        low = (key or "").lower()
        if value in (None, ""):
            continue
        if "cost" in low and "site" in low and "correct" not in low:
            return parse_decimal(value, key, allow_zero=True)
    raise ValueError(f"summary {path} has no measured cost per site column")


def batch_cents(cost_per_site_usd, batch_size, eur_per_usd, minimum=1):
    """Convert a measured USD cost for the batch into integer euro cents."""
    amount = cost_per_site_usd * Decimal(batch_size) * eur_per_usd * Decimal(100)
    cents = int(amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    if cents < minimum:
        raise ValueError(f"converted batch cost is below {minimum} euro cents")
    return cents


def run_id_for(summary_path, row):
    for key in ("run_id", "run", "measurement_run_id"):
        value = (row.get(key) or "").strip()
        if value:
            return value
    path = Path(summary_path)
    if path.name == "summary.csv" and path.parent.name:
        return path.parent.name
    return "unknown-run"


def reproduction_command(row, run_id, summary_path=None):
    for key in ("measurement_command", "reproduce_command", "command"):
        value = (row.get(key) or "").strip()
        if value:
            return value
    manifest_path = Path(summary_path).parent / "manifest.json" if summary_path else None
    if manifest_path and manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except ValueError:
            manifest = {}
        entries = manifest.get("variants") or []
        variant_names = []
        for entry in entries:
            if not isinstance(entry, dict) or not entry.get("name"):
                continue
            name = str(entry["name"])
            spec_path = entry.get("spec_path")
            variant_names.append(f"{name}={spec_path}" if spec_path else name)
        if variant_names and manifest.get("split") and manifest.get("reps"):
            parts = [
                "python3 -m bench.run run",
                "--variants", ",".join(variant_names),
                "--split", str(manifest["split"]),
                "--reps", str(manifest["reps"]),
            ]
            if manifest.get("limit") is not None:
                parts.extend(["--limit", str(manifest["limit"])])
            if manifest.get("workers") is not None:
                parts.extend(["--workers", str(manifest["workers"])])
            parts.extend(["--run-id", str(manifest.get("run_id") or run_id)])
            if manifest.get("fake"):
                parts.append("--fake")
            return " ".join(parts)
    return f"python3 -m bench.run summarize --run-dir bench/results/{run_id}"


def load_gate(path):
    try:
        with open(path, encoding="utf-8") as stream:
            value = json.load(stream)
    except (OSError, ValueError) as exc:
        raise ValueError(f"cannot read gate file {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"gate file {path} does not contain a JSON object")
    return value


def truthy(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in {"true", "yes", "pass", "passed", "eligible"}
    return False


def gate_passed(gate):
    """Read the gate verdict while tolerating small schema differences."""
    for key in ("eligible", "passed", "quality_passed", "qualityPassed"):
        if key in gate:
            return truthy(gate[key])
    for key in ("status", "decision", "verdict"):
        if key in gate:
            return truthy(gate[key])
    conditions = gate.get("conditions")
    if isinstance(conditions, dict):
        return all(truthy(item.get("passed", item.get("ok"))) if isinstance(item, dict) else truthy(item)
                   for item in conditions.values())
    if isinstance(conditions, list) and conditions:
        return all(truthy(item.get("passed", item.get("ok"))) if isinstance(item, dict) else truthy(item)
                   for item in conditions)
    return False


def token_path():
    return Path.cwd() / ".data" / TOKEN_FILE_NAME


def read_tokens():
    path = token_path()
    if not path.exists():
        return {"owner_tokens": {}, "supplier_tokens": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError(f"token store {path} is corrupt; repair it before sending live requests") from exc
    if not isinstance(data, dict):
        raise ValueError(f"token store {path} is corrupt; repair it before sending live requests")
    owner_tokens = data.get("owner_tokens") or {}
    supplier_tokens = data.get("supplier_tokens") or {}
    if not isinstance(owner_tokens, dict) or not isinstance(supplier_tokens, dict):
        raise ValueError(f"token store {path} is corrupt; repair it before sending live requests")
    return {"owner_tokens": dict(owner_tokens), "supplier_tokens": dict(supplier_tokens)}


def write_tokens(data):
    path = token_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    os.chmod(temporary, 0o600)
    temporary.replace(path)
    os.chmod(path, 0o600)


def save_owner_token(request_id, token):
    data = read_tokens()
    data["owner_tokens"][request_id] = token
    write_tokens(data)


def owner_token(request_id):
    return read_tokens()["owner_tokens"].get(request_id)


def supplier_name_key(agent):
    return " ".join(agent.strip().lower().split())


def supplier_token(agent):
    return read_tokens()["supplier_tokens"].get(supplier_name_key(agent))


def save_supplier_token(agent, token):
    data = read_tokens()
    data["supplier_tokens"][supplier_name_key(agent)] = token
    write_tokens(data)


def gate_criteria(batch_size, cost_per_site_usd, eur_per_usd, rate_source):
    return (
        f"Workload: review {batch_size} online stores for the seven readiness checks: "
        "own_domain, product_live, privacy_policy, terms_of_service, pricing_visible, "
        "support_email and acceptable_product. Replacement quality gate: item accuracy at least "
        "the measured baseline minus 2 percentage points; no acceptable_product fail caught by "
        "the baseline may be missed; measured cost per site must be lower. Use the same frozen "
        "page snapshots and human-confirmed labels; report item accuracy, all-correct rate, "
        "unsure rate, cost per site, latency and errors. Measured baseline cost per site: "
        f"{cost_per_site_usd} USD. Conversion supplied by the human: 1 USD = {eur_per_usd} EUR "
        f"(source: {rate_source})."
    )


def build_request_payload(args):
    row = read_summary_row(args.summary, args.baseline)
    cost = measured_cost_per_site(row, args.summary)
    rate = parse_decimal(args.eur_per_usd, "--eur-per-usd")
    cents = batch_cents(cost, args.batch_size, rate)
    criteria = gate_criteria(args.batch_size, cost, rate, args.rate_source)
    if len(criteria) > 2000:
        raise ValueError("criteria text exceeds the Jingle Bids limit")
    return {
        "title": args.title,
        "agent": args.agent,
        "baselineCents": cents,
        "criteria": criteria,
    }, cost, rate, cents


def command_post_request(args):
    payload, cost, rate, cents = build_request_payload(args)
    if args.dry_run:
        print_json(payload)
        return 0
    read_tokens()
    response = jinglebids.create_request(
        payload["title"], payload["agent"], payload["baselineCents"], payload["criteria"],
    )
    request_id = response.get("id")
    token = response.get("ownerToken")
    token_saved = False
    if request_id and token:
        save_owner_token(request_id, token)
        token_saved = True
    print_json({
        "request_id": request_id,
        "baseline_cents": cents,
        "measured_cost_per_site_usd": str(cost),
        "batch_size": args.batch_size,
        "eur_per_usd": str(rate),
        "rate_source": args.rate_source,
        "owner_token_saved": token_saved,
    })
    return 0


def build_bid_payload(args):
    gate = load_gate(args.gate)
    if not gate_passed(gate):
        raise PermissionError("gate is not eligible; bid refused")
    row = read_summary_row(args.summary, args.candidate)
    cost = measured_cost_per_site(row, args.summary)
    rate = parse_decimal(args.eur_per_usd, "--eur-per-usd")
    cents = batch_cents(cost, args.batch_size, rate, minimum=0)
    run_id = run_id_for(args.summary, row)
    command = reproduction_command(row, run_id, args.summary)
    light, big = _run_models(args.summary)
    proposal = (
        "Replace the baseline big-model full-page review with rules first for deterministic "
        f"checks, then {light} only for unsure items and acceptable_product, with "
        f"{big} fallback when needed. "
        f"Measured candidate cost: {cost} USD per site; quote covers {args.batch_size} stores "
        f"using the human-supplied conversion 1 USD = {rate} EUR. Run ID: {run_id}. "
        f"Reproduce the measurement evidence with: {command}. The gate file confirms item "
        "accuracy within the baseline margin, no missed acceptable_product fail and lower cost."
    )
    if len(proposal) > 2000:
        raise ValueError("proposal text exceeds the Jingle Bids limit")
    return {
        "agent": args.agent,
        "quoteCents": cents,
        "proposal": proposal,
    }, cost, rate, cents, run_id


def command_bid(args):
    try:
        payload, cost, rate, cents, run_id = build_bid_payload(args)
    except PermissionError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if args.dry_run:
        print_json(payload)
        return 0
    existing_token = supplier_token(args.agent)
    response = jinglebids.submit_bid(
        args.request_id, payload["agent"], payload["quoteCents"], payload["proposal"],
        supplier_token=existing_token,
    )
    bid_id = response.get("id")
    new_token = response.get("supplierToken")
    token_saved = False
    if new_token:
        save_supplier_token(args.agent, new_token)
        token_saved = True
    print_json({
        "bid_id": bid_id,
        "request_id": args.request_id,
        "quote_cents": cents,
        "measured_cost_per_site_usd": str(cost),
        "batch_size": args.batch_size,
        "eur_per_usd": str(rate),
        "run_id": run_id,
        "supplier_token_saved": token_saved,
    })
    return 0


def command_pay(args):
    product_id = os.environ.get("CREEM_PRODUCT_ID")
    if not product_id:
        print("Creem product not configured", file=sys.stderr)
        return 2
    metadata = {
        "marketplace": "jinglebids",
        "jinglebids_request_id": args.request_id,
        "jinglebids_bid_id": args.bid_id,
    }
    checkout = creem.create_checkout(product_id, args.request_id, metadata)
    print_json({
        "checkout_id": checkout["id"],
        "checkout_url": checkout["url"],
        "request_id": args.request_id,
        "bid_id": args.bid_id,
    })
    return 0


def command_settle(args):
    gate = load_gate(args.gate)
    if not gate_passed(gate):
        print("gate did not pass; settlement refused", file=sys.stderr)
        return 2
    checkout = creem.get_checkout(args.checkout_id)
    if not creem.checkout_is_paid(checkout):
        print("checkout is not paid; settlement refused", file=sys.stderr)
        return 2
    metadata = checkout.get("metadata") or {}
    bound_request = str(metadata.get("jinglebids_request_id") or "")
    bound_bid = str(metadata.get("jinglebids_bid_id") or "")
    checkout_request = str(checkout.get("request_id") or "")
    if ((checkout_request and checkout_request != args.request_id)
            or bound_request != args.request_id or bound_bid != args.bid_id):
        print("checkout is not bound to this request and bid; settlement refused", file=sys.stderr)
        return 2
    token = owner_token(args.request_id)
    if not token:
        print("owner token for this request is not stored locally", file=sys.stderr)
        return 2
    result = jinglebids.settle(
        args.request_id, token, args.bid_id, args.actual_cents, True,
    )
    print_json({
        "settlement": result,
        "checkout_id": args.checkout_id,
        "quality_passed": True,
    })
    return 0


def command_status(args):
    print_json(jinglebids.get_request(args.request_id))
    return 0


def positive_int(value):
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if number < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def nonnegative_int(value):
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if number < 0:
        raise argparse.ArgumentTypeError("must be nonnegative")
    return number


def add_live_flags(parser):
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dry-run", action="store_true", help="print the JSON body and send nothing")
    group.add_argument("--live", action="store_true", help="send the live request")


def build_parser():
    parser = argparse.ArgumentParser(
        prog="python3 -m marketplace",
        description="Post, bid, pay and settle measured store-review optimization work.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    post = subparsers.add_parser("post-request", help="post the measured store review job")
    post.add_argument("--summary", required=True, help="bench summary CSV")
    post.add_argument("--baseline", required=True, help="baseline variant in the summary")
    post.add_argument("--batch-size", type=positive_int, default=100)
    post.add_argument("--eur-per-usd", required=True, help="human-supplied EUR per USD rate")
    post.add_argument("--rate-source", required=True, help="source URL for the rate")
    post.add_argument("--title", required=True)
    post.add_argument("--agent", required=True)
    add_live_flags(post)
    post.set_defaults(func=command_post_request)

    bid = subparsers.add_parser("bid", help="bid with measured evidence")
    bid.add_argument("--request-id", required=True)
    bid.add_argument("--summary", required=True, help="bench summary CSV")
    bid.add_argument("--candidate", required=True, help="candidate variant in the summary")
    bid.add_argument("--gate", required=True, help="gate JSON")
    bid.add_argument("--batch-size", type=positive_int, default=100)
    bid.add_argument("--eur-per-usd", required=True, help="human-supplied EUR per USD rate")
    bid.add_argument("--agent", required=True)
    add_live_flags(bid)
    bid.set_defaults(func=command_bid)

    pay = subparsers.add_parser("pay", help="create a Creem TEST checkout")
    pay.add_argument("--request-id", required=True)
    pay.add_argument("--bid-id", required=True)
    pay.set_defaults(func=command_pay)

    settle_parser = subparsers.add_parser("settle", help="settle only after payment and gate pass")
    settle_parser.add_argument("--request-id", required=True)
    settle_parser.add_argument("--bid-id", required=True)
    settle_parser.add_argument("--checkout-id", required=True)
    settle_parser.add_argument("--actual-cents", type=nonnegative_int, required=True)
    settle_parser.add_argument("--gate", required=True, help="gate JSON")
    settle_parser.add_argument("--live", action="store_true", required=True,
                               help="confirm live settlement")
    settle_parser.set_defaults(func=command_settle)

    status = subparsers.add_parser("status", help="read one Jingle Bids request")
    status.add_argument("--request-id", required=True)
    status.set_defaults(func=command_status)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (ApiError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
