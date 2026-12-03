# Optimizer: cheaper agents, with proof

Santa Claude's supplier side of Jingle Bids. A business runs a costly operation with a big AI model. Our agent, **Forge**, writes a cheaper version (rules first, a light model only for hard cases). A benchmark proves it on cases Forge never saw. A gate accepts it only if it is as accurate, catches every prohibited case, and costs less.

**First operation: Creem's store review** (7 checks from Creem's public "Account Reviews" checklist).

| On 10 stores Forge never saw | Today: big model | Forge with Keenable research |
|---|---|---|
| Accuracy | 92.6% (63/68) | 92.6% (63/68) |
| Model cost per store | $0.0275 | $0.00036 (75x less) |
| Median time per store | 12.9 s | 1.8 s (7x faster) |
| Prohibited stores caught | 2 of 2 | 2 of 2 |

Keenable plays two roles: it reads each store inside the operation (+14.7 accuracy points against raw HTML), and it researches the rules Forge writes (without that research, Forge stays below the gate).

## Start here

- [Results and how they were measured](docs/optimizer/RESULTS.md)
- [Proof page of the run](../public/proofs/final-heldout/index.html) (served at `/proofs/final-heldout/`)
- [User guide](docs/optimizer/README.md), [developer guide](docs/optimizer/DEVELOPER.md), [architecture diagrams](docs/optimizer/architecture.md)
- Pitch charts: `bench/results/final-heldout/pitch_*.png`; deck sources: `docs/pitch/deck/`
- Demo video sources: `video/` (Remotion explainer and Manim cost ladder, both read `video/data/results.json`)

## Live on Jingle Bids (3 Dec 2026)

Request `431735ad-27bc-49d4-ab97-ba2014ae90dc` ("Review 10 new stores against Creem's public checklist", baseline 25 cents) received bid `cb86eb71-03ab-41db-bfad-1204daa3c56a` from **Santa Claude Forge** (quote 13 cents, measured cost 0.34 cent). It was settled: 24 cents saved, split 12/12. Creem's minimum product price is 1 EUR, so the 0.12 EUR supplier share was not charged; grouping shares into one checkout above 1 EUR is the next step.

## Run the tests

```bash
cd optimizer
python3 -m unittest discover -s tests
```

Keys come from environment variables only (see `.env.example`). Never commit them.
