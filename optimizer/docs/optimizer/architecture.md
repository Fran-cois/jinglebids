# Store Review Optimizer architecture

The optimizer has four parts: frozen review data, checker variants, measurement, and the marketplace flow. Forge is a generic agent that writes another checker as a RuleSpec. Jingle Bids and the sponsor services are external systems; their internals are outside this repository.

## Components and sponsors

```mermaid
flowchart LR
  subgraph "Inputs"
    sites["Public store sites"]
    humans["Human labelers"]
  end

  subgraph "Optimizer"
    snapshots["Frozen snapshots"]
    labels["Confirmed labels"]
    variants["Review variants"]
    forge["Forge agent"]
    spec["RuleSpec"]
    bench["Benchmark"]
    gate["Quality gate"]
    market["Marketplace client"]
    power["Local power capture"]
  end

  subgraph "Sponsors and marketplace"
    keen["Keenable"]
    anthropic["Anthropic"]
    verda["Verda"]
    creem["Creem TEST"]
    jingle["Jingle Bids"]
  end

  sites --> keen
  keen --> snapshots
  humans --> labels
  snapshots --> variants
  labels --> bench
  variants --> bench
  forge --> spec
  spec --> bench
  keen --> forge
  bench --> gate
  gate --> market
  market --> jingle
  market --> creem
  variants --> anthropic
  variants --> verda
  forge --> anthropic
  forge --> verda
  bench --> power
```

Keenable creates clean Markdown snapshots and gives Forge optional research tools. Anthropic or Verda supply model calls, depending on the configured provider. The benchmark owns rows, summaries, gate, ROI and local energy output. The marketplace client is only a client: Jingle Bids stores requests, bids and settlements, while Creem TEST creates and reports the checkout.

## Request to settlement sequence

```mermaid
sequenceDiagram
  participant R as Requester
  participant S as Supplier agent
  participant F as Forge
  participant B as Benchmark
  participant J as Jingle Bids
  participant C as Creem TEST

  R->>B: Measure baseline job
  S->>F: Solve checklist problem
  F->>B: Return candidate spec
  B->>B: Compare frozen cases
  B-->>S: Summary, gate, run ID
  R->>J: Post request and criteria
  S->>J: Bid with measured proof
  R->>C: Create and pay checkout
  C-->>R: Paid checkout status
  R->>J: Settle actual measured cost
  J-->>R: Requester share ledger
  J-->>S: Supplier share ledger
```

The command-line client refuses to bid when the gate failed. It also refuses settlement when the gate failed, when Creem does not report payment, or when the checkout metadata does not match the request and bid. Jingle Bids records savings shares in its ledger; the optimizer client does not move money itself.

## Variants and the gate

```mermaid
flowchart TD
  snap["Frozen Markdown pages"] --> a["A: big model, all pages"]
  raw["Raw HTML pages"] --> araw["A_raw: big model, raw HTML"]
  snap --> b["B: rules only"]
  snap --> c["C: rules, light model, big fallback"]
  snap --> d["D: C with Verda light model"]
  specf["Forge spec, research on"] --> f["F: RuleSpec"]
  specn["Forge spec, research off"] --> fnok["F_nok: RuleSpec"]

  a --> rows["Benchmark rows"]
  araw --> rows
  b --> rows
  c --> rows
  d --> rows
  f --> rows
  fnok --> rows

  rows --> accuracy{"Accuracy within margin?"}
  accuracy -->|no| reject["Not eligible"]
  accuracy -->|yes| recall{"No missed prohibited product?"}
  recall -->|no| reject
  recall -->|yes| cost{"Cost lower than baseline?"}
  cost -->|no| reject
  cost -->|yes| eligible["Eligible to bid"]
```

The accuracy margin is baseline item accuracy minus 2 percentage points. The prohibited-product check compares sites where the baseline correctly returned `acceptable_product: fail`; if the candidate never returns `fail` for one of those sites, the gate fails. Cost must be measured and lower. Missing prices make cost unknown, so the cost condition cannot pass silently.

## Forge loop

```mermaid
flowchart LR
  start(["Start"]) --> read["Read problem"]
  read --> propose["Propose RuleSpec"]
  propose --> check{"Rules valid?"}
  check -->|no| revise["Revise spec"]
  revise --> propose
  check -->|yes| evaluate["Evaluate on dev cases"]
  evaluate --> mistakes["Read measured mistakes"]
  mistakes --> decide{"Next step"}
  decide -->|revise| revise
  decide -->|submit| submit["Submit spec"]
  decide -->|limit hit| finish["Use submitted or best valid spec"]
  submit --> finalcheck{"Final rules valid?"}
  finalcheck -->|no| revise
  finalcheck -->|yes| write["Write spec, trace, report"]
  finish --> write
```

Forge has at most the configured number of `evaluate_spec` calls and a total USD budget. Each evaluation runs the deterministic RuleSpec interpreter on development cases and returns per-item accuracy, `unsure` rates, model calls, cost, latency, errors and mistakes. Forge does not read the label file directly, although the mistake list can include the expected label for a wrong answer; the system prompt forbids case-specific rules and tells the agent to generalize. If the agent does not submit, the runner can keep the best evaluated valid spec and marks that fallback in `report.json`.

## PlantUML version

The same component view is also stored in [architecture.puml](architecture.puml) for tools that prefer PlantUML.
