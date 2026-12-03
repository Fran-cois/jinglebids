# Santa Claude results: what we built and what we measured

For agents and teammates joining the project. Every number below was measured on 3 December 2026 and can be rerun with the commands at the end. Nothing here is estimated unless it says so.

## In one paragraph

A business runs a costly operation with a big AI model. Our agent, **Forge**, writes a cheaper version of that operation: rules first, a light model only for hard cases, the big model never. A benchmark then compares both versions on cases Forge never saw. A **gate** accepts the cheaper version only if it is as accurate, catches every prohibited case, and costs less. The offer is posted on the Jingle Bids marketplace, paid through a Creem checkout (test mode), and the savings are split 50/50.

## The operation: Creem's store review

Before a new store can take payments, Creem reviews its website against a public checklist (docs.creem.io, "Account Reviews"). We use the 7 checks a website shows:

`own_domain`, `product_live`, `privacy_policy`, `terms_of_service`, `pricing_visible`, `support_email`, `acceptable_product`.

- **Data:** 30 public store websites. 20 are for design ("dev"); 10 are kept aside ("held-out") and never used to design or tune anything.
- **Right answers (labels):** 210 in total (30 sites x 7 checks).
  - Two independent labelers agreed on 199: rules plus a Devin reading, and Claude Sonnet 5.5 (a model family no tested version uses).
  - A human settled the 11 disagreements: 6 decided, 5 set aside as too ambiguous.
  - So 205 answers are scored. Set-aside answers count for no version.

## The versions we compared

| ID | Version | Models used |
|---|---|---|
| A | Today: a big model reads the site through Keenable | kimi-k3-1-pro (Verda), 1 call per store |
| A_raw | Same big model, reading raw HTML instead | kimi-k3-1-pro, 1 call |
| B | Rules only | none |
| C | Our first hand-written cascade: rules, then light model, then big model | deepseek-4-1-flash-1017, then kimi |
| F | Forge's version, designed with Keenable research | deepseek-4-1-flash-1017, 1.6 calls per store |
| F_nok | Forge's version, designed without Keenable research | none |

## Results on the 10 held-out stores (run `final-heldout`)

| Version | Accuracy | Model cost per store | Median time per store | Tokens in per store | Gate against A |
|---|---|---|---|---|---|
| A (today) | 92.6% (63/68) | $0.0275 | 12.9 s | 7,167 | reference |
| A_raw | 77.9% (53/68) | $0.0530 | 19.5 s | 17,663 | not tested |
| B | 60.3% (41/68) | $0 | 0.005 s | 0 | not tested |
| C | 67.6% (46/68) | $0.0023 | 5.4 s | 2,719 | rejected |
| **F (Forge with Keenable)** | **92.6% (63/68)** | **$0.00036** | **1.8 s** | **2,189** | **passed** |
| F_nok (Forge without Keenable) | 89.7% (61/68) | $0 | 0.006 s | 0 | rejected |

**What this shows:**

1. **Gain on the operation.** Forge with Keenable is as accurate as today's version, 75x cheaper in model costs and 7x faster. It catches both prohibited stores in the held-out set.
2. **Keenable, role 1: reading each store, inside the operation.** Same big model, same prompt. Reading through Keenable instead of raw HTML gives +14.7 points of accuracy, 48% lower cost and 59% fewer tokens.
3. **Keenable, role 2: researching the rules, before the operation.** With Keenable, Forge read Creem's review checklist and prohibited products page before writing its rules. That version passes the gate. Without that research, Forge reaches 89.7%, below the 90.6% gate, and misses one prohibited store (a furniture shop).
4. **The gate works both ways.** It accepted F and rejected C and F_nok.

## Costs and footprint

- **Designing once costs little.** Forge spent $0.77 to design F (agent $0.72, evaluation $0.01, Keenable $0.04) and $0.46 to design F_nok. At $0.0271 saved per store, F pays for itself after 29 stores.
- **Keenable reading is counted apart.** Reading the stores cost 10 Keenable requests covering 111 page addresses; the same pages serve A, C and F. Its price per store is between $0.0013 and $0.014, depending on whether Keenable bills per request or per page (not confirmed).
- **Footprint:**
  - F processes 73% fewer tokens than A (2,249 against 8,483 per store) and never calls the big model.
  - Verda's home page states "Powered by 100% renewable energy" (read with Keenable, 3 Dec 2026).
  - Energy in joules is **not measured yet**. Remote model energy is unknown, so never report it as zero.

## Rules every agent on this project follows

- **Measured, never simulated.** Label each number measured, estimated or unknown. Creem runs in test mode and we say so.
- **Never invent a number.** A missing value is "not measured".
- **Held-out stays held-out.** Never use the 10 held-out stores to design, tune or choose anything.
- **Keys come from the environment only.** Never open env files, never print keys, never put them in code, logs or URLs.
- **No em-dashes**, plain words, public text in English.

## Reproduce

```bash
cd project
# keys: source the private env file in the same shell, never print it
python3 -m bench.run run --variants A,A_raw,B,C --split all --reps 1 --workers 10 --run-id real-1
python3 -m forge solve --problem forge/problems/store-review/problem.json --keenable on  --max-iterations 3 --budget-usd 2 --run-id forge-on-1
python3 -m forge solve --problem forge/problems/store-review/problem.json --keenable off --max-iterations 3 --budget-usd 2 --run-id forge-off-1
python3 -m bench.run run --variants F=forge/out/forge-on-1/spec.json,F_nok=forge/out/forge-off-1/spec.json --split all --reps 1 --workers 10 --run-id real-forge-1
# held-out rows of both runs were copied to bench/results/final-heldout, then:
python3 -m bench.run summarize --run-dir bench/results/final-heldout
python3 -m bench.run gate --run-dir bench/results/final-heldout --baseline A --candidate F
python3 -m bench.run roi  --run-dir bench/results/final-heldout --baseline A --candidate F --volumes 100,1000,10000 --price-eur 10
python3 -m bench.proof_page --run-dir bench/results/final-heldout --out proofs/final-heldout
.venv-bench/bin/python -m bench.charts.pitch --run-dir bench/results/final-heldout
python3 -m unittest discover -s tests   # 109 tests
```

## Where things are

| What | Path |
|---|---|
| Results, gates, charts | `bench/results/final-heldout/` |
| Proof page | `proofs/final-heldout/index.html` |
| Labels and how they were made | `review/data/labels.json` (`_meta`), `review/data/second_label.py` |
| Forge's specs and traces | `forge/out/forge-on-1/`, `forge/out/forge-off-1/` (local, gitignored) |
| Pitch deck sources | `docs/pitch/deck/` |
| Demo video sources and data | `video/` (`video/data/results.json` is built from the run) |
| User and developer guides, diagrams | `docs/optimizer/README.md`, `DEVELOPER.md`, `architecture.md` |

## Next

- A second operation: fake shop detection (fraud at store onboarding), labels from an official fake shop list. In progress.
- Energy per review in joules on a Verda GPU.
- 100 stores instead of 30.
