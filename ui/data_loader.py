"""Read-only access to the project's saved files. Nothing here calls a model."""
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

from check_puzzle import check
from engine.player import PERSONAS

CODE_ROOT = Path(__file__).resolve().parent.parent
ROOT = Path(os.environ.get("CROSSWORD_ROOT") or CODE_ROOT)
OUT = ROOT / "outputs"
NAMES = {"sports_fan": "Sports fan", "entertainment_fan": "Entertainment fan",
         "current_affairs_fan": "Current affairs fan"}
LINE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),\d+ (?:(INFO|WARNING|ERROR|CRITICAL) )?"
                  r"([\w.]+): (.*)$")
EXPLAIN = [
    (r"HTTP 429", "API rate limit (HTTP 429)"),
    (r"HTTP 503", "Service temporarily unavailable (HTTP 503)"),
    (r"invalid JSON|valid JSON", "The model returned invalid JSON"),
    (r"usable articles|Too little|Guardian", "News problem"),
    (r"No valid grid", "Could not build a valid crossword grid"),
    (r"failed check_puzzle", "Puzzle failed validation"),
    (r"API_KEY is missing", "An API key is missing from .env"),
    (r"Cannot reach", "Cannot reach the model server"),
    (r"is not over yet", "That news date is not over yet (dates are judged in UTC)"),
]


def read_json(path: Path):
    """None if the file is missing or half written."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def history() -> list[dict]:
    data = read_json(OUT / "improvement_log.json")
    return data if isinstance(data, list) else []


def final_strategy():
    return read_json(OUT / "final_strategy.json")


def comparison():
    return read_json(OUT / "comparison_report.json")


def puzzle_files(kind: str) -> list[Path]:
    patterns = {"rounds": "puzzles/round-*.json", "eval": "eval/*.json",
                "final": "final-[123].json"}
    return sorted(OUT.glob(patterns[kind]))


def validate(puzzle) -> list[str]:
    try:
        return check(puzzle)
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        return [f"bad format: {error}"]


def totals() -> dict:
    puzzles, built, plays, invalid, checked = 0, set(), 0, 0, 0
    for kind in ("rounds", "eval", "final"):
        for path in puzzle_files(kind):
            data = read_json(path)
            if not data:
                continue
            # evaluation replays one puzzle several times; count it once
            built.add(path.stem.rsplit("-", 1)[0] if kind == "eval" else path.stem)
            plays += len(data.get("plays", []))
            checked += 1
            invalid += bool(validate(data))
    puzzles = len(built)
    return {"puzzles": puzzles, "plays": plays, "checked": checked, "invalid": invalid}


def status_of(score) -> str:
    if score is None:
        return "Not available"
    return "In target" if 5 <= score <= 6 else ("Too hard" if score < 5 else "Too easy")


def redact(text: str) -> str:
    """Never show keys, even if a library error message contains one."""
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            name, sep, value = line.partition("=")
            value = value.strip().strip("\"'")
            if sep and "KEY" in name and len(value) > 6:
                text = text.replace(value, "[hidden]")
    return re.sub(r"(api-key=|AIza)[\w\-]+", r"\1[hidden]", text)


def parse_log(text: str) -> list[dict]:
    rows: list[dict] = []
    for raw in redact(text).splitlines():
        match = LINE.match(raw)
        if match:
            when, level, module, message = match.groups()
        elif raw.strip():
            when, level, module, message = "", None, "output", raw
        else:
            continue
        if not level:
            if re.match(r"(\w+\.)*\w*(Error|Exception|Exit)\b|Traceback", message):
                level = "ERROR"
            elif re.search(r"retrying|invalid JSON", message):
                level = "WARNING"
            else:
                level = "INFO"
        rows.append({"time": when, "level": level, "module": module, "message": message})
    return rows


def explain(message: str) -> str:
    return next((label for pattern, label in EXPLAIN if re.search(pattern, message)), "")


def read_text(path: Path) -> str:
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def outside_activity(minutes: int = 10) -> bool:
    """True if run.log changed recently, for example a run started in a terminal."""
    try:
        return time.time() - (OUT / "run.log").stat().st_mtime < minutes * 60
    except OSError:
        return False


def last_run_time() -> str:
    try:
        stamp = (OUT / "run.log").stat().st_mtime
    except OSError:
        return "Not available"
    return datetime.fromtimestamp(stamp).strftime("%d %b %Y, %H:%M")


def persona_limit(name: str) -> int:
    return PERSONAS[name][1]
