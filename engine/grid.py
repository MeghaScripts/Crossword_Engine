"""Places 8 words on a 9x9 grid by randomised backtracking search."""
import random
from collections import Counter

SIZE, COUNT = 9, 8
STEP = {"across": (0, 1), "down": (1, 0)}


def can_place(cells: dict, word: str, row: int, col: int, direction: str) -> int:
    """Number of crossings if the word fits, else 0. `cells`: (r, c) -> (letter, directions)."""
    dr, dc = STEP[direction]
    end_r, end_c = row + dr * (len(word) - 1), col + dc * (len(word) - 1)
    if row < 0 or col < 0 or end_r >= SIZE or end_c >= SIZE:
        return 0
    if (row - dr, col - dc) in cells or (end_r + dr, end_c + dc) in cells:
        return 0  # would run into another word
    crossings = 0
    for i, letter in enumerate(word):
        r, c = row + dr * i, col + dc * i
        if (r, c) in cells:
            old, directions = cells[(r, c)]
            if old != letter or direction in directions:
                return 0
            crossings += 1
        elif (r + dc, c + dr) in cells or (r - dc, c - dr) in cells:
            return 0  # would touch a neighbouring word side by side
    return crossings if crossings < len(word) else 0


def _place(cells: dict, word: str, row: int, col: int, direction: str) -> None:
    dr, dc = STEP[direction]
    for i, letter in enumerate(word):
        key = (row + dr * i, col + dc * i)
        cells[key] = (letter, cells.get(key, (letter, set()))[1] | {direction})


def strategy_fit(placed: list[dict], strategy: dict) -> float:
    """0 is a perfect match; each word in the wrong topic costs 2."""
    penalty = 0.0
    for field, table, weight in (("topic", strategy["topic_mix"], 1.0),
                                 ("difficulty", strategy["difficulty"], 0.5)):
        got = Counter(p[field] for p in placed)
        penalty += weight * sum(abs(got[k] - table.get(k, 0)) for k in set(got) | set(table))
    headlines = sum(p["visibility"] == "headline" for p in placed)
    penalty += abs(headlines - strategy["headline_words"])
    length = sum(len(p["answer"]) for p in placed) / len(placed)
    return -round(penalty + abs(length - strategy["target_length"]), 3)


def _spots(cells: dict, word: str) -> list[tuple[int, int, str]]:
    """Every position where `word` crosses the words already placed."""
    spots = set()
    for (r, c), (letter, directions) in cells.items():
        for direction in STEP.keys() - directions:
            dr, dc = STEP[direction]
            for i, ch in enumerate(word):
                if ch == letter and can_place(cells, word, r - dr * i, c - dc * i, direction):
                    spots.add((r - dr * i, c - dc * i, direction))
    return sorted(spots)


def _attempt(pool: list[dict], strategy: dict, rng: random.Random,
             budget: int = 120) -> list[dict] | None:
    """Depth-first search with backtracking, giving up after `budget` placements."""
    def extend(cells: dict, placed: list[dict], wanted: dict) -> list[dict] | None:
        nonlocal budget
        if len(placed) == COUNT:
            return placed
        order = [c for c in pool if not any(
            c["answer"] in p["answer"] or p["answer"] in c["answer"] for p in placed)]
        rng.shuffle(order)
        order.sort(key=lambda c: wanted.get(c["topic"], 0) <= 0)  # needed topics first
        tried = 0
        for cand in order:
            word = cand["answer"]
            if placed:
                spots = _spots(cells, word)
            else:  # start across, near the middle
                spots = [(rng.randrange(2, 7), rng.randrange(SIZE - len(word) + 1), "across")]
            if not spots:
                continue
            for row, col, direction in rng.sample(spots, min(2, len(spots))):
                if budget <= 0:
                    return None
                budget -= 1
                grown = dict(cells)
                _place(grown, word, row, col, direction)
                found = extend(
                    grown,
                    placed + [{**cand, "row": row, "col": col, "direction": direction}],
                    {**wanted, cand["topic"]: wanted.get(cand["topic"], 0) - 1})
                if found:
                    return found
            tried += 1
            if tried == 4:  # backtrack instead of trying every word here
                break
        return None

    return extend({}, [], dict(strategy["topic_mix"]))


def build(candidates: list[dict], strategy: dict, seed: int = 1,
          restarts: int = 200) -> list[dict] | None:
    """Best-fitting valid layout over many searches, or None."""
    pool = [c for c in candidates if 3 <= len(c["answer"]) <= SIZE]
    if len(pool) < COUNT:
        return None
    rng = random.Random(seed)
    best, best_fit, stale = None, float("-inf"), 0
    for _ in range(restarts):
        stale += 1
        placed = _attempt(pool, strategy, rng)
        if placed:
            fit = strategy_fit(placed, strategy)
            if fit > best_fit:
                best, best_fit, stale = placed, fit, 0
        if best and (best_fit == 0 or stale >= 25):
            break  # perfect, or no longer improving
    return best


def layout(placed: list[dict]) -> tuple[list[str], list[dict]]:
    """Grid rows and numbered words in the official puzzle format."""
    rows = [["#"] * SIZE for _ in range(SIZE)]
    for p in placed:
        dr, dc = STEP[p["direction"]]
        for i, letter in enumerate(p["answer"]):
            rows[p["row"] + dr * i][p["col"] + dc * i] = letter
    starts = sorted({(p["row"], p["col"]) for p in placed})
    number = {start: n for n, start in enumerate(starts, 1)}
    words = []
    for p in sorted(placed, key=lambda p: (p["row"], p["col"], p["direction"])):
        words.append({
            "id": f"{number[(p['row'], p['col'])]}{p['direction'][0].upper()}",
            "direction": p["direction"], "row": p["row"] + 1, "col": p["col"] + 1,
            "answer": p["answer"], "clue": p["clue"], "topic": p["topic"],
            "source": {k: p[k] for k in ("title", "url", "published_date")}})
    return ["".join(r) for r in rows], words
