"""Solve a puzzle yourself, without seeing the answers:  python solve.py outputs/final-1.json

It only reads the puzzle file. It changes nothing and calls no model.
"""
import json
import sys
from pathlib import Path


def cells(word):
    down = word["direction"] == "down"
    return [(word["row"] - 1 + i * down, word["col"] - 1 + i * (not down))
            for i in range(len(word["answer"]))]


def draw(puzzle, known):
    numbers = {(w["row"] - 1, w["col"] - 1): w["id"][:-1] for w in puzzle["words"]}
    print()
    for r, row in enumerate(puzzle["grid"]):
        line = ""
        for c, ch in enumerate(row):
            if ch == "#":
                line += " .  "
            elif (r, c) in known:
                line += f" {known[r, c]}  "
            else:
                line += f"[{numbers.get((r, c), ''):<1}] "
        print(line)
    print()


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python solve.py outputs/final-1.json")
    puzzle = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    words = {w["id"]: w for w in puzzle["words"]}
    known, solved = {}, set()
    print(f"News date {puzzle['news_date']}. Type an id such as 1D, or q to finish.")
    while len(solved) < len(words):
        draw(puzzle, known)
        for word_id, word in words.items():
            pattern = "".join(known.get(cell, "_") for cell in cells(word))
            mark = "done" if word_id in solved else pattern
            print(f"{word_id:>3} ({len(word['answer'])}) {mark:<10} {word['clue']}")
        choice = input("\nWhich clue? ").strip().upper()
        if choice == "Q":
            break
        if choice not in words or choice in solved:
            print("Pick an unsolved id from the list.")
            continue
        word = words[choice]
        if input("Your answer: ").strip().upper() == word["answer"]:
            solved.add(choice)
            known.update(zip(cells(word), word["answer"]))
            print("Correct!")
        else:
            print("Not correct.")
    print(f"\nYou solved {len(solved)} of {len(words)}.\n\nAnswers and sources, to fact-check:")
    for word_id, word in words.items():
        print(f"{word_id:>3} {word['answer']:<10} {word['clue']}\n      {word['source']['url']}")


if __name__ == "__main__":
    main()
