"""The creator proposes words; code decides which ones are allowed."""
import logging
import re
import unicodedata
from collections import Counter

import llm
from engine.util import words_in

log = logging.getLogger("candidates")

SYSTEM = """You write news crossword clues. Use only the numbered articles.
Answers are single English words or well-known names, 3-9 letters, no spaces or hyphens.
Use a person's name only if a general reader would recognise it.
When the answer is part of a person's name, the clue must ask for the "surname" or the
"first name" in those words, and must not contain any other part of that name.
Every clue must read as a clear question or description, even to someone new to the story.
A clue must point to exactly one answer and must not contain it or a form of it.
`evidence` is one sentence or headline copied exactly from that article, containing the answer.
`difficulty` is easy, medium or hard. Prefer fun, concrete answers over dull ones.
Reply as JSON: {"candidates":[{"answer","clue","article","evidence","difficulty"}]}"""

CHECK_SYSTEM = """You review crossword clues against their evidence.
Reject only clues that are ambiguous, misleading or not supported by the evidence.
Also reject a clue for part of a person's name if it does not say "surname" or "first name",
or if it contains another part of that name.
Reply as JSON: {"reject":[{"index","reason"}]}"""


def _squash(text: str) -> str:
    return " ".join(words_in(text))


# capitalised words that can sit beside a name without being part of it
NOT_NAMES = {"THE", "AN", "IN", "ON", "AT", "AS", "BUT", "AND", "FOR", "AFTER", "WHEN",
             "WHILE", "MR", "MRS", "MS", "DR", "SIR", "PRIME", "PRESIDENT", "MINISTER"}


def gives_other_name(answer: str, clue: str, evidence: str) -> bool:
    """True if the clue contains a capitalised word that sits right beside the answer in
    the evidence, such as "Sam" for ALTMAN."""
    plain = unicodedata.normalize("NFKD", evidence).encode("ascii", "ignore").decode()
    tokens = re.findall(r"[A-Za-z]+|[^A-Za-z\s]+", plain)  # punctuation separates names
    clue_words = set(words_in(clue))
    for i, token in enumerate(tokens):
        if token.upper() != answer or not token[0].isupper():
            continue
        for j in (i - 1, i + 1):
            if not 0 <= j < len(tokens):
                continue
            near = tokens[j]
            if (len(near) > 1 and near[0].isupper() and near.upper() not in NOT_NAMES
                    and near.upper() in clue_words):
                return True
    return False


def check(raw: dict, articles: list[dict], day: str, taken: set[str]) -> tuple[dict | None, str]:
    """Return (candidate, "") if valid, otherwise (None, reason)."""
    try:
        answer = str(raw["answer"]).strip().upper()
        clue = str(raw["clue"]).strip()
        evidence = str(raw["evidence"]).strip()
        number = int(raw["article"])
    except (KeyError, TypeError, ValueError):
        return None, "missing or malformed field"
    if not re.fullmatch(r"[A-Z]{3,9}", answer):
        return None, "answer must be 3-9 letters A-Z"
    if answer in taken:
        return None, "duplicate answer"
    if not 0 <= number < len(articles):
        return None, "unknown article"
    article = articles[number]
    if article["published_date"] != day:
        return None, "article is from another date"
    letters = re.sub(r"[^a-z]", "", clue.lower())  # same test as check_puzzle.py
    stem = answer[:5]
    if not clue or answer.lower() in letters or (
            len(answer) >= 5 and any(w.startswith(stem) for w in words_in(clue))):
        return None, "clue gives away the answer"
    full = _squash(article["title"] + " . " + article["body"])
    if not evidence or f" {_squash(evidence)} " not in f" {full} ":
        return None, "evidence not found in article"
    if answer not in words_in(evidence):
        return None, "answer is not a whole word in the evidence"
    if gives_other_name(answer, clue, evidence):
        return None, "clue gives the other part of the name"
    difficulty = raw.get("difficulty")
    return {
        "answer": answer, "clue": clue, "evidence": evidence, "article": number,
        "difficulty": difficulty if difficulty in ("easy", "medium", "hard") else "medium",
        "topic": article["topic"],
        "visibility": "headline" if answer in words_in(article["title"]) else "body",
        "title": article["title"], "url": article["url"], "published_date": day,
    }, ""


def _article_list(articles: list[dict], answer_window: int = 1500) -> str:
    return "\n\n".join(f"[{i}] ({a['topic']}) {a['title']}\n{a['body'][:answer_window]}"
                       for i, a in enumerate(articles))


def propose(articles: list[dict], day: str, strategy: dict, batch: int,
            taken: set[str], salt: str = "") -> tuple[list[dict], list[dict]]:
    """One batch of validated candidates plus the rejection log."""
    prompt = (
        f"News date: {day}. Propose 36 candidates across all topics (batch {batch}).\n"
        f"Include answers that appear in headlines and answers found only in article text.\n"
        f"Preferred answer length: about {strategy['target_length']} letters.\n"
        f"The final 8 words need this topic mix: {strategy['topic_mix']}; "
        f"about {strategy['headline_words']} answers visible in a headline and the rest only "
        f"in article text; difficulty mix: {strategy['difficulty']}. "
        f"Give several options for every group.\n"
        f"Clue rules:\n- " + "\n- ".join(strategy["clue_rules"]) +
        f"\nDo not use these answers: {sorted(taken)}\n\n{_article_list(articles)}")
    reply = llm.ask_json("CREATOR_MODEL", SYSTEM, prompt, temperature=0.7, salt=salt,
                         expect="candidates")
    good: list[dict] = []
    rejected: list[dict] = []
    seen = set(taken)
    for raw in reply["candidates"]:
        if not isinstance(raw, dict):
            continue
        candidate, reason = check(raw, articles, day, seen)
        if candidate:
            good.append(candidate)
            seen.add(candidate["answer"])
        else:
            rejected.append({"answer": str(raw.get("answer")), "reason": reason})
    if good:
        # A second opinion may only remove candidates, never approve a failed one.
        listing = "\n".join(f"{i}. clue: {c['clue']} | answer: {c['answer']} | "
                            f"evidence: {c['evidence']}" for i, c in enumerate(good))
        verdict = llm.ask_json("CREATOR_MODEL", CHECK_SYSTEM, listing, salt=salt,
                               expect="reject")
        bad = {r["index"]: str(r.get("reason", "")) for r in verdict["reject"]
               if isinstance(r, dict) and isinstance(r.get("index"), int)}
        rejected += [{"answer": c["answer"], "reason": f"reviewer: {bad[i]}"}
                     for i, c in enumerate(good) if i in bad]
        good = [c for i, c in enumerate(good) if i not in bad]
    log.info("%s batch %d: %d valid, %d rejected", day, batch, len(good), len(rejected))
    if rejected:
        reasons = Counter(r["reason"][:80] for r in rejected)
        log.info("top rejection reasons: %s", reasons.most_common(3))
    return good, rejected
