"""CLI: python3 -m forge solve --problem PATH --keenable on|off --max-iterations N --budget-usd X --run-id ID [--fixture]"""
import argparse
import json
import sys


def main(argv=None):
    ap = argparse.ArgumentParser(prog="forge")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("solve", help="write, test and submit a RuleSpec for a problem")
    s.add_argument("--problem", required=True)
    s.add_argument("--keenable", choices=("on", "off"), required=True)
    s.add_argument("--max-iterations", type=int, default=4)
    s.add_argument("--budget-usd", type=float, default=3.0)
    s.add_argument("--run-id", required=True)
    s.add_argument("--fixture", action="store_true", help="use 3 built-in fake sites (loop test only, never reported)")
    a = ap.parse_args(argv)
    if a.max_iterations < 1 or a.budget_usd <= 0:
        ap.error("--max-iterations must be at least 1 and --budget-usd positive")
    from .agent import solve
    rep = solve(a.problem, a.keenable == "on", a.max_iterations, a.budget_usd, a.run_id, fixture=a.fixture)
    print(json.dumps({k: rep[k] for k in ("run_id", "keenable", "fixture", "stop_reason", "final_spec_source",
                                          "n_iterations", "spend_usd", "keenable_calls")}, indent=1))
    for it in rep["iterations"]:
        print(f"iteration {it['iteration']}: mean item accuracy {it['mean_item_accuracy']}, "
              f"model calls {it['model_calls']}, cost {it['cost_usd']} USD")
    print(f"wrote forge/out/{a.run_id}/spec.json, trace.jsonl, report.json" if rep["final_spec_source"] != "none"
          else f"no valid spec; wrote forge/out/{a.run_id}/trace.jsonl, report.json")
    return 0 if rep["final_spec_source"] != "none" else 1


if __name__ == "__main__":
    sys.exit(main())
