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
A stranger must be able to tell exactly what is asked:
- Name the show, film, team, competition or event. Never write only "the series" or "the drama".
- Only one answer may fit. Never ask for "one of" two or more people or things.
- If the answer is part of a longer name, say which part, such as "first word of the club's name".
- Use people who matter to the story, not letter writers or members of the public.
- Do not build a clue around death, injury, violence, abuse or allegations.
- State a cause ("led to", "because") only if the article itself says it.
- Do not mix up an actor with the character they play.
- Never name a reader or commenter in a clue, and never write "the article".
- Write plain English that makes sense on its own.
Make solving enjoyable:
- Lead with the most surprising or vivid detail in the story, in under 25 words.
- Write your own wording; do not copy the headline.
- At most a third of your candidates may be people's names. Favour things, places, animals,
  food, objects and ideas.
By topic:
- Sports: name the competition, club or sport and what happened. Favour memorable moments,
  venues, horses, nicknames and records over officials.
- Entertainment: name the show, film, song or event. Favour titles, characters, places,
  objects and plot or behind-the-scenes surprises over cast surnames. Never describe someone
  only by a relationship, such as "the friend" or "the co-star".
- Current affairs: favour surprising turns in business, technology, politics and daily life.
  Use war, attacks, crime and job losses only when nothing else in the article works.
- Other: favour curious science, nature, food and lifestyle details.
Never use slang or a word with a crude second meaning as an answer.
Difficulty: easy = the answer is in a headline or stated plainly; medium = needs one detail
from the article; hard = needs two pieces of information from the article put together.
Reply as JSON: {"candidates":[{"answer","clue","article","evidence","difficulty"}]}"""

CHECK_SYSTEM = """You review crossword clues by testing them before publication.
For each numbered clue you get the clue, the answer's length and its article. You are not
told the answer. First solve the clue yourself from the article, then judge the clue.
Give true or false for each of these, and false whenever you are unsure:
supported: every fact in the clue is in the article, including any cause and effect, and an
actor is not confused with a character.
one_answer: only one answer of that length fits.
context: a stranger knows what is asked, because the show, film, team or event is named.
An unnamed relationship, such as "the long-time friend", is not context.
familiar: a general reader could know the answer. A reader, letter writer, member of the
public, little-known expert, or an official most readers could not name is not familiar.
fun: plain, sensible wording, no crude or rude meaning, and not about death, injury, violence, abuse or allegations.
Also give "interest": 3 = surprising or delightful, 2 = fairly interesting, 1 = a dry fact.
Reply as JSON: {"reviews":[{"index","your_answer","supported","one_answer","context",
"familiar","fun","interest","reason"}]}"""
QUALITIES = ("supported", "one_answer", "context", "familiar", "fun")


def _squash(text: str) -> str:
    return " ".join(words_in(text))


# capitalised words that can sit beside a name without being part of it
NOT_NAMES = {"THE", "AN", "IN", "ON", "AT", "AS", "BUT", "AND", "FOR", "AFTER", "WHEN",
             "WHILE", "MR", "MRS", "MS", "DR", "SIR", "PRIME", "PRESIDENT", "MINISTER"}


VAGUE = re.compile(r"\b(the (series|drama|show|film)|senior [\w ]{0,20}figure|famous person|(the|this) ([\w-]+ ){0,3}article|mentioned in)\b", re.I)
PART_LABEL = re.compile(r"\b(surname|first name|(first|second|last) word|nickname)\b", re.I)


def in_longer_name(answer: str, evidence: str) -> bool:
    """True if a capitalised word sits right beside the answer, as in "Real Madrid"."""
    plain = unicodedata.normalize("NFKD", evidence).encode("ascii", "ignore").decode()
    tokens = re.findall(r"[A-Za-z]+|[^A-Za-z\s]+", plain)
    starters = NOT_NAMES | {"THIS", "THAT", "HIS", "HER", "ITS", "NOW", "NEW", "FORMER", "SO"}
    return any(
        token.upper() == answer and token[0].isupper() and any(
            0 <= j < len(tokens) and len(tokens[j]) > 1 and tokens[j][0].isupper()
            and tokens[j].upper() not in starters for j in (i - 1, i + 1))
        for i, token in enumerate(tokens))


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


UNSUITABLE = re.compile(
    r"\b(die[ds]?|dying|deaths?|dead|deadly|fatal(ly)?|kill(s|ed|ing|ings)?|suicide|murder(s|ed)?|"
    r"abuse[ds]?|assault(s|ed)?|injur(y|ies|ed)|allegations?|vomit(s|ed|ing)?)\b", re.I)
LATE_PERSON = re.compile(r"\b[Tt]he late (?!(Friday|Saturday|Sunday|Monday|Tuesday|Wednesday|"
                         r"Thursday)\b)[A-Z]")
LETTERS = re.compile(r"\|[^|]*\bletters?\s*$", re.I)
SEVERAL_ANSWERS = re.compile(r"\bone of (the )?(two|three|several)\b", re.I)


def copies_headline(clue: str, title: str) -> bool:
    """True if six words in a row are lifted from the headline."""
    words, headline = words_in(clue), f" {_squash(title)} "
    return any(f" {' '.join(words[i:i + 6])} " in headline for i in range(len(words) - 5))


def article_number(value, articles: list[dict]) -> int:
    """Models write the article as 3, "[3]", the whole "[3] (sports) Title" line, or the title."""
    match = re.match(r"\s*\[?\s*(\d+)\b", str(value))
    if match:
        return int(match[1])
    named = _squash(str(value))
    for i, article in enumerate(articles):
        if named and _squash(article["title"]) == named:
            return i
    raise ValueError(value)


def sentence_with(answer: str, article: dict) -> str:
    """The first sentence or headline of the article that has the answer as a whole word."""
    for sentence in [article["title"], *re.split(r"(?<=[.!?])\s+|\n+", article["body"])]:
        if len(sentence) <= 400 and answer in words_in(sentence):
            return sentence.strip()
    return ""


def check(raw: dict, articles: list[dict], day: str, taken: set[str]) -> tuple[dict | None, str]:
    """Return (candidate, "") if valid, otherwise (None, reason)."""
    try:
        answer = str(raw["answer"]).strip().upper()
        clue = str(raw["clue"]).strip()
        evidence = str(raw["evidence"]).strip()
        number = article_number(raw["article"], articles)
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
    if LETTERS.search(article["title"]):
        return None, "article is a reader's letter"
    if UNSUITABLE.search(clue) or LATE_PERSON.search(clue):
        return None, "clue is about death or harm"
    if SEVERAL_ANSWERS.search(clue):
        return None, "clue allows more than one answer"
    letters = re.sub(r"[^a-z]", "", clue.lower())  # same test as check_puzzle.py
    stem = answer[:5]
    if not clue or answer.lower() in letters or (
            len(answer) >= 5 and any(w.startswith(stem) for w in words_in(clue))):
        return None, "clue gives away the answer"
    full = _squash(article["title"] + " . " + article["body"])
    # Models often misquote. Code then takes a real sentence from the cited article;
    # the reviewer still has to find the clue supported.
    if f" {_squash(evidence)} " not in f" {full} " or answer not in words_in(evidence):
        evidence = sentence_with(answer, article) or evidence
    if not evidence or f" {_squash(evidence)} " not in f" {full} ":
        return None, "evidence not found in article"
    if answer not in words_in(evidence):
        return None, "answer is not a whole word in the evidence"
    if gives_other_name(answer, clue, evidence):
        return None, "clue gives the other part of the name"
    if copies_headline(clue, article["title"]):
        return None, "clue copies the headline"
    if VAGUE.search(clue):
        return None, "clue is too vague"
    if in_longer_name(answer, evidence) and not PART_LABEL.search(clue):
        return None, "clue does not say which part of the name"
    in_headline = answer in words_in(article["title"])
    difficulty = "easy" if in_headline else raw.get("difficulty")
    return {
        "answer": answer, "clue": clue, "evidence": evidence, "article": number,
        "difficulty": difficulty if difficulty in ("easy", "medium", "hard") else "medium",
        "topic": article["topic"],
        "mentions": sum(answer in words_in(a["title"] + " " + a["body"]) for a in articles),
        "visibility": "headline" if in_headline else "body",
        "title": article["title"], "url": article["url"], "published_date": day,
    }, ""


def _article_list(articles: list[dict], answer_window: int = 1500) -> str:
    return "\n\n".join(f"[{i}] ({a['topic']}) {a['title']}\n{a['body'][:answer_window]}"
                       for i, a in enumerate(articles))


def _excerpt(article: dict, evidences: list[str]) -> str:
    """The opening of the article, plus the text around any evidence further down."""
    body = article["body"]
    parts = [body[:1500]]
    for evidence in evidences:
        at = body.find(evidence)
        if at + len(evidence) > 1500:
            parts.append(body[max(0, at - 300):at + len(evidence) + 300])
        elif at < 0:
            parts.append(evidence)
    return "\n...\n".join(parts)


def review(good: list[dict], articles: list[dict], salt: str) -> dict[int, str]:
    """Test each clue blind. Returns {position: reason} for the clues to drop."""
    used = "\n\n".join(
        f"ARTICLE {n}: {articles[n]['title']}\n"
        + _excerpt(articles[n], [c["evidence"] for c in good if c["article"] == n])
        for n in sorted({c["article"] for c in good}))
    listing = "\n".join(f"{i}. article {c['article']} | {len(c['answer'])} letters | {c['clue']}"
                        for i, c in enumerate(good))
    reply = llm.ask_json("CREATOR_MODEL", CHECK_SYSTEM, f"{used}\n\nCLUES\n{listing}",
                         salt=salt, expect="reviews")
    reviews = [r for r in reply["reviews"] if isinstance(r, dict)]
    # models sometimes send the index as "3", or leave it out of a complete list
    verdicts = {int(r["index"]): r for r in reviews
                if str(r.get("index", "")).strip().isdigit()}
    if not verdicts and len(reviews) == len(good):
        verdicts = dict(enumerate(reviews))
    if not any(i in verdicts for i in range(len(good))):
        log.warning("unreadable review from model: %s", str(reply["reviews"])[:300])
    bad: dict[int, str] = {}
    for i, c in enumerate(good):
        verdict = verdicts.get(i)
        interest = (verdict or {}).get("interest")
        c["interest"] = interest if interest in (1, 2, 3) else 2
        if verdict is None:
            bad[i] = "no verdict"
            continue
        failed = [q for q in QUALITIES if verdict.get(q) is not True]
        solved = str(verdict.get("your_answer", ""))
        if failed:
            bad[i] = f"not {', '.join(failed)}: {verdict.get('reason', '')}"
        elif c["answer"] not in words_in(solved):
            bad[i] = f"solved blind as {solved or 'nothing'}, so unclear or wrong"
    return bad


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
            if reason.startswith("missing") and not rejected:
                log.warning("unreadable candidate from model: %s", str(raw)[:200])
            rejected.append({"answer": str(raw.get("answer")), "reason": reason})
    if good:
        # A second opinion may only remove candidates, never approve a failed one.
        bad = review(good, articles, salt)
        rejected += [{"answer": c["answer"], "reason": f"reviewer: {bad[i]}"}
                     for i, c in enumerate(good) if i in bad]
        good = [c for i, c in enumerate(good) if i not in bad]
    log.info("%s batch %d: %d valid, %d rejected", day, batch, len(good), len(rejected))
    if rejected:
        reasons = Counter(r["reason"][:80] for r in rejected)
        log.info("top rejection reasons: %s", reasons.most_common(3))
    return good, rejected
