"""Scores a round and turns play feedback into small, bounded strategy changes."""
import copy
import json
import logging

import llm
from engine.player import PERSONAS

log = logging.getLogger("learner")
TARGET = (5, 6)

SYSTEM = """You improve a crossword creator using only how three players played.
Each persona should solve 5 or 6 of 8 words. Each reads full articles on its own topic
and only headlines otherwise. Propose at most 3 small changes, each backed by the data.
Allowed changes:
 {"param":"topic_mix","from":topic,"to":topic}  (moves one word)
 {"param":"difficulty","from":level,"to":level}  (moves one word)
 {"param":"headline_words","delta":1 or -1}
 {"param":"target_length","delta":1 or -1}
 {"param":"add_rule","text":"a general clue-writing rule, no names from today's news"}
 {"param":"drop_rule","index":0}
Clue rules are how you learn to write better clues. Compare the clues every persona
missed with the clues every persona solved. If a difference in wording explains it,
make one of your changes an add_rule saying what to do, or a drop_rule for a rule
that is causing misses. Quote the clues as evidence.
"past_tests" compares your earlier changes with the old strategy on the same news. Do not repeat
a combination that was rolled back. Each result comes from few puzzles, so treat it
as a hint, not proof.
Every change also needs "reason" and "evidence".
Reply as JSON: {"observations":[],"weaknesses":[],"changes":[],"expected_outcome":""}"""


def metrics(plays: list[dict]) -> dict:
    solved = {p["persona"]: p["words_solved"] for p in plays}
    deviation = [abs(n - 5.5) for n in solved.values()]
    mean, worst = sum(deviation) / len(deviation), max(deviation)
    return {"solved": solved, "mean_deviation": round(mean, 3), "worst_deviation": worst,
            "in_target": sum(TARGET[0] <= n <= TARGET[1] for n in solved.values()),
            # the worst persona counts too, so an average cannot hide it
            "loss": round(mean + 0.5 * worst, 3)}


def combine(scores: list[dict]) -> dict:
    """One score for a round with several puzzles. Errors are averaged per puzzle,
    so a too-easy and a too-hard puzzle cannot cancel out."""
    def mean(values):
        values = list(values)
        return round(sum(values) / len(values), 3)
    return {"solved": {p: mean(s["solved"][p] for s in scores) for p in PERSONAS},
            "mean_deviation": mean(s["mean_deviation"] for s in scores),
            "worst_deviation": mean(s["worst_deviation"] for s in scores),
            # a persona counts only if it was in target on every puzzle
            "in_target": sum(all(TARGET[0] <= s["solved"][p] <= TARGET[1] for s in scores)
                             for p in PERSONAS),
            "loss": mean(s["loss"] for s in scores)}


def feedback(puzzle: dict, chosen: list[dict]) -> list[dict]:
    """Per-word results. Answers are deliberately left out."""
    extra = {c["answer"]: c for c in chosen}
    rows = []
    for word in puzzle["words"]:
        info = extra[word["answer"]]
        results = {}
        for play in puzzle["plays"]:
            for order, attempt in enumerate(play["attempts"], 1):
                if attempt["word"] == word["id"]:
                    right = attempt["guess"] == word["answer"]
                    results[play["persona"]] = {
                        "order": order, "solved": right,
                        "guess": "(correct)" if right else attempt["guess"]}
            results.setdefault(play["persona"], "not attempted")
        rows.append({"clue": word["clue"], "topic": word["topic"],
                     "length": len(word["answer"]), "difficulty": info["difficulty"],
                     "visibility": info["visibility"], "results": results})
    return rows


def analyse(rows: list[dict]) -> dict:
    """Per persona: solved/attempted by topic, visibility and difficulty."""
    report: dict = {}
    for persona in PERSONAS:
        table: dict = {}
        for row in rows:
            result = row["results"][persona]
            if result == "not attempted":
                continue
            for key in (row["topic"], row["visibility"], row["difficulty"]):
                hit, total = table.get(key, (0, 0))
                table[key] = (hit + result["solved"], total + 1)
        report[persona] = {k: f"{h}/{n}" for k, (h, n) in table.items()}
    return report


def rule_changes(score: dict) -> list[dict]:
    """Fallback when the model proposes nothing usable."""
    changes = []
    low = [p for p, n in score["solved"].items() if n < TARGET[0]]
    high = [p for p, n in score["solved"].items() if n > TARGET[1]]
    if len(low) >= 2:
        changes.append({"param": "headline_words", "delta": 1,
                        "reason": "most personas found it too hard", "evidence": str(low)})
    elif len(high) >= 2:
        changes.append({"param": "headline_words", "delta": -1,
                        "reason": "most personas found it too easy", "evidence": str(high)})
    elif low:
        topic = PERSONAS[low[0]][0]
        donor = PERSONAS[high[0]][0] if high else "other"
        changes.append({"param": "topic_mix", "from": donor, "to": topic,
                        "reason": f"{low[0]} is below target", "evidence": str(score["solved"])})
    elif high:
        changes.append({"param": "topic_mix", "from": PERSONAS[high[0]][0], "to": "other",
                        "reason": f"{high[0]} is above target", "evidence": str(score["solved"])})
    return changes


def apply(strategy: dict, changes: list) -> tuple[dict, list[dict]]:
    """Apply valid changes, one per parameter, each by one step."""
    new, applied, seen = copy.deepcopy(strategy), [], set()
    for change in changes if isinstance(changes, list) else []:
        if len(applied) == 3 or not isinstance(change, dict):
            continue
        param = change.get("param")
        if not isinstance(param, str) or param in seen:
            continue
        # no edit without a stated reason and evidence, so every decision can be traced
        if any(not str(change.get(k) or "").strip() for k in ("reason", "evidence")):
            continue
        if param in ("topic_mix", "difficulty"):
            table, src, dst = new[param], change.get("from"), change.get("to")
            if (not isinstance(src, str) or not isinstance(dst, str) or src not in table
                    or dst not in table or src == dst or table[src] < 1):
                continue
            table[src] -= 1
            table[dst] += 1
        elif param in ("headline_words", "target_length"):
            low, high = (0, 8) if param == "headline_words" else (4, 7)
            delta = change.get("delta")
            if delta not in (1, -1) or not low <= new[param] + delta <= high:
                continue
            new[param] += delta
        elif param == "add_rule":
            text = str(change.get("text", "")).strip()[:160]
            if not text or text in new["clue_rules"]:
                continue
            new["clue_rules"] = (new["clue_rules"] + [text])[-6:]
        elif param == "drop_rule":
            i = change.get("index")
            if type(i) is not int or not 0 <= i < len(new["clue_rules"]):
                continue
            del new["clue_rules"][i]
        else:
            continue
        seen.add(param)
        applied.append(change)
    return new, applied


def past_tests(history: list[dict]) -> list[dict]:
    """How each set of changes did against the best strategy on the same day's news."""
    return [{"changes": [{k: v for k, v in c.items() if k not in ("reason", "evidence")}
                         for c in before["changes"]],
             "loss_old_strategy": after["champion_score"]["loss"],
             "loss_with_changes": after["score"]["loss"], "verdict": after["strategy_verdict"]}
            for before, after in zip(history, history[1:]) if before["changes"]]


def reflect(strategy: dict, score: dict, rows: list[dict],
            history: list[dict] = (), failed: list[dict] = ()) -> dict:
    """Propose changes to `strategy`. The score and rows must come from that same
    strategy, so the model never edits one strategy while looking at another."""
    analysis = analyse(rows)
    if score["in_target"] == 3:
        # Nothing to fix: changing a working strategy only adds noise, and costs a call.
        return {"observations": ["all three personas were in the 5-6 target"],
                "weaknesses": [], "expected_outcome": "stay in target", "analysis": analysis,
                "changes": [], "change_source": "none",
                "strategy_after": copy.deepcopy(strategy)}
    prompt = json.dumps({
        "strategy_to_change": strategy, "its_score": score, "per_word": rows,
        "per_persona": analysis, "past_tests": past_tests(list(history))}, indent=1)
    reply = llm.ask_json("REFLECTION_MODEL", SYSTEM, prompt, temperature=0.2,
                         expect="changes")

    def untried(changes):
        """Apply changes, dropping the last ones while the result already failed."""
        new, applied = apply(strategy, changes)
        while applied and new in failed:
            new, applied = apply(strategy, applied[:-1])
        return new, applied

    new, applied = untried(reply.get("changes"))
    source = "model"
    if not applied:
        new, applied = untried(rule_changes(score))
        source = "rules"
    log.info("reflection: %d change(s) from %s", len(applied), source)
    return {"analysis": analysis, "observations": reply.get("observations", []),
            "weaknesses": reply.get("weaknesses", []),
            "expected_outcome": reply.get("expected_outcome", ""),
            "changes": applied, "change_source": source, "strategy_after": new}
