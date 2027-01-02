"""Small shared helpers."""
import json
import logging
import os
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, data) -> None:
    """Write through a temporary file, so a stopped run leaves no half file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def words_in(text: str) -> list[str]:
    """Upper-case A-Z words, with accents removed (Beyonce matches its accented form)."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.findall(r"[A-Z]+", plain.upper())


def setup_logging() -> None:
    (ROOT / "outputs").mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(name)s: %(message)s",
        handlers=[logging.StreamHandler(),
                  logging.FileHandler(ROOT / "outputs" / "run.log", encoding="utf-8")])
    from engine import activity  # here, because activity imports modules that import util
    activity.install()
