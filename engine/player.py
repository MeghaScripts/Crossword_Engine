"""Three personas solving from clues. This module never sends answers to a model."""
import llm
from engine.util import words_in

PERSONAS = {  # name: (topic read in full, consecutive-miss limit)
    "sports_fan": ("sports", 3),
    "entertainment_fan": ("entertainment", 4),
    "current_affairs_fan": ("current_affairs", 6),
}
SYSTEM = """You are solving a news crossword as a {who}. Use only the clues, letter patterns,
headlines and articles given, plus ordinary language knowledge.
In a pattern, _ is an unknown letter. List EVERY open clue once, most confident first.
Give an empty guess when you have no idea. Add "confidence" from 0 to 1 for each guess.
Reply as JSON: {{"answers":[{{"id":"...","guess":"...","confidence":0.5}}]}}"""


def _cells(word: dict) -> list[tuple[int, int]]:
    dr, dc = (0, 1) if word["direction"] == "across" else (1, 0)
    return [(word["row"] + dr * i, word["col"] + dc * i) for i in range(len(word["answer"]))]


def public_view(words: list[dict], known: dict, tried: set[str]) -> list[dict]:
    """What a player may see: id, clue, length and already revealed letters."""
    return [{"id": w["id"], "clue": w["clue"], "length": len(w["answer"]),
             "pattern": "".join(known.get(cell, "_") for cell in _cells(w))}
            for w in words if w["id"] not in tried]


def _fits(guess: str, word: dict, known: dict) -> bool:
    cells = _cells(word)
    return len(guess) == len(cells) and all(known.get(c, g) == g for c, g in zip(cells, guess))


def _supported(guess: str, evidence: str, seen: str) -> bool:
    """The quoted text must really be in what was shown, and must contain the guess."""
    quote = words_in(evidence)
    return guess in quote and f" {' '.join(quote)} " in seen


def play(persona: str, words: list[dict], articles: list[dict],
         salt: str = "", blind: bool = False, grounded: bool = False) -> dict:
    """Play one puzzle. `blind` hides all news, to measure outside knowledge.
    `grounded` is an experiment: a guess counts only if it appears in the text shown.

    The model ranks all open clues in one call. It is asked again only when new
    crossing letters could change a blank or non-fitting guess.
    """
    topic, limit = PERSONAS[persona]
    by_id = {w["id"]: w for w in words}
    known: dict = {}
    tried: set[str] = set()
    attempts, solved, streak = [], 0, 0
    news_text = ""
    if not blind:
        headlines = "\n".join(f"- {a['title']}" for a in articles)
        full = "\n\n".join(f"{a['title']}\n{a['body']}" for a in articles if a["topic"] == topic)
        news_text = f"HEADLINES\n{headlines}\n\nFULL ARTICLES\n{full}\n\n"
    seen = " " + " ".join(words_in(news_text)) + " " if grounded else ""
    system = SYSTEM.format(who=persona.replace("_", " "))
    if grounded:
        system += ("\nAdd to each answer an \"evidence\" field: one sentence or headline copied "
                   "exactly from above that contains your guess. Without one, leave the guess empty.")
    queue: list[tuple[str, str, float | None]] = []
    fresh_letters = False
    while len(tried) < len(words) and streak < limit:
        if queue:
            word_id, guess, _ = queue[0]
            if fresh_letters and not _fits(guess, by_id[word_id], known):
                queue = []  # look again with the new letters
        if not queue:
            view = public_view(words, known, tried)
            lines = [f"{v['id']} ({v['length']}) {v['pattern']}: {v['clue']}" for v in view]
            reply = llm.ask_json("PLAYER_MODEL", system,
                                 news_text + "OPEN CLUES\n" + "\n".join(lines),
                                 temperature=0.2, salt=salt, expect="answers")
            open_ids = [v["id"] for v in view]
            for item in reply["answers"]:
                if isinstance(item, dict) and item.get("id") in open_ids:
                    open_ids.remove(item["id"])
                    guess = "".join(words_in(str(item.get("guess") or "")))
                    if grounded and not _supported(guess, str(item.get("evidence") or ""), seen):
                        guess = ""
                    sure = item.get("confidence")
                    sure = sure if type(sure) in (int, float) and 0 <= sure <= 1 else None
                    queue.append((item["id"], guess, sure))
            queue += [(i, "", None) for i in open_ids]  # skipped clues have no answer
            fresh_letters = False
        word_id, guess, sure = queue.pop(0)
        tried.add(word_id)
        attempt = {"word": word_id, "guess": guess}
        if sure is not None:
            attempt["confidence"] = sure
        attempts.append(attempt)
        word = by_id[word_id]
        if guess == word["answer"]:
            solved, streak, fresh_letters = solved + 1, 0, True
            known.update(zip(_cells(word), word["answer"]))
        else:
            streak += 1
    return {"persona": persona, "attempts": attempts,
            "gave_up": streak >= limit, "words_solved": solved}
