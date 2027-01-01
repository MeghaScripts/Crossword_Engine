"""Baseline vs learned strategy on unseen days:  python evaluate.py"""
import argparse
import statistics

import llm
from engine import learner, pipeline, player
from engine.util import ROOT, read_json, setup_logging, write_json

DATES = ["2026-12-29", "2026-12-30"]


def run(dates: list[str], repeats: int, out=None, samples: int = 2) -> dict:
    """Both strategies build `samples` puzzles per date; each is played `repeats` times."""
    out = out or ROOT / "outputs"
    final = read_json(out / "final_strategy.json")
    overlap = set(dates) & set(final["round_dates"])
    if overlap:
        raise SystemExit(f"These dates were used for learning: {sorted(overlap)}")
    if final["models"] != {role: llm.model_for(role) for role in llm.DEFAULTS}:
        raise SystemExit("Models differ from the learning run; restore them in .env")
    strategies = {"baseline": read_json(ROOT / "config" / "strategy.json"),
                  "learned": final["strategy"]}
    report: dict = {"dates": dates, "repeats": repeats, "samples_per_date": samples,
                    "learned_from_round": final["from_round"], "results": {}}
    if strategies["baseline"] == strategies["learned"]:
        report["verdict"] = "No change: the best tested strategy was the baseline."
        write_json(out / "comparison_report.json", report)
        (out / "comparison_report.md").write_text(report["verdict"], encoding="utf-8")
        print(report["verdict"])
        return report
    per_date: dict = {}
    for label, strategy in strategies.items():
        runs, puzzles = [], []
        for day in dates:
            losses_today = []
            for sample in range(samples):
                built = pipeline.make_puzzle(day, strategy, f"eval-{label}-{day}-{sample}",
                                             salt=f"sample-{sample}")
                for repeat in range(repeats):
                    puzzle = pipeline.play_all(built, salt=f"eval-{repeat}")
                    runs.append(learner.metrics(puzzle["plays"]))
                    losses_today.append(runs[-1]["loss"])
                    write_json(out / "eval" / f"{label}-{day}-{sample}-{repeat}.json", puzzle)
                blind = [player.play(p, puzzle["words"], [], blind=True)["words_solved"]
                         for p in player.PERSONAS]
                stats = built["stats"]
                proposed = stats["valid_candidates"] + len(stats["rejected"])
                puzzles.append({
                    "date": day, "solved_without_any_news": blind,
                    "creator_models": stats.get("creator_models", []),
                    "candidate_pass_rate": round(stats["valid_candidates"] / proposed, 2),
                    "strategy_fit": stats["strategy_fit"],
                    "topics": [w["topic"] for w in puzzle["words"]]})
            per_date.setdefault(day, {})[label] = statistics.mean(losses_today)
        report["results"][label] = {
            "strategy": strategy,
            "loss_mean": round(statistics.mean(r["loss"] for r in runs), 3),
            "loss_stdev": round(statistics.pstdev(r["loss"] for r in runs), 3),
            "mean_deviation": round(statistics.mean(r["mean_deviation"] for r in runs), 3),
            "mean_solved": {p: round(statistics.mean(r["solved"][p] for r in runs), 2)
                            for p in player.PERSONAS},
            "personas_in_target": f"{sum(r['in_target'] for r in runs)}/{3 * len(runs)}",
            "puzzles": puzzles}
    base, new = report["results"]["baseline"], report["results"]["learned"]
    gains = {d: round(v["baseline"] - v["learned"], 3) for d, v in per_date.items()}
    if all(g > 0 for g in gains.values()):
        verdict = "Learned strategy scored better on every evaluation date."
    elif all(g < 0 for g in gains.values()):
        verdict = "Learned strategy scored worse on every evaluation date."
    else:
        verdict = "Inconclusive: the result differs between dates."
    report.update(loss_gain_by_date=gains, verdict=verdict,
                  caveat=f"Only {len(dates)} dates; this is not a significance test.")
    creators = sorted({m for r in report["results"].values()
                       for p in r["puzzles"] for m in p["creator_models"]})
    if len(creators) > 1:
        report["caveat"] += (f" Puzzles were written by different models ({', '.join(creators)}), "
                             "so a difference may come from the model, not the strategy.")
    write_json(out / "comparison_report.json", report)
    lines = [f"# Baseline vs learned ({', '.join(dates)})", "",
             "| | Baseline | Learned |", "|---|---|---|"]
    for key in ("loss_mean", "loss_stdev", "mean_deviation", "mean_solved", "personas_in_target"):
        lines.append(f"| {key} | {base[key]} | {new[key]} |")
    lines += ["", f"Loss gain by date: {gains}", verdict, report["caveat"]]
    (out / "comparison_report.md").write_text("\n".join(lines), encoding="utf-8")
    print(verdict)
    return report


if __name__ == "__main__":
    setup_logging()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dates", nargs="+", default=DATES)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--samples", type=int, default=2)
    args = parser.parse_args()
    run(args.dates, args.repeats, samples=args.samples)
