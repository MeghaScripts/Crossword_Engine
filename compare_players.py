"""Current player against the article-only player on the same puzzles:
    python compare_players.py outputs/final-1.json outputs/final-2.json outputs/final-3.json
"""
import sys

from engine import news, player
from engine.util import ROOT, read_json, setup_logging, write_json


def main(paths: list[str]) -> None:
    if not paths:
        raise SystemExit("Give one or more puzzle files")
    report = []
    for path in paths:
        puzzle = read_json(path)
        articles = news.get_news(puzzle["news_date"])
        row = {"puzzle": puzzle["puzzle_id"], "news_date": puzzle["news_date"]}
        for label, grounded in (("current", False), ("article_only", True)):
            row[label] = {name: player.play(name, puzzle["words"], articles, salt="compare",
                                            grounded=grounded)["words_solved"]
                          for name in player.PERSONAS}
        print(row)
        report.append(row)
    write_json(ROOT / "outputs" / "player_comparison.json", report)


if __name__ == "__main__":
    setup_logging()
    main(sys.argv[1:])
