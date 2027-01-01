"""One background job at a time, tracked on disk so a page refresh never relaunches it."""
import json
import os
import subprocess
import sys
import time

import psutil

from ui.data_loader import CODE_ROOT, OUT

FOLDER = OUT / "ui"
STATE = FOLDER / "job.json"
EXIT = FOLDER / "exit.json"


def _write(path, data) -> None:
    FOLDER.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, path)


def _read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _process(job: dict):
    """The job's process, or None. Start time guards against a reused PID."""
    try:
        process = psutil.Process(job["pid"])
        if abs(process.create_time() - job["created"]) < 2 \
                and process.status() != psutil.STATUS_ZOMBIE:
            return process
    except (psutil.Error, KeyError):
        pass
    return None


def status() -> dict | None:
    job = _read(STATE)
    if not job:
        return None
    end = _read(EXIT)
    if job.get("stopped"):
        job.update(state="stopped")
    elif end and end.get("run") == job["run"]:
        job.update(state="completed" if end["code"] == 0 else "failed", ended=end["at"])
    elif _process(job):
        job.update(state="running")
    else:
        job.update(state="failed")  # ended without reporting: crashed or killed
    return job


def finish(code: int) -> None:
    """Called by the runner when its script ends."""
    run = os.environ.get("CROSSWORD_RUN")
    if run:
        _write(EXIT, {"run": run, "code": code, "at": time.time()})


def start(kind: str, args: list[str] | None = None, command: list[str] | None = None) -> dict:
    """Start a job; raises RuntimeError if one is already running."""
    FOLDER.mkdir(parents=True, exist_ok=True)
    lock = FOLDER / "start.lock"
    if lock.exists() and time.time() - lock.stat().st_mtime > 30:
        lock.unlink(missing_ok=True)
    try:
        os.close(os.open(lock, os.O_CREAT | os.O_EXCL))
    except FileExistsError:
        raise RuntimeError("Another job is being started") from None
    try:
        current = status()
        if current and current["state"] == "running":
            raise RuntimeError(f"A {current['kind']} job is already running")
        run = f"{kind}-{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 1000}"
        command = command or [sys.executable, "-u", "-m", "ui.runner", kind, *(args or [])]
        output = FOLDER / f"{run}.log"
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        with output.open("w", encoding="utf-8") as sink:
            process = subprocess.Popen(
                command, cwd=CODE_ROOT, stdout=sink, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, creationflags=flags,
                env={**os.environ, "CROSSWORD_RUN": run, "PYTHONIOENCODING": "utf-8"})
        try:
            created = psutil.Process(process.pid).create_time()
        except psutil.Error:
            created = time.time()
        job = {"kind": kind, "run": run, "pid": process.pid, "created": created,
               "started": time.time(), "output": str(output)}
        _write(STATE, job)
        return job
    finally:
        lock.unlink(missing_ok=True)


def stop(timeout: float = 10) -> bool:
    """Terminate the job. True only once the process is confirmed gone."""
    job = _read(STATE)
    process = _process(job) if job else None
    if not process:
        return False
    family = [process, *process.children(recursive=True)]
    for item in family:
        try:
            item.terminate()
        except psutil.Error:
            pass
    _, alive = psutil.wait_procs(family, timeout=timeout)
    for item in alive:
        try:
            item.kill()
        except psutil.Error:
            pass
    _, alive = psutil.wait_procs(alive, timeout=timeout)
    if alive:
        return False
    _write(STATE, {**job, "stopped": True, "ended": time.time()})
    return True
