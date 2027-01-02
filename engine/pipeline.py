"""News -> candidates -> grid -> three players -> official format check."""
import logging

import llm

from check_puzzle import check as official_check
from engine import candidates, grid, news, player
from engine.util import ROOT, read_json, write_json

log = logging.getLogger("pipeline")
GOOD_FIT = -4.0  # about two words away from the requested mix
USUAL_BATCHES, MAX_BATCHES = 3, 8  # extra batches only while there is no grid


def make_puzzle(day: str, strategy: dict, puzzle_id: str, salt: str = "") -> dict:
    """Build a puzzle (no plays yet) and keep the details needed for learning."""
    articles = news.get_news(day)
    # A failed build is remembered, so the next run asks the model afresh
    # instead of replaying the same cached candidates.
    marker = ROOT / "data" / "retries" / f"{puzzle_id}-{day}.json"
    retries = read_json(marker) if marker.exists() else 0
    if retries:
        salt = f"{salt}|retry{retries}"
    pool: list[dict] = []
    rejected: list[dict] = []
    placed, fit, batches = None, float("-inf"), 0
    before = len(llm.USED)
    for batch in range(1, MAX_BATCHES + 1):
        batches = batch
        good, bad = candidates.propose(articles, day, strategy, batch,
                                       {c["answer"] for c in pool}, salt)
        pool += good
        rejected += bad
        attempt = grid.build(pool, strategy, seed=batch)
        if attempt and grid.strategy_fit(attempt, strategy) > fit:
            placed, fit = attempt, grid.strategy_fit(attempt, strategy)
        if fit >= GOOD_FIT or (placed and batch >= USUAL_BATCHES):
            break  # good enough; do not spend more calls
    if not placed:
        write_json(marker, retries + 1)
        raise RuntimeError(f"No valid grid for {day} from {len(pool)} candidates; run again")
    rows, words = grid.layout(placed)
    return {
        "puzzle": {"puzzle_id": puzzle_id, "news_date": day, "grid": rows,
                   "words": words, "plays": []},
        "chosen": placed, "articles": articles,
        "stats": {"articles": len(articles), "batches": batches, "valid_candidates": len(pool),
                  "rejected": rejected, "strategy_fit": fit,
                  "creator_models": sorted({m for r, m in llm.USED[before:]
                                            if r == "CREATOR_MODEL"})},
    }


def play_all(built: dict, salt: str = "") -> dict:
    """Run the three personas and validate with the official checker."""
    puzzle = built["puzzle"]
    puzzle["plays"] = [player.play(name, puzzle["words"], built["articles"], salt)
                       for name in player.PERSONAS]
    errors = official_check(puzzle)
    if errors:
        raise RuntimeError(f"{puzzle['puzzle_id']} failed check_puzzle: {errors}")
    log.info("%s solved: %s", puzzle["puzzle_id"],
             {p["persona"]: p["words_solved"] for p in puzzle["plays"]})
    return puzzle
