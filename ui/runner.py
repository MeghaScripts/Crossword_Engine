"""Runs one of the original scripts and logs each stage.

    python -m ui.runner train|evaluate|final [script arguments]

The scripts and the engine are not changed: functions are only wrapped to log
before they are called. Arguments and return values pass straight through.
"""
import functools
import logging
import runpy
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = {"train": "run_loop.py", "evaluate": "evaluate.py", "final": "run_final.py"}
log = logging.getLogger("stage")


def announce(module, name: str, message) -> None:
    original = getattr(module, name)

    @functools.wraps(original)
    def wrapper(*args, **kwargs):
        log.info(message(*args, **kwargs))
        return original(*args, **kwargs)

    setattr(module, name, wrapper)


def install() -> None:
    import llm
    from engine import candidates, grid, learner, news, pipeline, player
    announce(pipeline, "make_puzzle",
             lambda day, strategy, puzzle_id, *a, **k: f"puzzle {puzzle_id} date {day}")
    announce(news, "get_news", lambda day: f"Fetching news for {day}")
    announce(candidates, "propose", lambda *a, **k: "Generating candidates and clues")
    announce(grid, "build", lambda *a, **k: "Creating crossword grid")
    announce(player, "play",
             lambda persona, *a, **k: f"Running {persona.replace('_', ' ')}")
    announce(pipeline, "official_check", lambda *a: "Validating puzzle")
    announce(learner, "reflect",
             lambda *a, **k: "Analysing results and updating strategy")
    announce(llm, "ask_json", lambda role, *a, **k: f"Model request: {role}")


def main() -> int:
    job, extra = sys.argv[1], sys.argv[2:]
    (ROOT / "outputs").mkdir(exist_ok=True)
    handlers = [logging.StreamHandler(sys.stdout),
                logging.FileHandler(ROOT / "outputs" / "run.log", encoding="utf-8")]
    # configured first, so the script's own setup_logging() leaves this in place
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    install()
    sys.argv = [SCRIPTS[job], *extra]
    started = time.time()
    try:
        runpy.run_path(str(ROOT / SCRIPTS[job]), run_name="__main__")
    except SystemExit as stop:
        if stop.code not in (None, 0):
            log.error("SystemExit: %s", stop.code)
            return 1
    except Exception as error:
        log.error("%s: %s", type(error).__name__, error)
        traceback.print_exc()
        return 1
    log.info("%s finished in %.0f seconds", job, time.time() - started)
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    code = main()
    from ui import process_manager
    process_manager.finish(code)
    sys.exit(code)
