# Crossword engine that learns

A creator agent turns one day's news into a 9x9, 8-word crossword. A player agent
solves it as three personas. The creator then changes its strategy using how they played.

## Setup (Windows)
1. Install Python 3.10+. No packages are needed.
2. `copy .env.example .env`, then add your Gemini and Guardian keys.
3. `python llm.py` checks all three models.
4. `python -m unittest -v` runs the offline tests.

## Run
    python run_loop.py      # 5 learning rounds (22-26 Dec)
    python evaluate.py      # baseline vs learned (29-30 Dec, 2 puzzles each, 3 repeats)
    python run_final.py     # final-1..3.json (31 Dec, 1-2 Jan)
    python check_puzzle.py outputs/final-1.json outputs/final-2.json outputs/final-3.json

Every command resumes: news, model replies and finished rounds are saved.
To start a clean experiment, delete `outputs/` and `data/cache/`.
`--dates` overrides the defaults. A date can be used only after it is over.

## How it works
| Step | File | Method |
|---|---|---|
| News | engine/news.py | Guardian API, one date, deduplicated |
| Candidates | engine/candidates.py | LLM proposes, code rejects, LLM reviewer may only reject |
| Grid | engine/grid.py | randomised backtracking searches, best strategy fit |
| Play | engine/player.py | full own-topic articles, one guess per clue, miss limit, crossing letters |
| Learn | engine/learner.py | LLM reflection, at most 3 one-step changes |
| Check | check_puzzle.py | the official checker, unchanged |

From round 2, the new strategy and the best one so far each make 2 puzzles from the same day (18 puzzles in all). The new one is kept only if its loss is lower. The learner sees these past results and changes only the winning strategy.

**Loss** = mean distance of the three scores from 5.5, plus half the worst distance.
A round that scores worse than the best is rolled back: the next change starts from
the best strategy. The final creator is the best strategy that was actually tested.

## Choices
- Grid placement is code, not the LLM, so validity can be checked exactly.
- No agent framework or vector database: neither solves a problem here. The web UI is optional.
- The player ranks all open clues in one call and is re-asked only when new letters matter.
- Topic and headline visibility come from code. Difficulty is the creator's own label.

## Limitations
- The player is an LLM: it knows things a reader of these articles might not.
  `evaluate.py` reports how many words it solves with no news at all.
- It gets one try per clue, and attends to long articles differently from a person.
- "World" news counts as current affairs.
- Evidence checks prove the answer and sentence are in the article, not that the clue is fair.
- Five rounds on five different days are noisy; two evaluation days are a small sample.
- Scores, not clue enjoyment, drive learning.

## Web UI (optional)
    python -m pip install -r requirements.txt
    streamlit run app.py
The UI reads the saved files and can start the three scripts in the background.
The command-line scripts still need only the standard library.

## Show saved results in the terminal
    python demo.py

## Model fallback
CREATOR_MODEL and REFLECTION_MODEL accept a comma-separated list; the next model is used
when one is out of daily quota or keeps failing. The player always uses one model.
Each round records which creator models were used.
