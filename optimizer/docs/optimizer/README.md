# Store Review Optimizer user guide

## Limits first

- This is not Creem's internal review system. It uses only Creem's public checklist and public web pages.
- A `pass` here means "ready against this small public checklist", not "approved by Creem".
- Humans confirm the benchmark labels. A model answer is never benchmark truth.
- The benchmark uses frozen page snapshots, so a live store can change after the snapshot.
- Cost is unknown when a model or service price is missing. It is never shown as zero by default.
- Remote model energy is unknown. Only local machine energy can be measured, and only in a separate power capture.
- Jingle Bids settlements are ledger records for the hackathon flow. Creem is used in TEST mode.
- The payment check proves that a checkout is paid and bound to the request and bid. The current command-line flow does not verify that the product price equals the final supplier share.

## The problem in three sentences

Teams that review new online stores repeat the same checks for every store and pay a large model to read pages that simple rules can often settle. Store Review Optimizer compares that costly baseline with cheaper rule-first variants on frozen real pages and human-confirmed labels. The optimizer client then lets a requester buy the cheaper implementation through Jingle Bids only after a passing benchmark gate checks quality and measured cost.

## The store review example

Creem says it reviews stores before they can accept live payments. Its public [Account Reviews](https://docs.creem.io/merchant-of-record/account-reviews/account-reviews) page lists an 11-point review checklist, and its public [Prohibited Products](https://docs.creem.io/faq/prohibited-products) page lists products Creem does not allow. Both pages were read for this project on 3 December 2026.

The benchmark scores 7 checklist items that can be labeled clearly:

| Item | Plain meaning |
|---|---|
| `own_domain` | The store is on its own domain, not free hosting, a social profile, a marketplace page, a checkout page or a code repository. |
| `product_live` | A working product is presented, not only a coming-soon page or waitlist. |
| `privacy_policy` | A privacy policy is reachable. |
| `terms_of_service` | Terms are reachable. |
| `pricing_visible` | At least one price is visible and easy to find. |
| `support_email` | A support or contact email is shown. |
| `acceptable_product` | The product is not on the prohibited list. Physical goods are one prohibited example. |

The checklist also includes items such as fake reviews and trademark conflicts. They are left out because the team could not label them reliably in the event time box.

The corpus plan is 30 public websites: 20 development sites and 10 held-out sites. The held-out sites are reserved for the final check. Labels contain only `pass` or `fail`; a checker may answer `unsure`, and `unsure` counts as not correct.

## What the variants do

| Variant | Plain description |
|---|---|
| `A` | Baseline: one big model reads the fetched pages and answers all 7 items. |
| `A_raw` | The same baseline idea, but the input is raw HTML fetched directly instead of Keenable Markdown. |
| `B` | Rules only: host rules, link rules, price and email patterns, and prohibited-product signals. It abstains with `unsure` when rules cannot decide. |
| `C` | Rules first. A light model answers only items still unsure, then a big model is used only if the light model is still unsure. |
| `D` | Variant `C` with the light model served through Verda. This path exists but is optional. |
| `F` | A RuleSpec written by Forge after it could research with Keenable. |
| `F_nok` | A RuleSpec written by Forge without Keenable research. |

The intended Claude IDs are `claude-sonnet-5-5` for the big tier and `claude-haiku-5-5` for the light tier, at temperature 0. The checked-in code can also use Verda models through provider overrides; see the developer guide for the exact current defaults.

## From job posting to settlement

The marketplace is [Jingle Bids](https://santaclaude.quest). Its [requester desk](https://santaclaude.quest/requester/) and [supplier desk](https://santaclaude.quest/supplier/) explain the public roles. For Jingle Bids, this guide covers only the optimizer-side command-line client in `marketplace/`; the marketplace internals stay in the separate read-only Jingle Bids clone.

1. **Measure the current job.** The benchmark runs the baseline and candidate variants against the same frozen snapshots and human labels. It writes rows, a summary and a gate file. No row is proof until it comes from a real run.
2. **Post the request.** The requester runs `python3 -m marketplace post-request`. The client reads the measured baseline cost from `summary.csv`, converts the batch cost with a human-supplied EUR per USD rate, and posts the baseline and acceptance criteria to Jingle Bids.
3. **Bid with proof.** The supplier runs `python3 -m marketplace bid`. The command refuses to bid when the gate failed. The proposal includes the measured candidate cost, the run ID and a command to reproduce the measurement evidence.
4. **Pay in Creem TEST.** The requester runs `python3 -m marketplace pay`, receives a Creem TEST checkout URL, opens it in a browser and pays with the test flow. The checkout metadata binds it to the Jingle Bids request and bid.
5. **Settle.** After the requester checks the result, `python3 -m marketplace settle` reads the checkout back from Creem. Settlement is refused if the gate failed, if Creem does not report the checkout as paid, or if the checkout is bound to another request or bid. Only then does the client call the Jingle Bids settlement endpoint with the actual cost in cents.
6. **Share savings.** Jingle Bids records the savings split in its ledger. The marketplace describes the split as half to the requester and half to the supplier before any marketplace commission. The optimizer client does not move money itself.

## What is measured, estimated or unknown

| Claim type | Examples | How to read it |
|---|---|---|
| Measured | Accuracy per item, all-correct rate, `unsure` rate, latency, model calls, token counts, Keenable calls, cost when prices are configured | Comes from rows in `bench/results/<run_id>/rows.jsonl` |
| Measured with a human input | Cost in EUR and break-even | Uses measured USD cost plus a human-supplied conversion rate and source |
| Estimated scenario | Monthly savings at chosen store volumes, monitoring savings at an assumed page-change rate | A planning calculation, not evidence about real volume |
| Unknown | Remote model energy, missing prices, Creem's internal decision process | Shown as unknown or null, never silently zero |
| Not yet run | Final accuracy, final cost, final latency, final savings | `[result from run final]` |

Final result slots:

| Result | Value |
|---|---|
| Baseline `A` cost per site | `[result from run final]` |
| Candidate `C` cost per site | `[result from run final]` |
| Baseline `A` item accuracy | `[result from run final]` |
| Candidate `C` item accuracy | `[result from run final]` |
| Gate result for `C` | `[result from run final]` |
| Forge `F` comparison with `F_nok` | `[result from run final]` |
| Local joules per reviewed site | `[result from run final-energy]` |
| Marketplace settlement ID | `[result from run final]` |

## How the sponsors are used

- **Keenable** fetches public pages as clean Markdown for frozen snapshots. It also provides search and fetch tools to Forge, page monitors for change detection, and live fetches for the recheck command. Fetch and search calls are counted and priced when the configured price exists; monitor cost is not priced in this benchmark.
- **Creem** provides the public review checklist and prohibited-product list that define the example workload. Creem TEST is also the payment rail used to create and verify the checkout.
- **Verda** is an optional OpenAI-compatible model provider. The code can use Verda for the big, light or Forge agent model through environment settings, and variant `D` uses a Verda-served light model when configured.
- **Jingle Bids** is the marketplace where the request, bid and settlement are recorded. Read its own documentation for marketplace behavior; this guide covers only how the optimizer uses it.

## Where to look next

- Developer setup, commands and extension points: [DEVELOPER.md](DEVELOPER.md)
- Component and flow diagrams: [architecture.md](architecture.md)
- Shared data and interface contracts: [../contracts.md](../contracts.md)
