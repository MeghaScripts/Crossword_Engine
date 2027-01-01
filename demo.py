"""Show saved results instantly, with no model or news calls:  python demo.py [puzzle.json]"""
import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent / "outputs"


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def describe(change: dict) -> str:
    kind = change.get("param")
    if kind in ("topic_mix", "difficulty"):
        what = f"{kind}: one word from {change.get('from')} to {change.get('to')}"
    elif kind in ("headline_words", "target_length"):
        what = f"{kind}: {change.get('delta'):+}"
    elif kind == "add_rule":
        what = f"new clue rule: {change.get('text')}"
    else:
        what = f"dropped clue rule {change.get('index')}"
    return f"{what}  (why: {change.get('reason', 'not given')})"


def show_rounds() -> None:
    log = OUT / "improvement_log.json"
    if not log.exists():
        print("No improvement log yet. Run: python run_loop.py")
        return
    print("=== LEARNING ROUNDS (target: 5 or 6 of 8) ===")
    for r in load(log):
        s = r["solved"]
        print(f"\nRound {r['round']} ({r['news_date']}): sports {s['sports_fan']}, "
              f"entertainment {s['entertainment_fan']}, "
              f"current affairs {s['current_affairs_fan']} -> {r['strategy_verdict']}")
        label = "changed" if r.get("next_strategy_tested") else "proposed, never tested"
        for change in r["changes"]:
            print(f"  {label}: {describe(change)}")


def show_comparison() -> None:
    report = OUT / "comparison_report.md"
    print("\n=== BASELINE VS LEARNED ===")
    print(report.read_text(encoding="utf-8") if report.exists()
          else "Not run yet. Run: python evaluate.py")


def show_puzzle(path: Path) -> None:
    puzzle = load(path)
    print(f"\n=== PUZZLE {puzzle['puzzle_id']} (news of {puzzle['news_date']}) ===\n")
    for row in puzzle["grid"]:
        print("   " + " ".join("." if c == "#" else c for c in row))
    print()
    for word in puzzle["words"]:
        print(f"{word['id']:>3}  {word['clue']}  = {word['answer']}  [{word['topic']}]")
    answers = {w["id"]: w["answer"] for w in puzzle["words"]}
    for play in puzzle["plays"]:
        print(f"\n{play['persona']}: solved {play['words_solved']} of 8"
              f"{', gave up' if play['gave_up'] else ''}")
        for a in play["attempts"]:
            mark = "right" if a["guess"] == answers[a["word"]] else "miss"
            print(f"  {a['word']:>3} {a['guess'] or '(no answer)':<12} {mark}")


def main() -> None:
    show_rounds()
    show_comparison()
    if len(sys.argv) > 1:
        show_puzzle(Path(sys.argv[1]))
        return
    saved = sorted(OUT.glob("final-[123].json")) or sorted(OUT.glob("puzzles/round-*.json"))
    if saved:
        show_puzzle(saved[-1])


if __name__ == "__main__":
    main()
