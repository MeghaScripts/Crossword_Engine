# Crossword assignment: one-page summary

## Key choices
- Code builds and validates the grid; the LLM only writes words and clues.
- The creator learns a small, readable strategy, changed in bounded one-step moves.
- A worse round is rolled back. Baseline and learned are compared on unseen days.

## Rejected
- LLM-built grids (cannot be trusted to be valid).
- Agent frameworks and vector search (no problem here needs them).

## What the creator learned
(fill from outputs/improvement_log.json after the real run)

## Did it improve?
(fill from outputs/comparison_report.md, including the spread)

## Where the player is unlike a person
- Outside knowledge: (fill in "solved_without_any_news")
- One try per clue, reads every article in one pass, no memory of earlier reading.

on jan 2
python run_final.py
python check_puzzle.py outputs/final-1.json outputs/final-2.json outputs/final-3.json