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
