"""Writes what each agent is doing to outputs/activity.jsonl, for the "Live agents" page.

It only watches. Every function gets the same arguments and returns the same value,
so prompts, cached replies and results do not change. A problem while recording
is ignored, so it can never stop a run.
"""
import atexit
import functools
import json
import logging
import sys
import time
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "outputs" / "activity.jsonl"
_state = {"installed": False, "failed": False}


def emit(kind: str, **details) -> None:
    try:
        line = json.dumps({"time": time.time(), "kind": kind, **details}, default=str)
        with open(PATH, "a", encoding="utf-8") as file:
            file.write(line + "\n")
    except Exception:  # recording must never break the run
        pass


def _record(build, *args) -> None:
    if build is None:
        return
    try:
        kind, details = build(*args)
    except Exception:
        return
    emit(kind, **details)


def watch(module, name: str, before=None, after=None) -> None:
    """Report a function call. `before` gets its arguments, `after` gets the result too."""
    original = getattr(module, name)

    @functools.wraps(original)
    def wrapper(*args, **kwargs):
        _record(before, args, kwargs)
        try:
            result = original(*args, **kwargs)
        except BaseException as error:
            if not _state["failed"]:  # report once, where it happened
                _state["failed"] = True
                emit("stopped" if isinstance(error, KeyboardInterrupt) else "error",
                     message=f"{type(error).__name__}: {error}"[:400])
            raise
        _record(after, args, kwargs, result)
        return result

    setattr(module, name, wrapper)


class _Warnings(logging.Handler):
    """Retries and model switches, so a waiting run does not look frozen."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            emit("warning", message=record.getMessage()[:400])
        except Exception:
            pass


# ---------- what to say about each step ----------
def _puzzle_start(args, kwargs):
    return "puzzle", {"day": args[0], "id": args[2]}


def _news(args, kwargs, articles):
    return "news", {"count": len(articles), "titles": [a["title"] for a in articles]}


def _writing(args, kwargs):
    return "writing", {"batch": args[3]}


def _reviewing(args, kwargs):
    return "reviewing", {"count": len(args[0])}


def _clues(args, kwargs, result):
    good, rejected = result
    return "clues", {
        "batch": args[3],
        "good": [{k: c.get(k) for k in ("answer", "clue", "topic")} for c in good],
        "rejected": [{k: r.get(k) for k in ("answer", "reason")} for r in rejected]}


def _grid(args, kwargs, placed):
    return "grid", {"ok": bool(placed)}


def _built(args, kwargs, built):
    puzzle = built["puzzle"]
    return "built", {"id": puzzle["puzzle_id"], "grid": puzzle["grid"],
                     "words": [{k: w.get(k) for k in ("id", "answer", "clue", "row", "col", "direction")}
                               for w in puzzle["words"]]}


def _mode(args, kwargs):
    if kwargs.get("blind"):
        return "without any news"
    if kwargs.get("grounded"):
        return "articles only"
    return ""


def _solving(args, kwargs):
    return "solving", {"persona": args[0], "mode": _mode(args, kwargs)}


def _solved(args, kwargs, result):
    words = {w["id"]: w for w in args[1]}
    return "solved", {
        "persona": args[0], "mode": _mode(args, kwargs),
        "solved": result["words_solved"], "total": len(words), "gave_up": result["gave_up"],
        "attempts": [{"clue": words[a["word"]]["clue"], "answer": words[a["word"]]["answer"],
                      "guess": a["guess"], "correct": a["guess"] == words[a["word"]]["answer"]}
                     for a in result["attempts"]]}


def _learning(args, kwargs):
    return "learning", {"solved": args[1]["solved"]}


def _learned(args, kwargs, result):
    return "learned", {k: result.get(k) for k in
                       ("observations", "weaknesses", "changes", "change_source")}


def install() -> None:
    if _state["installed"]:
        return
    _state.update(installed=True, failed=False)
    from engine import candidates, grid, learner, news, pipeline, player
    try:
        PATH.parent.mkdir(exist_ok=True)
        PATH.write_text("", encoding="utf-8")  # each run starts a fresh record
    except OSError:
        return
    emit("start", script=Path(sys.argv[0]).name)
    watch(pipeline, "make_puzzle", before=_puzzle_start, after=_built)
    watch(news, "get_news", after=_news)
    watch(candidates, "propose", before=_writing, after=_clues)
    watch(candidates, "review", before=_reviewing)
    watch(grid, "build", after=_grid)
    watch(player, "play", before=_solving, after=_solved)
    watch(learner, "reflect", before=_learning, after=_learned)
    handler = _Warnings(level=logging.WARNING)
    logging.getLogger().addHandler(handler)
    atexit.register(lambda: emit("end", ok=not _state["failed"]))
