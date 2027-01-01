"""Explain every learning step from the saved files, with no model calls:  python report.py"""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent / "outputs"


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def describe(change: dict) -> str:
    kind = change.get("param")
    if kind in ("topic_mix", "difficulty"):
        return f"{kind}: move one word from {change.get('from')} to {change.get('to')}"
    if kind in ("headline_words", "target_length"):
        return f"{kind}: {change.get('delta'):+}"
    if kind == "add_rule":
        return f"add clue rule: {change.get('text')}"
    return f"drop clue rule number {change.get('index', 0) + 1}"


def scores(solved: dict) -> str:
    return ", ".join(f"{name.replace('_fan', '').replace('_', ' ')} {n:g}"
                     for name, n in solved.items())


def build(history: list[dict]) -> str:
    lines = ["# What the creator learned, step by step", ""]
    for number, record in enumerate(history):
        after = history[number + 1] if number + 1 < len(history) else None
        lines += [f"## After round {record['round']} (news of {record['news_date']})", "",
                  f"**Evidence from play:** {scores(record['best_so_far']['score']['solved'])} "
                  "of 8 for the strategy being changed."]
        lines += [f"- {item}" for item in record.get("observations", [])]
        if not record["changes"]:
            lines += ["", "**Decision:** no change.", ""]
            continue
        lines += ["", f"**Decision** (proposed by: {record['change_source']}):"]
        for change in record["changes"]:
            lines += [f"- {describe(change)}",
                      f"  - Why: {change.get('reason', 'not given')}",
                      f"  - Evidence cited: {change.get('evidence', 'not given')}"]
        if after is None:
            lines += ["", "**Result:** never tested.", ""]
            continue
        old, new = after["champion_score"], after["score"]
        verdict = "kept" if after["strategy_verdict"] == "kept" else "rejected"
        lines += ["", f"**Result on the same news ({after['news_date']}):**", "",
                  "| Strategy | Mean solved | Loss (lower is better) |", "|---|---|---|",
                  f"| Old | {scores(old['solved'])} | {old['loss']} |",
                  f"| With changes | {scores(new['solved'])} | {new['loss']} |", "",
                  f"**Changes {verdict}.**", ""]
    return "\n".join(lines) + "\n"


def main() -> None:
    log = OUT / "improvement_log.json"
    history = load(log) if log.exists() else []
    if not history or "champion_score" not in history[0]:
        raise SystemExit("No A/B results yet. Finish: python run_loop.py")
    text = build(history)
    comparison = OUT / "comparison_report.md"
    if comparison.exists():
        text += "\n## Test on unseen days\n\n" + comparison.read_text(encoding="utf-8")
    (OUT / "learning_report.md").write_text(text, encoding="utf-8")
    print(f"Wrote {OUT / 'learning_report.md'} ({len(history)} of 5 rounds)")


if __name__ == "__main__":
    main()
