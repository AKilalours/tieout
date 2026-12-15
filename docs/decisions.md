# Design decisions

Each entry: the choice, what else was considered, and why.

## D1. Plain Python orchestrator, no agent framework (for now)
**Considered:** LangGraph, CrewAI. **Why:** seven agents with typed inputs and outputs fit in a few hundred lines that can be read and defended line by line. A framework is added only if a concrete need (durable state, parallel branches) shows up.

## D2. Models never do arithmetic
**Considered:** letting the model compute NOI and cap rate. **Why:** a wrong number from a model looks exactly like a right one. All math lives in `tieout/cre/rules.py` or in workbook formulas that mirror it, and is tested.

## D3. Money as Decimal
**Considered:** floats, integer cents. **Why:** floats drift (0.1 + 0.2 != 0.3). Decimal keeps cents exact and still handles rates like 0.055.

## D4. A Deal Ledger of cited facts between agents
**Considered:** passing full documents, or a long shared context. **Why:** a fact cannot exist without a citation, so every deck number traces back. Each agent receives only the facts it needs, which keeps prompts small and makes change propagation a diff over facts.

## D5. Generated private documents with answer keys
**Considered:** collecting real offering memos. **Why:** real rent rolls are private, and public OMs are copyrighted. Answer keys make extraction and math exactly scorable; real public sales data keeps the market grounded.

## D6. Local models by default
**Considered:** a hosted model everywhere. **Why:** free, private, and recorded outputs make CI deterministic. A hosted model is used only for the model comparison run.

## D7. Strange numbers are flagged, not fixed
**Considered:** auto-correcting outliers. **Why:** a reviewer must see what changed and why. Checks return findings with a severity; only a "block" stops a deliverable.

## D8. Rules first, model second, and every fact says which decided it
**Considered:** sending every document to a model. **Why:** rules read the known layouts exactly and for free; a model is used only where rules cannot place something. Each fact records `extracted_by`, so the eval reports the split instead of hiding it.

## D9. The checker reopens the outputs instead of trusting the agents
**Considered:** trusting the deck writer's manifest. **Why:** a checker that reads what an agent says it did can only catch honest mistakes. TieOut's checker parses the finished .pptx, extracts every number, and matches it against the workbook as recalculated by LibreOffice. It caught three real bugs in the deck writer while it was being built (see tests/test_deck_and_checker.py).

## D10. No digits in slide text, only references
**Considered:** letting text carry numbers and checking them afterwards. **Why:** refusing typed numbers up front means a model can later reword the prose without being able to introduce a figure. The writer raises before any deck is written.

## D11. Any OpenAI-compatible model, recorded and replayed
**Considered:** one vendor's SDK. **Why:** the same three settings reach a local model or a hosted one, which is what makes the model comparison a one-line change. Every answer is recorded, so CI replays exactly what the model said and a prompt change shows up as a diff.

## D12. A model writes words; the workbook supplies numbers
**Considered:** letting the model write finished sentences. **Why:** the narrative and outreach agents write with placeholders. A typed number is sent back once with the reason, then the template is used. Wording can improve without any risk to the figures.

## D13. The dependency graph is read from the workbook's formulas
**Considered:** a hand-written list of what affects what. **Why:** a hand list goes stale the first time a template changes. Parsing the formulas means "change the ask" marks exactly the cells and slides downstream, and nothing else.

## D14. Friction is measured on behavior, with near misses in the test set
**Considered:** counting thumbs-downs. **Why:** brokers rarely complain; they regenerate, type over numbers, or fix it in Excel. The first detector version read praise containing "why" as a complaint; the simulated test set now includes satisfied-but-busy users and a held-out set of phrasings.

## D15. Tester sessions are kept in a private repository, one file per session
**Considered:** a secret Gist, a database, the hosted app's own disk. **Why:** the hosted app's disk is wiped on every restart, so the friction detector would never see a week of real use. A secret Gist is unlisted, not private: anyone with its link can read it. A private repository is private, free, and a fine-grained token can be limited to that one repository's contents, so a leaked token cannot touch anything else. One file per session means two testers never overwrite each other, and each write sends the whole session, so a failed write is repaired by the next one. Logging never blocks or breaks the app: the event always lands in the local file first, and the upload runs in the background. `python -m tieout.friction` reads only sessions the app wrote (random 12-character ids); simulated sessions cannot pass that check, so measured and real results never mix.
