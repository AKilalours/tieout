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

## D16. A blocked deal cannot reach a buyer
**Found by:** a tester approved a buyer email for a deal the checker had blocked. **Why it happened:** approval checked only that a name was given. **Now:** drafts for a blocked deal are held with the reason, the page shows no Approve button, and `outreach.approve` refuses anything not awaiting approval, so a different UI cannot skip the rule either.

## D17. The review status reflects every finding, and there is one lender floor
**Found by:** two testers saw "Ready to send" next to "DSCR below the lender floor", and the floor was 1.20 in one place and 1.25 in another. **Why it happened:** market findings were forced to "info", which never changes the status, and the chart hard-coded its own floor. **Now:** findings keep their own severity, repaired or partly read values are a warning that names each value and its page, and `MIN_DSCR` (1.25, the stricter common floor) is the only floor: the checker, the copy and the chart all read it.

## D18. Totals are formulas; a typed slide number is blocked unless a document states it
**Found by:** a tester traced market rent to a typed cell that nothing tied to the rent roll. **Why it happened:** the writer typed the documented total instead of summing the rows. **Now:** each unit's market rent is its own cited fact, the total is `=SUM()` over those rows, and the checker opens the workbook and blocks any slide number that sits in a typed cell no document states. Recorded sales and labelled cap-rate assumptions are the only typed inputs allowed, and the trace names them as such.

## D19. Comps leave out sales that are not one building at market
**Found by:** testers saw a comps median of about $81K a home in Brooklyn and addresses like "1201 Ocean Parkway, 56". **Why it happened:** city sales include transfers far below market and portfolio prices recorded on several lots. **Now:** sales below 40% or above 3x the borough median per home are left out, the same price on the same day on two lots is treated as a portfolio and left out, a sale in the subject's neighborhood scores higher, addresses are cleaned, and each comp shows its sale price and month. **Still open:** distance. The city sales file has no coordinates; joining it to PLUTO by block and lot would allow a radius.

## D20. Deal room: the seller's own latest words, and nothing else, go to the model
**Considered:** sending the whole thread to a long-context model; retrieval by similarity. **Why:** a long context still holds the old ask, the buyer's offer and the quoted first email, and the model has to guess which one is current; similarity search ranks the quoted old ask as highly as the new one. The deal-room agent strips quoted text, keeps only what ownership's side said, lets a later statement replace an earlier one, and gives the model only the messages that set a current term: about 5% of the thread. Every dropped message carries its reason, so a reviewer can check what stayed out. **Measured against:** the same patterns over the whole thread, which a first version of the eval could not tell apart from the agent because every reply quoted only the latest email. Real threads quote the first email and forward old teasers; once the threads did too, the difference showed (see README).

## D21. Judges are checked against a person, blind, and an independent judge is added
**Considered:** trusting a judge's scores, or a bigger judge. **Why:** the first judge was the same family as a candidate and favored its own writing. A person now labels the same texts first without seeing the model or any judge, and each judge is trusted per criterion only where it agrees (within one point on 80% of texts, weighted kappa at least 0.4). A second judge comes from a family none of the candidates come from, so self-preference shows up as a gap between the two.

## D22. Rent regulation comes from the state's building list, and "not listed" is not "free market"
**Found by:** a broker tester: nothing in the deck said whether a prewar Brooklyn walk-up has rent-stabilized units, the first thing a New York buyer asks. **Source:** the state's building registration file, published per borough by the NYC Rent Guidelines Board, matched to the deal by block and lot. **Why three answers:** the list names buildings with at least one stabilized unit, not which units, and the Board notes it may miss some buildings. So a listed building is "stabilized" (the deck says so and the checker asks for the registration before any rent upside is priced), an unlisted one is "not on the list", and without the file the answer is "unknown" and the deck says nothing.
**Found on the first run:** the labelling page started every score at 3, and a click-through run saved 155 of 160 labels as 3; scored against those, both judges looked untrustworthy, which measured the default, not a person. The labels were discarded, no score is preselected now, Save stays disabled until every line is scored, and calibration refuses a labeller whose scores are nearly all one value.

## D23. Tests never write to the real usage log
**Found by:** the first real-session friction report showed 29 sessions, each one click on deal_01 and gone. **Root cause:** the app test opens a deal, the app logged it to the real events file, and each test run looked like a real person who left. With the private store configured, test runs would also have been uploaded as real sessions. **Now:** the log location is read when each event is written (`TIEOUT_EVENTS_LOG`), every test gets its own throwaway log with the private store switched off (tests/conftest.py), and a test checks that a test run leaves the real log untouched. The 29 test sessions were removed from the real log; the report now says there are no real sessions, which is true.
