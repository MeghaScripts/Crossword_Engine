"""One place for all model calls: Gemini or Ollama, standard library only.

Each role reads "provider:model" from the environment or .env.
Every successful reply is cached on disk, so a stopped run resumes without
repeating calls.
"""
import hashlib
import json
import logging
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parent
DEFAULTS = {
    "CREATOR_MODEL": "gemini:gemini-helium",
    "PLAYER_MODEL": "gemini:gemini-3.1-flash-lite",
    "REFLECTION_MODEL": "gemini:gemini-helium",
}
log = logging.getLogger("llm")
USED: list[tuple[str, str]] = []  # (role, model) behind every reply, cached or new
_SKIP: set[str] = set()           # models out of daily quota or missing, this run


class ModelUnavailable(RuntimeError):
    """This model cannot answer today; another model might."""


def load_env(path: Path = ROOT / ".env") -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and not key.startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def model_for(role: str) -> str:
    load_env()
    return os.environ.get(role) or DEFAULTS[role]


def _post(url: str, body: dict, headers: dict | None = None, tries: int = 5) -> dict:
    request = urllib.request.Request(
        url, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", **(headers or {})})
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(request, timeout=600) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            body_text = error.read().decode(errors="replace")
            if error.code == 404 or (error.code == 429 and re.search(r"per ?day", body_text, re.I)):
                # waiting a few seconds cannot help, so fail at once
                raise ModelUnavailable(f"HTTP {error.code}: {body_text[:500]}") from error
            if error.code not in (429, 500, 502, 503, 504) or attempt == tries - 1:
                raise RuntimeError(f"HTTP {error.code}: {body_text[:500]}") from error
            reason = f"HTTP {error.code}"
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            if attempt == tries - 1:
                raise RuntimeError(f"Cannot reach the model server: {error}") from error
            reason = str(error)
        wait = 15 * (attempt + 1)
        log.warning("%s, retrying in %ss", reason, wait)
        time.sleep(wait)
    raise RuntimeError("no attempts made")


def _gemini(model: str, system: str, prompt: str, temperature: float) -> str:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY is missing (put it in .env)")
    data = _post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        {"systemInstruction": {"parts": [{"text": system}]},
         "contents": [{"role": "user", "parts": [{"text": prompt}]}],
         "generationConfig": {"temperature": temperature,
                              "responseMimeType": "application/json"}},
        {"x-goog-api-key": key})
    try:
        parts = data["candidates"][0]["content"]["parts"]
    except (KeyError, IndexError) as error:
        raise RuntimeError(f"Gemini returned no text: {str(data)[:300]}") from error
    return "".join(p.get("text", "") for p in parts if not p.get("thought"))


def _ollama(model: str, system: str, prompt: str, temperature: float) -> str:
    host = os.environ.get("OLLAMA_HOST_URL", "http://localhost:11434")
    data = _post(f"{host}/api/chat", {
        "model": model,
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": prompt}],
        "stream": False,
        "format": "json",
        "options": {"temperature": temperature,
                    # Grow the context with the prompt so full articles are not cut off.
                    "num_ctx": max(int(os.environ.get("OLLAMA_NUM_CTX", "16384")),
                                   len(system + prompt) // 3 + 2000)},
    })
    return data["message"]["content"]


PROVIDERS: dict[str, Callable[[str, str, str, float], str]] = {
    "gemini": _gemini, "ollama": _ollama}


def ask_json(role: str, system: str, prompt: str, temperature: float = 0.0,
             salt: str = "", tries: int = 3,
             expect: str = "") -> dict:
    """Return the model's reply as a dict. `salt` separates repeated experiments.

    A creator or reflection role may list fallbacks: "gemini:a,gemini:b". The next
    model is used when one fails. The player never changes, so it takes one model.
    """
    chain = [m.strip() for m in model_for(role).split(",") if m.strip()]
    if role == "PLAYER_MODEL" and len(chain) != 1:
        raise ValueError("PLAYER_MODEL takes exactly one model: the player must not change")
    for setting in chain:
        provider, _, model = setting.partition(":")
        if provider not in PROVIDERS or not model:
            raise ValueError(f"{role} must look like gemini:<model> or ollama:<model>")

    def cache_for(setting: str) -> Path:
        key = hashlib.sha256(json.dumps(
            [setting, system, prompt, temperature, salt]).encode()).hexdigest()
        return Path(os.environ.get("CACHE_DIR", ROOT / "data" / "cache")) / f"{key}.json"

    for setting in chain:  # a saved reply from any model in the list costs nothing
        if cache_for(setting).exists():
            USED.append((role, setting))
            return json.loads(cache_for(setting).read_text(encoding="utf-8"))

    failure = RuntimeError(f"No model left for {role} today: {chain}")
    for setting in chain:
        if setting in _SKIP:
            continue
        try:
            reply = _ask(setting, system, prompt, temperature, tries, expect)
        except RuntimeError as error:
            failure = error
            if isinstance(error, ModelUnavailable):
                _SKIP.add(setting)
            if setting != chain[-1]:
                log.warning("%s: %s failed, switching to the next model (%s)",
                            role, setting, str(error).split("\n")[0][:120])
            continue
        cache = cache_for(setting)
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(reply), encoding="utf-8")
        USED.append((role, setting))
        if setting != chain[0]:
            log.info("%s answered by fallback %s", role, setting)
        return reply
    raise failure


def _ask(setting: str, system: str, prompt: str, temperature: float,
         tries: int, expect: str) -> dict:
    provider, _, model = setting.partition(":")  # keeps "qwen3:8b" whole
    for attempt in range(tries):
        text = PROVIDERS[provider](model, system, prompt, temperature)
        try:
            reply = json.loads(text.strip().removeprefix("```json").removesuffix("```"))
            if not isinstance(reply, dict):
                raise ValueError("reply is not a JSON object")
            if expect and not isinstance(reply.get(expect), list):
                raise ValueError(f"reply has no list called {expect}")
        except ValueError:
            log.warning("%s returned invalid JSON (attempt %d)", setting, attempt + 1)
            continue
        return reply
    raise RuntimeError(f"{setting} did not return valid JSON after {tries} tries")


if __name__ == "__main__":
    for name in DEFAULTS:
        print(name, model_for(name),
              ask_json(name, "Reply only in JSON.", 'Return {"ok": true}', salt=str(time.time())))
