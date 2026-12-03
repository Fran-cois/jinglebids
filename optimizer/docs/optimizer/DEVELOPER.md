# Store Review Optimizer developer guide

This guide covers the optimizer code in `review/`, `bench/`, `forge/` and `marketplace/`. It does not document the internals of Jingle Bids; use the public [Jingle Bids documentation](https://santaclaude.quest/skills/jinglebids/SKILL.md) for the marketplace API.

## Setup

Use Python 3. The project code uses only the standard library, except:

- `anthropic` is needed when Forge uses the Anthropic SDK path. The core checker variants call Anthropic over standard-library HTTP.
- `matplotlib` is needed for charts.

Those two packages are already installed only in this environment:

```bash
PY="/Users/wdore/Projects/Arctic Express Hackathon/.venv-bench/bin/python"
```

Do not install packages. Use `python3` for standard-library commands and `"$PY"` for Forge Anthropic runs and chart generation.

### Environment variable names

Set secrets outside the repository and never print, log, write or commit their values. The code reads these names:

| Name | Used for |
|---|---|
| `ANTHROPIC_API_KEY` | Anthropic model calls |
| `VERDA_INFERENCE_API_KEY` | Verda OpenAI-compatible model calls |
| `KEENABLE_API_KEY` | Keenable fetch, search, monitors and data collection |
| `CREEM_API_KEY` | Creem TEST checkout creation and lookup |
| `CREEM_PRODUCT_ID` | The configured TEST product used by `marketplace pay` |
| `CREEM_API_BASE_URL` | Optional Creem API base URL override, mainly for tests |
| `JINGLEBIDS_URL` | Optional Jingle Bids base URL override, mainly for tests |
| `REVIEW_BIG_MODEL` | Big model reference, written `provider:model` |
| `REVIEW_LIGHT_MODEL` | Light model reference, written `provider:model` |
| `FORGE_AGENT_MODEL` | Forge agent model reference, written `provider:model` |
| `VERDA_MODEL` | Model used by variant `D` |

The contract model IDs are `anthropic:claude-sonnet-5-5` for the big tier and `anthropic:claude-haiku-5-5` for the light tier. Model callers are written for temperature 0. The plain HTTP paths send temperature 0; Forge's Anthropic adapter first sends temperature 0 and retries without the field only if the API rejects it. In this worktree the code defaults to Verda models when no override is set: `verda:kimi-k3-1-pro` for big and Forge, and `verda:deepseek-4-1-flash-1017` for light. The model override is part of the measured configuration, so record it with the run.

## Folder map

| Path | Purpose |
|---|---|
| `review/types.py` | Shared dataclasses, item IDs, variant IDs and variant input sources. Integrator-owned contract file. |
| `review/data/` | Site list, collectors, snapshot loader, label proposals, human label tool and manifest freezer. |
| `review/checkers/` | Variants `A`, `A_raw`, `B`, `C` and `D`; rule checks; model callers; snapshot reader; smoke command. |
| `review/score/` | Grader that compares checker verdicts with human-confirmed labels. |
| `review/keenable/` | Keenable fetch/search client, page monitor commands and live recheck command. |
| `bench/run/` | Benchmark runner, cost calculation, summaries, gate, ROI and local power analysis. |
| `bench/charts/` | Matplotlib chart generation. |
| `bench/config/prices.json` | Token and service prices with source metadata. |
| `bench/results/` | Run outputs. Fixture outputs are marked and must not be reported as real results. |
| `forge/` | Generic solver agent, RuleSpec schema and interpreter, problem definitions and Forge outputs. |
| `marketplace/` | Optimizer-side Jingle Bids and Creem TEST clients plus the command-line flow. |
| `tests/` | Offline unit tests. Fakes have names starting with `fake_`. |
| `docs/contracts.md` | Shared interfaces. Do not edit it from this task. |

## Data commands

These commands write the frozen corpus. The collect and augment commands need network access and a Keenable key. Proposal, labeling and freezing are local.

Collect every site in `review/data/sites.csv` with Keenable Markdown and direct raw HTML:

```bash
python3 -m review.data.collect
```

Collect or replace one site already listed in `sites.csv`:

```bash
python3 -m review.data.collect_one twenty
```

Add legal, pricing and contact pages discovered in raw HTML when Keenable Markdown missed navigation links:

```bash
python3 -m review.data.augment
```

Write deterministic label proposals with evidence. These are proposals, not truth:

```bash
python3 -m review.data.propose
```

Confirm labels manually. The tool saves after each answer and writes `_meta.confirmed_by` and `_meta.confirmed_at`:

```bash
python3 -m review.data.label --site twenty
```

Freeze file hashes into `review/data/MANIFEST.json` after labels and snapshots are final:

```bash
python3 -m review.data.freeze
```

The loader expects this layout:

```text
review/data/snapshots/<site_id>/<keenable-or-raw>/pages.json
review/data/snapshots/<site_id>/<keenable-or-raw>/texts/*.txt
review/data/snapshots/<site_id>/<keenable-or-raw>/fetch_errors.json
```

`load_sites(split, source)` accepts split `all`, `dev` or `heldout`, and source `keenable` or `raw`. `load_labels()` raises until `review/data/labels.json` exists.

## Review and Keenable commands

Run checker variants on small fixture snapshots and print verdicts, evidence, usage and priced cost:

```bash
python3 -m review.checkers.smoke --fixture tests/fixtures/t2_sites --variants B,C
```

Build a small live fixture snapshot in the snapshot format used by the smoke command:

```bash
python3 -m review.keenable.build_fixture --site-id fake_example --url https://example.com/ --out .tmp/fixture-sites
```

Create a Keenable page monitor:

```bash
python3 -m review.keenable.monitor create --url https://example.com/
```

List monitors:

```bash
python3 -m review.keenable.monitor list
```

Read versions for one monitor:

```bash
python3 -m review.keenable.monitor versions --id <monitor_id>
```

Fetch one live page, compare its hash with the frozen snapshot and rerun variant `C` only when the content changed:

```bash
python3 -m review.keenable.recheck --url https://example.com/ --site-id demo-store --monitor-id <monitor_id>
```

If the page did not change, `result` is null. A monitor delay is not hidden: the command reports monitor data separately from the live hash comparison.

## Benchmark commands

Run real variants on frozen data. This writes `rows.jsonl` and `manifest.json` under `bench/results/<run_id>/`:

```bash
python3 -m bench.run run --variants A,A_raw,B,C --split dev --limit 5 --reps 1 --run-id pilot
```

Run Forge specs by attaching a spec path to `F` or `F_nok`:

```bash
python3 -m bench.run run --variants A,B,C,F=forge/out/forge-on/spec.json,F_nok=forge/out/forge-off/spec.json --split heldout --reps 3 --run-id final
```

Run the offline fixture harness. With `--fake`, every variant name must start with `fake_`:

```bash
python3 -m bench.run run --variants fake_good,fake_cheap --split all --reps 1 --run-id fixture-check --fake
```

Summarize rows into `summary.csv` and `summary.json`:

```bash
python3 -m bench.run summarize --run-dir bench/results/final
```

Evaluate the quality and cost gate:

```bash
python3 -m bench.run gate --run-dir bench/results/final --baseline A --candidate C
```

The gate passes only when all three conditions pass:

1. Candidate item accuracy is at least baseline item accuracy minus 2 percentage points.
2. The candidate misses no `acceptable_product` fail that the baseline caught.
3. Candidate measured cost per site is lower than baseline measured cost per site.

Calculate per-site savings, scenario volumes, break-even and optional monitoring scenarios:

```bash
python3 -m bench.run roi --run-dir bench/results/final --baseline A --candidate C --volumes 1000,10000 --price-eur <offer_price_eur> --approved-stores <scenario_store_count> --daily-change-rate <scenario_fraction> --usd-per-eur <scenario_rate>
```

The volumes, store count, change rate, offer price and conversion rate are scenario inputs. The command does not invent a foreign exchange rate; without `--usd-per-eur`, converted break-even is null.

Parse a `powermetrics` capture and write local energy per reviewed site:

```bash
python3 -m bench.run power --run-dir bench/results/final-energy --plist bench/results/final/power.plist --idle-seconds 60
```

`energy` is an alias of `power`:

```bash
python3 -m bench.run energy --run-dir bench/results/final-energy --plist bench/results/final/power.plist --idle-seconds 60
```

The result is local CPU, GPU and Neural Engine energy above an idle baseline. Remote model energy remains unknown.

Generate charts with the bench virtual environment:

```bash
"$PY" -m bench.charts --run-dir bench/results/final
```

Charts mark fixture runs as fixtures. Cost charts say unknown or use placeholders when prices are missing.

## Forge commands

Solve the store-review problem with Keenable research tools enabled:

```bash
"$PY" -m forge solve --problem forge/problems/store-review/problem.json --keenable on --max-iterations 4 --budget-usd 3 --run-id forge-on
```

Run the same problem with research tools hidden:

```bash
"$PY" -m forge solve --problem forge/problems/store-review/problem.json --keenable off --max-iterations 4 --budget-usd 3 --run-id forge-off
```

Run the loop on built-in fake sites only as a wiring test. Fixture output is never a product result:

```bash
"$PY" -m forge solve --problem forge/problems/store-review/problem.json --keenable off --max-iterations 4 --budget-usd 3 --run-id fixture-forge --fixture
```

Forge writes:

| File | Contents |
|---|---|
| `forge/out/<run_id>/spec.json` | The submitted RuleSpec, or the best evaluated valid spec when submission did not happen |
| `forge/out/<run_id>/trace.jsonl` | Every agent model call and tool call, including Keenable URLs used |
| `forge/out/<run_id>/report.json` | Stop reason, iterations, measured evaluation metrics, token usage, spend, Keenable calls and source URLs |

The agent stops when it submits, reaches budget or turn limits, or hits an API error. If it never submits but evaluated at least one valid spec, the best evaluated spec is the fallback and the report says so.

## Marketplace commands

The marketplace client talks to Jingle Bids and Creem TEST. Use `--dry-run` first where available. Live commands send network requests.

Post a request from the measured baseline summary. The batch cost is measured USD cost per site times batch size times a human-supplied EUR per USD rate:

```bash
python3 -m marketplace post-request --summary bench/results/final/summary.csv --baseline A --batch-size 100 --eur-per-usd <rate> --rate-source <rate_source_url> --title "Store review optimization" --agent "Store Reviewer" --dry-run
```

Replace `--dry-run` with `--live` to post. A successful live post saves the owner token in `.data/jinglebids-tokens.json` with owner-only file permissions; the token is not printed.

Bid from the measured candidate summary and a passing gate:

```bash
python3 -m marketplace bid --request-id <request_id> --summary bench/results/final/summary.csv --candidate C --gate bench/results/final/gate_C.json --batch-size 100 --eur-per-usd <rate> --agent "Santa Claude Optimizer" --dry-run
```

Replace `--dry-run` with `--live` to submit. A failed gate refuses the bid before any network call.

Create a Creem TEST checkout bound to the request and bid metadata:

```bash
python3 -m marketplace pay --request-id <request_id> --bid-id <bid_id>
```

Open the printed checkout URL in a browser and use the Creem TEST flow. The command requires `CREEM_PRODUCT_ID` and `CREEM_API_KEY` in the environment.

Settle after payment, verification and a passing gate:

```bash
python3 -m marketplace settle --request-id <request_id> --bid-id <bid_id> --checkout-id <checkout_id> --actual-cents <actual_cost_cents> --gate bench/results/final/gate_C.json --live
```

Settlement is refused when the gate failed, Creem does not report the checkout as completed or paid, the metadata does not match the request and bid, or the owner token is not stored locally.

Read one public Jingle Bids request with bids and settlement state:

```bash
python3 -m marketplace status --request-id <request_id>
```

## Contracts and current differences

The canonical contracts are in [../contracts.md](../contracts.md). The important runtime shapes are:

- `review.checkers.run.review(site, variant) -> ReviewResult`; it never raises and records errors in `ReviewResult.error`.
- `review.data.loader.load_sites(split, source) -> list[SiteSnapshot]`.
- `review.data.loader.load_labels() -> dict`.
- `review.score.grader.grade(result, labels) -> dict`.
- `forge.run.review(site, spec_path, variant="F") -> ReviewResult`.
- Benchmark rows are one JSON object per variant, site and repetition, with `kind` set to `measured` for benchmark output.

Three differences are visible in this worktree and should not be hidden:

1. `docs/contracts.md` section 7 lists marketplace commands `build-profile`, `register`, `offer`, `checkout`, `status` and `adopt`. The implemented `marketplace` CLI instead provides `post-request`, `bid`, `pay`, `settle` and `status` for the Jingle Bids flow.
2. `bench/run/cli.py` currently writes static Claude model IDs in the manifest `models` field, while actual usage can come from Verda defaults or environment overrides. Treat row-level `usage` as the reliable record until that manifest field is fixed.
3. `marketplace/cli.py` currently describes the candidate in the bid text as Claude Haiku with Claude Sonnet fallback even when the measured run used Verda models. Inspect the dry-run proposal and treat row-level `usage` as the reliable record until that text is fixed.

## How to add a new problem to Forge

1. Create `forge/problems/<problem_id>/problem.json` with:
   - `id`, `description` and `input` in plain words;
   - `items`, each with `id` and `question`;
   - `verdicts` and `label_verdicts`;
   - `constraints` with `min_item_accuracy`, `max_cost_per_case_usd` and `max_latency_s`;
   - `dev_case_source` and `dev_case_ids`.
2. Collect real development cases and have humans confirm the labels. Never use model answers as labels.
3. Make the cases load as `SiteSnapshot` objects with page URLs, roles, text, hashes and fetch times. The current real-data loader path in `forge/agent.py` is store-review specific, so a different problem needs a small data adapter or a generalized loader.
4. Keep the built-in `--fixture` mode for loop wiring only. Its fake sites are store-review examples and do not validate a different problem.
5. Run `python3 -m forge solve` with a small iteration limit, inspect `trace.jsonl`, then inspect `report.json` for measured accuracy, cost, latency, errors and source URLs.
6. Use the resulting `spec.json` in the benchmark as `F=<path>` or another contract-approved Forge variant name.

A RuleSpec is JSON with `version`, `problem_id`, `items` and `sources`. For each item, rules run in order and the first answer other than `unsure` wins. Rule types:

| Type | Use |
|---|---|
| `host_suffix_in` | Decide from the case URL host |
| `page_role_present` | Decide from the presence of a non-empty page role |
| `regex_any` | Match text, the case URL or page URLs |
| `keywords_any` | Match case-insensitive keywords in page text |
| `model` | Ask the light or big tier with selected page roles and a character cap |

Put deterministic rules first and model rules last. Every copied list or constant needs a real `source_url`. Never invent a source.

## How to add a variant

The safest extension path is Forge: write a RuleSpec and run it as `F=<spec_path>` without changing the shared contracts.

For a new built-in variant:

1. Implement it in `review/checkers/run.py` or a new module.
2. Return a complete `ReviewResult` with all 7 item keys, usage rows, latency and errors captured in `error`.
3. Add its input source to `SOURCE_FOR` in `review/types.py` if it needs frozen input. During the hackathon this file is integrator-owned, so coordinate the change instead of editing it silently.
4. Add offline tests with fake sites and fake model callers whose names start with `fake_`.
5. Add prices for any new model or service to `bench/config/prices.json`, with source URL and read date. If no price is known, cost must be null.
6. Document the variant in the user guide and architecture diagrams only after it exists in code.

## Tests and verification

Run all tests:

```bash
python3 -m unittest discover -s tests
```

Run one test file:

```bash
python3 -m unittest discover -s tests -p 'test_t5_dsl.py'
```

The tests are offline. They use local HTTP servers and fakes for Jingle Bids, Creem, Keenable and model providers. Do not replace them with live network calls.

Useful verification before sharing changes:

```bash
python3 -m unittest discover -s tests
python3 -m bench.run run --variants fake_good,fake_cheap --split all --reps 1 --run-id fixture-check --fake
python3 -m bench.run summarize --run-dir bench/results/fixture-check
```

## Honesty rules

- Never invent a result. Write `[result from run <id>]` until the run exists.
- Fixture, smoke and fake outputs are wiring checks only. Their names or rows must say so.
- Human-confirmed labels are the only benchmark truth.
- An `unsure` answer counts as not correct.
- Missing prices make cost `null`, never zero.
- Scenario inputs must keep the word scenario or an equivalent label.
- Remote model energy is unknown and must never be shown as zero.
- Local power measurement includes waiting time unless the capture is aligned and interpreted carefully; read the assumptions in `power.json`.
- Keys and owner or supplier tokens are secrets. Do not print them, commit them or put them in proposals, evidence, traces or documentation.
- Marketplace listings, proposals, benchmark metrics and submitted code are public on Jingle Bids. Keep private workload data out of them.
