# News crossword engine: one-page summary

## Key choices
- **Creator:** Gemini 3.5 flash-lite (3.1 as fallback) proposes clues. Code rejects answers not found in the quoted article sentence, wrong lengths, giveaways and clues about death or harm. A second model pass solves each clue blind. Code builds the grid.
- **Player:** Gemini 3.1 flash-lite, unchanged in every round, with no memory. It reads its own topic's articles in full and only headlines for the rest.
- **Learning:** 5 rounds on 5 dates, 2 puzzles each. A changed strategy is played against the best earlier one on the same day's news and kept only if it scores better.
- **Score:** "loss" is the distance from the 5-6 words target (average across readers, plus half the worst). Lower is better.

## What I rejected
- Keeping a change just because the model suggested it.
- Judging a round on one puzzle, which is too noisy.
- Editing puzzles by hand.

## What the creator learned
The strategy from round 4 was best: 3 answers visible in headlines instead of 4, and one current affairs word moved to "other". Round 5 tried 2 headline answers, scored worse (3.42 against 2.33) and was rolled back. The learner changed only these numbers, never the clue wording rules.

## Did it improve?
**No measurable improvement.** On 4 dates not used for learning (8 puzzles each):

| | Starting | Learned |
|---|---|---|
| Loss (lower is better) | 2.73 | 3.00 |
| Average words solved | 7.1 | 7.0 |
| Reader scores in the 5-6 target | 3 of 24 | 3 of 24 |

The learned strategy did better on 2 dates and worse on 2. Most puzzles were too easy.

## Final puzzles (sports, entertainment, current affairs)
| Puzzle | News date | Words solved |
|---|---|---|
| 1 | 21 Dec 2026 | 8, 8, 8 |
| 2 | 31 Dec 2026 | 7, 7, 6 |
| 3 | 1 Jan 2027 | 6, 6, 6 |

I ran puzzle 3 again, once, with the same code, strategy and date, because the first version had two wrong clues (MUSTER was called the second word of *Muster Dogs*, and TAYLOR was called a surname). It had scored 4, 5, 6 and is kept as `outputs/final-3-rejected.json`.

## Where the player is unlike a real person
- It ignores basic crossword habits: it offered MINGS for a 6-letter slot, and all three readers answered NUCLEAR to a clue that already says "nuclear".
- It brings wide outside knowledge, so old trivia (Grease, Morph) is solved by every reader.
- It ranks all open clues at once and never gets bored or stuck the way a person does.

## Limitations
- I added clue quality rules by hand before the rounds began.
- The reviewer model sometimes answered "true" instead of solving, which threw away whole batches of clues.
- World news counts as current affairs.
- Puzzle 1 uses a date before the training dates, and leans on general knowledge.
- Some final clues are weak: STATION is too vague, the SHEPHARD clue is odd, and the RICE headline gives its answer away.
- The automatic checks did not catch the two wrong clues; I found them by checking.
- No independent person did a scored test of the final puzzles.