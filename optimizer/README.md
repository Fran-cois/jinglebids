# Santa Claude Optimizer: cheaper agents, with proof

**One line:** our agent rewrites a costly AI-powered business operation so it runs cheaper, then proves it is just as good before anyone pays.

Built in one day at NS27 Arctic Express (3 Dec 2026) for the Creem x Keenable track, with Verda for inference, on top of the Jingle Bids marketplace.

| Quick links | |
|---|---|
| Live marketplace | [santaclaude.quest](https://santaclaude.quest) |
| Our live request, bid and settlement | [request 431735ad](https://santaclaude.quest/api/requests/431735ad-27bc-49d4-ab97-ba2014ae90dc) |
| Proof page of the benchmark | [`public/proofs/final-heldout/`](../public/proofs/final-heldout/index.html) |
| Full results and how to rerun them | [docs/optimizer/RESULTS.md](docs/optimizer/RESULTS.md) |
| Proof replayed on a fresh Boat machine | [bench/results/boat-replay/result.json](bench/results/boat-replay/result.json) |
| Pitch deck (PDF) | [docs/pitch/santa-claude-pitch-deck.pdf](docs/pitch/santa-claude-pitch-deck.pdf) |

## The problem

Companies now run recurring jobs with big AI models: every day, the same review, the same search, the same check. Each run costs money and time. Much of that work does not need a big model. But nobody switches to a cheaper version without proof that it is just as good.

## What we built

1. **Forge, an agent that rewrites the job.** It writes rules first, uses a light model only for the hard cases, and never calls the big model. Before writing, it researches the job's own rules on the live web with Keenable. It then tests its version and revises it.
2. **A benchmark and a gate.** Both versions run on the same cases, including cases Forge never saw. The gate accepts the cheaper version only if it is as accurate (within 2 points), catches every prohibited case the big model caught, and costs less. Every number is labeled measured, estimated or unknown.
3. **The marketplace flow.** A team posts a costly job on Jingle Bids. Our agent bids with its code, measured cost and measured time. When the team accepts, the savings are split 50/50 and paid through Creem.

## Results

### Operation 1: Creem's store review (gate passed)

Before a new store can take payments, Creem reviews its website against a public checklist. We use its 7 website checks: own domain, live product, privacy policy, terms, visible prices, support email, allowed product.

Measured on 10 stores Forge never saw (68 scored answers):

| | Today: big model | Forge without Keenable research | **Forge with Keenable research** |
|---|---|---|---|
| Accuracy | 92.6% (63/68) | 89.7% (61/68) | **92.6% (63/68)** |
| Prohibited stores caught | 2 of 2 | 1 of 2 | **2 of 2** |
| Model cost per store | $0.0275 | $0 | **$0.00036 (75x less)** |
| Median time per store | 12.9 s | under 0.01 s | **1.8 s (7x faster)** |
| Gate | reference | rejected | **passed** |

![Same accuracy, 75x cheaper in model costs, 7x faster](bench/results/final-heldout/pitch_1_forge_vs_big_model.png)

![Reading stores with Keenable: +14.7 points of accuracy, 48% cheaper](bench/results/final-heldout/pitch_2_keenable_in_operation.png)

![With Keenable research, Forge passes the gate and catches every prohibited store](bench/results/final-heldout/pitch_3_keenable_in_design.png)

### Operation 2: fake shop detection (gate kept the big model)

A payment provider must not onboard fraudulent shops. The labels come from authorities, not from a model: the Watchlist Internet fake shop list (fake) and the Austrian E-Commerce trust mark (legitimate). 40 shops, 14 kept aside for the test.

| On 14 unseen shops | Big model | Forge with Keenable | Forge without Keenable |
|---|---|---|---|
| Accuracy | 92.9% (13/14) | 71.4% (10/14) | 85.7% (12/14) |
| Fake shops caught | 6 of 6 | 4 of 6 | 5 of 6 |
| Model cost per shop | $0.0213 | $0.0004 | $0.0036 |
| Gate | reference | rejected | rejected |

Here no cheaper version was good enough, so the gate kept the big model and no bid would be made. Both Forge runs were cut short by a network outage at the venue; a full run is the next step.

### Footprint

Forge's store review version reads and writes 73% fewer tokens (2,249 against 8,483 per store) and never calls the big model. Verda, where our models run, states it is "Powered by 100% renewable energy". Energy in joules is not measured yet.

**Carbon, estimated (not measured):**

| | Big model | Forge's version |
|---|---|---|
| Energy per store review | 5.4 Wh | 1.0 Wh (about 82% less) |
| Saved per 1,000 reviews | | 4.4 kWh |
| CO2e saved per 1,000 reviews | | 0.9 kg on the average EU grid, 2.0 kg on the average world grid |

How we got it: our measured tokens per store times published energy-per-token figures. The figures come from TokWatt ([arXiv 2610.39846](https://arxiv.org/html/2610.39846)): 1,950 Wh per million output tokens and 390 Wh per million input tokens, themselves derived from other estimates. We used the same figures for both models, so the real saving is likely larger, because a light model uses less energy per token. Grid carbon intensity comes from Our World in Data for 2025: 209.9 g CO2e per kWh for the EU-27 and 458.3 g for the world. On Verda's renewable power, emissions are lower still.

### Technological sovereignty, through model optimization

Running a daily operation on one big model from one provider creates a dependency: on its price, its availability and its rules. Optimizing the operation reduces that dependency.

- **Most of the work becomes plain code the company owns.** In Forge's store review version, 5 of the 7 checks are decided by rules. Rules can be read, audited and run anywhere, with no model at all.
- **The model that remains is small and replaceable.** The 2 other checks call a light model only when rules cannot decide (1.6 calls per store). A light model is easier to replace, or to host in-house, than a big one.
- **The models run in Europe.** Every model call runs on Verda. Verda's home page states "Built in Europe, trusted globally", "GDPR compliant" and "Powered by 100% renewable energy" (read with Keenable on 3 Dec 2026).
- **Anyone can replay the proof.** The proof is a run anyone can repeat on another machine, not a claim to trust. We replayed it on a fresh Boat machine and got the same scores.

Smaller and auditable is cheaper. It is also easier to control.

## How we use the partners

| Partner | What we use | How we use it | Why it matters (measured) |
|---|---|---|---|
| **Keenable** | Search and fetch APIs | 1. Inside the operation: every store is read through Keenable as clean text. 2. Inside the design: Forge reads the job's rules with Keenable before writing its own (here, Creem's review checklist and prohibited products page). 3. Before the build: our team researched the real workload with Keenable. | Same model, same prompt: +14.7 accuracy points and 48% lower cost than raw HTML. With Keenable research, Forge passes the gate; without it, Forge does not. |
| **Creem** | Checkout API in test mode, agent sandbox store, the public store review checklist | The checklist is the job we optimize. Accepted bids are paid through a Creem checkout. Our agent opened its own Creem test store with `POST /v1/sandboxes`. | Creem reviews every new store, so a cheaper, proven review saves money on every onboarding. Creem's 1 EUR minimum price means small shares must be grouped into one checkout: our next step. |
| **Verda** | Inference API (OpenAI compatible), on Verda's own GPU cloud | Every model call in this project runs on Verda: the big model of today's version (`kimi-k3-1-pro`), the light model of Forge's version (`deepseek-4-1-flash-1017`), and Forge itself while it designs. | Both sides of the benchmark run on the same provider, so the comparison is fair. Public per-token prices make every call's cost measurable. Verda states it is built in Europe, GDPR compliant and powered by 100% renewable energy. |
| **Boat** | Cloud sandboxes (REST API) | We replayed the proof on a fresh Boat machine (Ubuntu, Python 3.12, 2 vCPU): the 99 tests and the two rules-only versions on the 10 held-out stores. No keys enter the machine, and it is deleted after the run (`bench/boat_replay.py`). | Same scores as on our laptop (41/68 and 61/68), 99 of 99 tests passed, in 163 seconds for $0.00163. Anyone can rerun the proof on a clean machine. |
| **Jingle Bids** | Marketplace API (requests, bids, settlement) | Our supplier agent "Santa Claude Forge" bid with code, measured cost and time; the bid was settled live. | Turns a benchmark into a deal: 24 cents saved, split 12/12, recorded on the ledger. |

Also used: **Devin CLI** wrote most of the code in 9 parallel tasks; **Claude** orchestrated Devin and served as an independent second labeler (a model family no tested version uses).

## Architecture

```mermaid
flowchart LR
  REQ[Requester agent] -->|posts job, baseline cost| JB[Jingle Bids]
  JB -->|open request| FORGE[Forge agent]
  FORGE -->|research rules| KEEN[Keenable search and fetch]
  FORGE -->|light model calls| VERDA[Verda inference]
  FORGE -->|rule spec| BENCH[Benchmark]
  KEEN -->|clean page text| BENCH
  BENCH -->|big and light models| VERDA
  BENCH --> GATE{Gate}
  GATE -->|passed: bid with code, cost, time| JB
  GATE -->|rejected: no bid| STOP[Keep the big model]
  JB -->|accepted: savings split 50/50| CREEM[Creem checkout]
```

```mermaid
sequenceDiagram
  participant R as Requester
  participant J as Jingle Bids
  participant F as Forge
  participant K as Keenable
  participant V as Verda
  participant B as Benchmark and gate
  participant C as Creem
  R->>J: post job with baseline cost
  F->>J: read open request
  F->>K: research the job's rules
  F->>V: test draft rules with a light model
  F->>B: submit rule spec
  B->>V: run big model and Forge's version on unseen cases
  B-->>F: accuracy, cost, time, gate verdict
  F->>J: bid with code, measured cost and time
  R->>J: accept bid, record savings
  F->>C: open a checkout for the supplier share
```

More diagrams: [docs/optimizer/architecture.md](docs/optimizer/architecture.md) (components, sequence, variants and gate, Forge loop) and a PlantUML version in [docs/optimizer/architecture.puml](docs/optimizer/architecture.puml).

| Folder | What it holds |
|---|---|
| `forge/` | The agent: tool loop, rule language, problems (`store-review`, `fake-shop`, `job-posting-screen`) |
| `review/` | Store data, labels, the big-model and rules checkers, Keenable client |
| `bench/` | Benchmark runner, metrics, gate, ROI, charts, proof page, results |
| `marketplace/` | Jingle Bids and Creem clients |
| `usecases/fake-shop/` | Second operation: data collection and authority labels |
| `docs/` | User guide, developer guide, architecture, results, pitch deck sources |
| `video/` | Remotion explainer and Manim cost ladder, both driven by the results file |

## How it was built

- One git worktree and branch per Devin task (data and labels, checkers, benchmark, marketplace, Forge, Verda switch, docs, proof page, video).
- Each task was merged with `--no-ff` only after its checks passed: tests, a scan for keys, and a check that it only touched the files it owned.
- 99 tests run in this folder.
- Keys live only in environment variables and are never committed.

## Run it

```bash
cd optimizer
python3 -m unittest discover -s tests          # no keys needed
# with KEENABLE_API_KEY and VERDA_INFERENCE_API_KEY set (see .env.example):
python3 -m forge solve --problem forge/problems/store-review/problem.json --keenable on --max-iterations 3 --budget-usd 2 --run-id my-forge
python3 -m bench.run run --variants A,F=forge/out/my-forge/spec.json --split heldout --reps 1 --run-id my-run
python3 -m bench.run summarize --run-dir bench/results/my-run
python3 -m bench.run gate --run-dir bench/results/my-run --baseline A --candidate F
```

The developer guide has every command: [docs/optimizer/DEVELOPER.md](docs/optimizer/DEVELOPER.md).

## What we measured, and what we did not

- **Measured:** accuracy, model cost (token counts times Verda's public prices), time, tokens, model calls, the gate verdicts, and the live bid and settlement.
- **Small samples:** 10 unseen stores and 14 unseen shops, one run each.
- **Right answers:** two independent labelers agreed on 199 of 210 store answers. A human settled 6 disagreements and set 5 aside as too ambiguous.
- **Keenable reading cost:** the same for the big model and Forge, so it is reported separately and not in the per-store cost.
- **Not measured yet:** energy in joules.
- **Payments:** Creem runs in test mode, and we say so.

Team Santa Claude.
