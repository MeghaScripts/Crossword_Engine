# Crossword engine that learns: one-page summary

## Key choices
- **Code builds and checks the grid.** The model only writes words and clues. Each answer must appear in a sentence copied from that day's article.
- **Small, readable strategy** (topic mix, difficulty, headline words, word length, clue rules), changed at most three steps at a time.
- **Loss** is how far the three scores are from 5.5, plus a penalty for the worst one.
- **A/B test each change** on the same day's news. A worse strategy is rolled back.
- **Two puzzles per round**, because one was too noisy to learn from.
- **Models:** Gemini 3.5 Flash-Lite writes and reflects (3.1 Flash-Lite as fallback). The player is always 3.1 Flash-Lite.
- **My one hand-made rule,** added before the 5 rounds and not between them: a clue for part of a name must not give away the other part, and should ask for the "surname" or "first name".

## What I rejected
- Grids built by the model: validity is easier to guarantee in code.
- Agent frameworks and vector search: nothing here needed them.

## What the creator learned
- **Kept:** raising headline-visible answers from 4 to 5. On round 2's news, loss was 1.92 with the change and 2.75 without.
- **Rejected:** raising it to 6. On round 3's news, loss was 4.00 against 3.00, and it was rolled back.
- The final strategy comes from round 2 and differs from the starting one only in that setting.
- A change proposed after round 5 was never tested and is not used.

## Did it improve?
Not reliably. Two unseen days, two puzzles per strategy per day, each played three times:

| | Baseline | Learned |
|---|---|---|
| Mean loss (lower is better) | 1.85 | 1.46 |
| Loss, 29 December | 2.36 | 1.17 |
| Loss, 30 December | 1.33 | 1.75 |
| Scores in the 5-6 target | 20/36 | 24/36 |
| Sports / Entertainment / Current affairs | 5.33 / 4.75 / 6.08 | 6.00 / 5.75 / 6.50 |

Repeat plays of a learned puzzle gave identical scores, so its 36 scores are really 12 separate ones (8 in target). All 4 misses were too easy, none too hard.

The average improved, but the learned strategy was worse on 30 December. Two days cannot separate learning from differences in the news, so the result is inconclusive.

## Where the player is unlike a person
- **Outside knowledge:** with no news at all it solved 1 to 7 of 8 words (about 3 on average). This weakens every difficulty score.
- One try per clue. A person would revisit a clue.
- It takes in all its full articles at once and does not skim or forget.
- It ranks every open clue in one step.

## Next
Test on more days, and measure difficulty with a player that relies less on outside knowledge.