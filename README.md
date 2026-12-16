<h1 align="center">TieOut</h1>

<p align="center"><b>A messy deal pack in. An underwriting workbook, an offering memo and buyer emails out.<br>
Every number on every slide traced back to the cell it came from.</b></p>

<p align="center">
<a href="https://github.com/AKilalours/tieout/actions/workflows/ci.yml"><img src="https://github.com/AKilalours/tieout/actions/workflows/ci.yml/badge.svg" alt="ci"></a>
<img src="https://img.shields.io/badge/python-3.10%2B-14202B" alt="python">
<img src="https://img.shields.io/badge/data-NYC%20sales%20%2B%20building%20records-C8A24A" alt="data">
</p>

<p align="center"><a href="https://akilalours.github.io/tieout/"><b>▶ Open the live demo</b></a> · seven real NYC buildings, click any number · <a href="TESTING.md"><b>Test it in 15 minutes</b></a></p>

<p align="center"><img src="docs/img/story_trace.png" width="92%" alt="Click a number on the slide; lines draw to its workbook cell and to the document rows it was read from"></p>

<p align="center"><img src="docs/img/story_move.png" width="46%" alt="Sliders choose among real recalculated workbooks; changed slides light up"> <img src="docs/img/story_catch.png" width="46%" alt="Every deal's status, planted errors marked caught"></p>

<p align="center">
<img src="docs/img/slide_1.png" width="32%"> <img src="docs/img/slide_2.png" width="32%"> <img src="docs/img/slide_7.png" width="32%">
</p>

<p align="center"><img src="docs/img/story_in.png" width="46%"> <img src="docs/img/story_proof.png" width="46%"></p>

## What it does

```mermaid
flowchart LR
  A[Rent roll<br>Excel · PDF · scan] --> I[Intake]
  B[Operating statement] --> I
  C[Seller email] --> I
  I -->|cited facts| L[(Deal ledger)]
  S[NYC recorded sales] --> P[Comps]
  P --> L
  L --> U[Underwriter<br>live formulas]
  U --> R{{Spreadsheet engine<br>recalculates}}
  R --> D[Deck writer<br>numbers = cell refs]
  N[Narrative<br>words only] --> D
  L --> O[Outreach<br>drafts only]
  D --> K[Checker]
  O --> K
  K --> H[You approve]
```

| Step | Who | Rule it never breaks |
|---|---|---|
| Read the documents | Intake | every fact keeps its file, sheet, cell or page |
| Pick comparable sales | Comps | only recorded city sales, each with its address |
| Build the model | Underwriter | every derived number is a formula, never typed |
| Write the deck | Deck writer + narrative | a model chooses words; numbers come only from cells |
| Draft buyer emails | Outreach | nothing is sent; a named person approves each one |
| Check everything | Checker | reopens the finished files and trusts no agent |
| Apply a change | Orchestrator | reruns only what the workbook's own formulas say moved |

## Results

Measured by `python -m evals.run` on <!--claim:latest.deals-->40<!--/claim--> deal packs built on real NYC buildings, in six layouts from clean Excel to scanned PDF.

| Measure | Result |
|---|---|
| Fields read correctly | <!--claim:latest.extraction_accuracy_all-->97.9%<!--/claim--> |
| Workbook math matching the tested formulas | <!--claim:latest.math_correct-->240<!--/claim--> of <!--claim:latest.math_checks-->240<!--/claim--> |
| Decks with every number traced | <!--claim:latest.decks_tie_out_clean-->40<!--/claim--> |
| Planted errors caught | <!--claim:latest.planted_caught-->8<!--/claim--> of <!--claim:latest.planted_errors-->8<!--/claim--> |
| False alarms | <!--claim:latest.false_alarms-->0<!--/claim--> |
| **Deals with a wrong value and nothing flagged** | **<!--claim:latest.silent_wrong_numbers-->0<!--/claim-->** |
| Scanned PDFs read correctly (the hard case) | <!--claim:latest.extraction_accuracy.scanned_pdf-->86.1%<!--/claim--> |
| Friction detector on simulated sessions, held out | precision <!--claim:friction.held_out.precision-->100.0%<!--/claim-->, recall <!--claim:friction.held_out.recall-->100.0%<!--/claim--> |

### Models: the same deals, measured, then improved

Prompt v1 showed the model the figures and told it not to type them; both local models typed them anyway, so every draft fell back to the template. Prompt v2 gives the model tokens to copy (`{noi|usd}`) and describes the deal in words, never in figures.

| Model | Drafts valid on first try, v1 | v2 | Judge quality, v2 (1 to 5) | Seconds per answer |
|---|---|---|---|---|
| llama 3.1 8B (local) | <!--claim:models_v1.rows.0.first_try_valid-->0.0%<!--/claim--> | <!--claim:models.rows.0.first_try_valid-->100.0%<!--/claim--> | <!--claim:models.rows.0.judge_quality_mean-->3.56<!--/claim--> | <!--claim:models.rows.0.seconds_per_call-->14.08<!--/claim--> |
| qwen 2.5 7B (local) | <!--claim:models_v1.rows.1.first_try_valid-->0.0%<!--/claim--> | <!--claim:models.rows.1.first_try_valid-->68.8%<!--/claim--> | <!--claim:models.rows.1.judge_quality_mean-->3.86<!--/claim--> | <!--claim:models.rows.1.seconds_per_call-->8.11<!--/claim--> |

Every answer is recorded in `evals/recordings/`, so CI replays exactly what each model said. The judge here is qwen itself, which favors its own writing; quality is only compared across models once an independent judge and the human labels are in.

Every number above is filled from `evals/results/` by `python -m evals.claims --write`, and CI fails if they ever disagree.

## Run it

```bash
pip install -e ".[dev]"            # also needs LibreOffice and Tesseract installed
./scripts/fetch_public_data.sh      # real NYC sales and building records
python -m tieout.data.prepare && python -m tieout.data.build
streamlit run streamlit_app.py
```

Connect any OpenAI-compatible model (a local one works):

```bash
export LLM_BASE_URL=http://localhost:11434/v1 LLM_MODEL=qwen2.5:7b
export TIEOUT_LLM_MODE=record      # saves every answer so CI replays it exactly
python -m evals.compare --deals 8  # same deals, several models: quality, rule-breaking, speed, cost
```

## Tested by real users

Brokers, analysts and engineers are invited to [test it in 15 minutes](TESTING.md) on the live demo and
[file a report](https://github.com/AKilalours/tieout/issues/new?template=user-test-report.yml).
Each report is labeled by task and by the agent that owns it, and the [ranked fix list](docs/feedback.md)
puts first what most testers raised.
<!-- tester-reports:start -->
Reports appear here exactly as written. None yet.
<!-- tester-reports:end -->

## Honest limits

- Scanned rent rolls are the weak spot. OCR reads each page three ways and votes; what it still cannot read is checked against the document's own TOTAL row and sent to review, never guessed.
- Rent rolls, operating statements and seller emails are generated on real buildings, because real ones are private. Each has an answer key, which is what makes the scores exact.
- The friction detector is measured on simulated sessions. Real tester sessions are kept privately and reported on their own by `python -m tieout.friction`, never mixed in.
- The judge is only trusted once it agrees with human labels; until then the app says so.
- With prompt v2, llama's copy is valid but leans on the prompt's worked example ("Prewar walk-up with … homes"). Next: rotate examples and score the judge's "specific" criterion against human labels.

Design choices and why: [docs/decisions.md](docs/decisions.md) · Real estate rules: [docs/cre-rules.md](docs/cre-rules.md)
