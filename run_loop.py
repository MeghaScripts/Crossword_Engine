"""Run the 5 learning rounds:  python run_loop.py"""
import argparse
import hashlib

import llm
from engine import learner, pipeline
from engine.util import ROOT, read_json, setup_logging, write_json

DATES = ["2026-12-22", "2026-12-23", "2026-12-24", "2026-12-25", "2026-12-26"]
PUZZLES_PER_ROUND = 2  # one puzzle is too noisy to learn from


def play_round(label: str, day: str, strategy: dict, out):
    """Build and play this round's puzzles; return them as one set of results."""
    scores, rows, answers, stats = [], [], [], []
    for sample in range(PUZZLES_PER_ROUND):
        name = label + (f"-{sample + 1}" if sample else "")
        salt = f"sample-{sample}" if sample else ""
        built = pipeline.make_puzzle(day, strategy, name, salt=salt)
        puzzle = pipeline.play_all(built, salt=salt)
        write_json(out / "puzzles" / f"{name}.json", puzzle)
        scores.append(learner.metrics(puzzle["plays"]))
        rows += [{"puzzle": sample + 1, **row}
                 for row in learner.feedback(puzzle, built["chosen"])]
        answers += [w["answer"] for w in puzzle["words"]]
        stats.append(built["stats"])
    merged = {
        "articles": stats[0]["articles"],
        "batches": sum(s["batches"] for s in stats),
        "valid_candidates": sum(s["valid_candidates"] for s in stats),
        "rejected": [r for s in stats for r in s["rejected"]],
        "strategy_fit": round(sum(s["strategy_fit"] for s in stats) / len(stats), 3),
        "creator_models": sorted({m for s in stats for m in s["creator_models"]}),
    }
    return learner.combine(scores), scores, rows, answers, merged


def run(dates: list[str], out=None) -> list[dict]:
    """Finished rounds are loaded from disk, so rerunning resumes."""
    out = out or ROOT / "outputs"
    if len(set(dates)) != 5:
        raise SystemExit("Give exactly 5 different dates")
    strategy = read_json(ROOT / "config" / "strategy.json")
    models = {role: llm.model_for(role) for role in llm.DEFAULTS}
    best, history = None, []
    for number, day in enumerate(dates, 1):
        path = out / "rounds" / f"round-{number}.json"
        if path.exists():
            record = read_json(path)
            if ("champion_score" not in record
                    or record.get("puzzles_per_round") != PUZZLES_PER_ROUND
                    or record["news_date"] != day or record["models"] != models
                    or record["strategy_before"] != strategy):
                raise SystemExit(f"{path} is from another setup; move the outputs folder first")
        else:
            new = play_round(f"round-{number}", day, strategy, out)
            score, scores, rows, answers, stats = new
            # A/B test: the best strategy so far gets the same day's news.
            old = new
            if best is not None and best["strategy"] != strategy:
                old = play_round(f"round-{number}-best", day, best["strategy"], out)
            accepted = best is None or strategy == best["strategy"] or score["loss"] < old[0]["loss"]
            winner = new if accepted else old
            current = {"round": number, "strategy": strategy, "score": score}
            if best is not None and strategy == best["strategy"]:
                current["round"] = best["round"]
            new_best = current if accepted else {**best, "score": winner[0]}
            failed = [r["strategy_before"] for r in history
                      if r["strategy_verdict"] == "rolled back"]
            if not accepted:
                failed.append(strategy)
            trial = {"score": score, "champion_score": old[0],
                     "strategy_verdict": "kept" if accepted else "rolled back"}
            reflection = learner.reflect(new_best["strategy"], winner[0], winner[2],
                                         history=history + [trial], failed=failed)
            record = {
                "round": number, "news_date": day, "models": models,
                "puzzles_per_round": PUZZLES_PER_ROUND, "puzzle_scores": scores,
                **stats, "answers": answers, "solved": score["solved"],
                "strategy_before": strategy, **trial, **reflection,
                "next_strategy_tested": number < len(dates),
                "best_so_far": new_best,
            }
            write_json(path, record)
        history.append(record)
        strategy, best = record["strategy_after"], record["best_so_far"]
        write_json(out / "improvement_log.json", history)
    # The final creator is the best strategy that was actually tested.
    write_json(out / "final_strategy.json", {
        "strategy": best["strategy"], "from_round": best["round"], "score": best["score"],
        "models": models, "round_dates": dates,
        "note": "round 1 is the unchanged baseline" if best["round"] == 1 else "learned"})
    print(f"Done. Best tested strategy came from round {best['round']}.")
    return history


if __name__ == "__main__":
    setup_logging()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dates", nargs=5, default=DATES)
    run(parser.parse_args().dates)
