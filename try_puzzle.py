"""Build one puzzle with no players, to read the clues:  python try_puzzle.py [date]"""
import sys
from collections import Counter

from engine import pipeline
from engine.util import ROOT, read_json, setup_logging

if __name__ == "__main__":
    setup_logging()
    day = sys.argv[1] if len(sys.argv) > 1 else "2026-12-26"
    built = pipeline.make_puzzle(day, read_json(ROOT / "config" / "strategy.json"), "trial")
    print("\nCLUES")
    for word in built["puzzle"]["words"]:
        print(f"{word['answer']:10} {word['clue']}")
    stats = built["stats"]
    print(f"\nKept {stats['valid_candidates']}, rejected {len(stats['rejected'])}, "
          f"batches {stats['batches']}")
    for reason, count in Counter(r["reason"][:60] for r in stats["rejected"]).most_common(8):
        print(f"{count:4}  {reason}")
