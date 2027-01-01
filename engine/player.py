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
Give an empty guess when you have no idea.
Reply as JSON: {{"answers":[{{"id":"...","guess":"..."}}]}}"""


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


def play(persona: str, words: list[dict], articles: list[dict],
         salt: str = "", blind: bool = False) -> dict:
    """Play one puzzle. `blind` hides all news, to measure outside knowledge.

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
    queue: list[tuple[str, str]] = []
    fresh_letters = False
    while len(tried) < len(words) and streak < limit:
        if queue:
            word_id, guess = queue[0]
            if fresh_letters and not _fits(guess, by_id[word_id], known):
                queue = []  # look again with the new letters
        if not queue:
            view = public_view(words, known, tried)
            lines = [f"{v['id']} ({v['length']}) {v['pattern']}: {v['clue']}" for v in view]
            reply = llm.ask_json("PLAYER_MODEL", SYSTEM.format(who=persona.replace("_", " ")),
                                 news_text + "OPEN CLUES\n" + "\n".join(lines),
                                 temperature=0.2, salt=salt, expect="answers")
            open_ids = [v["id"] for v in view]
            for item in reply["answers"]:
                if isinstance(item, dict) and item.get("id") in open_ids:
                    open_ids.remove(item["id"])
                    queue.append((item["id"], "".join(words_in(str(item.get("guess") or "")))))
            queue += [(i, "") for i in open_ids]  # skipped clues have no answer
            fresh_letters = False
        word_id, guess = queue.pop(0)
        tried.add(word_id)
        attempts.append({"word": word_id, "guess": guess})
        word = by_id[word_id]
        if guess == word["answer"]:
            solved, streak, fresh_letters = solved + 1, 0, True
            known.update(zip(_cells(word), word["answer"]))
        else:
            streak += 1
    return {"persona": persona, "attempts": attempts,
            "gave_up": streak >= limit, "words_solved": solved}
