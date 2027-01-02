"""Checks to run before submitting, with no model calls:  python check_final.py"""
from check_puzzle import check
from engine.candidates import LATE_PERSON, UNSUITABLE, VAGUE
from engine.util import ROOT, read_json, words_in

OUT = ROOT / "outputs"
def main() -> None:
    problems, notes, in_target = [], [], 0
    final = read_json(OUT / "final_strategy.json")
    meta = OUT / "final_meta.json"
    if not meta.exists() or read_json(meta) != final:
        problems.append("final puzzles were not made with the current final strategy")
    for number in (1, 2, 3):
        path = OUT / f"final-{number}.json"
        if not path.exists():
            problems.append(f"{path.name} is missing")
            continue
        puzzle = read_json(path)
        problems += [f"{path.name}: {error}" for error in check(puzzle)]
        in_target += sum(5 <= p["words_solved"] <= 6 for p in puzzle["plays"])
        for w in puzzle["words"]:
            where = f"{path.name} {w['id']} ({w['answer']})"
            if any(p.search(w["clue"]) for p in (VAGUE, UNSUITABLE, LATE_PERSON)):
                notes.append(f"{where}: read again: {w['clue']}")
            notes += [f"{where}: the clue for {o['answer']} gives it away"
                      for o in puzzle["words"]
                      if o is not w and w["answer"] in words_in(o["clue"])]
    if "(fill " in (ROOT / "SUMMARY.md").read_text(encoding="utf-8"):
        problems.append("SUMMARY.md still has placeholders")
    print(f"Scores in the 5-6 target: {in_target} of 9")
    for line in notes:
        print("CHECK", line)
    for line in problems:
        print("PROBLEM", line)
    if not problems:
        print("No blocking problems. Still read every clue against its article.")


if __name__ == "__main__":
    main()
