"""Make the 3 submission puzzles:  python run_final.py"""
import argparse

import llm
from engine import pipeline
from engine.util import ROOT, read_json, setup_logging, write_json

# Submitting on 3 January: the last date is the day before.
DATES = ["2026-12-31", "2027-01-01", "2027-01-02"]


def run(dates: list[str], out=None) -> None:
    out = out or ROOT / "outputs"
    final = read_json(out / "final_strategy.json")
    if final["models"] != {role: llm.model_for(role) for role in llm.DEFAULTS}:
        raise SystemExit("Models differ from the learning run; restore them in .env")
    meta = out / "final_meta.json"
    if meta.exists() and read_json(meta) != final:
        raise SystemExit("final-*.json came from another strategy; delete them and final_meta.json")
    write_json(meta, final)
    used = set(final["round_dates"])
    report = out / "comparison_report.json"
    if report.exists():
        used |= set(read_json(report)["dates"])
    if len(set(dates)) != 3 or used & set(dates):
        raise SystemExit("Give 3 different dates that no earlier stage used")
    for number, day in enumerate(dates, 1):
        path = out / f"final-{number}.json"
        if path.exists() and read_json(path)["news_date"] == day:
            continue
        built = pipeline.make_puzzle(day, final["strategy"], f"final-{number}")
        write_json(path, pipeline.play_all(built))
        print("wrote", path)


if __name__ == "__main__":
    setup_logging()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dates", nargs=3, default=DATES)
    run(parser.parse_args().dates)
