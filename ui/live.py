"""The "Live agents" page: follows a run, also one started in a terminal. No model calls."""
import html
import json
import time
from pathlib import Path

import pandas as pd
import streamlit as st

import redesign
from ui import data_loader as data

QUIET_SECONDS = 180  # longer than this without news usually means the run is gone
SCRIPTS = {"run_loop.py": "Training (5 rounds)", "evaluate.py": "Evaluation",
           "run_final.py": "Final puzzles", "try_puzzle.py": "Trial puzzle"}
AGENTS = [("creator", "✍️ Creator", "Reads the news, writes clues, builds the grid"),
          ("player", "🎮 Player", "Solves as 3 different readers"),
          ("learner", "🧠 Learner", "Looks at the scores and changes the strategy")]
BUSY = {"puzzle": "creator", "news": "creator", "writing": "creator", "reviewing": "creator",
        "clues": "creator", "grid": "creator", "built": "player", "solving": "player",
        "solved": "player", "learning": "learner", "learned": "learner"}
PARAMS = {"headline_words": "answers visible in headlines", "target_length": "answer length",
          "topic_mix": "topic mix", "difficulty": "difficulty mix",
          "add_rule": "new clue rule", "drop_rule": "removed clue rule"}


def read_events(path: Path) -> list[dict]:
    events = []
    for line in data.redact(data.read_text(path)).splitlines():
        try:
            events.append(json.loads(line))
        except ValueError:
            continue  # the last line may be half written
    return events


def name_of(persona: str) -> str:
    return data.NAMES.get(persona, persona)


def puzzle_label(puzzle_id: str) -> str:
    parts = puzzle_id.split("-")
    if parts[0] == "round" and len(parts) > 1:
        old = " · best strategy so far, same news" if "best" in parts else ""
        number = parts[-1] if len(parts) > 2 and parts[-1].isdigit() else "1"
        return f"Round {parts[1]} of 5 · puzzle {number}{old}"
    if parts[0] == "final":
        return f"Final puzzle {parts[-1]} of 3"
    if parts[0] == "eval":
        return f"Evaluation · {parts[1]} strategy"
    return puzzle_id


def sentence(event: dict, hide: bool) -> str:
    """One event in plain English."""
    kind = event.get("kind")
    if kind == "start":
        return f"Started: {SCRIPTS.get(event['script'], event['script'])}"
    if kind == "puzzle":
        return f"Creator starts {puzzle_label(event['id'])}, news of {event['day']}"
    if kind == "news":
        return f"Creator has read {event['count']} news articles"
    if kind == "writing":
        return f"Creator is writing clues (batch {event['batch']})"
    if kind == "reviewing":
        return f"A reviewer is solving {event['count']} new clues blind, to check them"
    if kind == "clues":
        return (f"Batch {event['batch']}: {len(event['good'])} clues accepted, "
                f"{len(event['rejected'])} rejected")
    if kind == "grid":
        return ("Grid builder fitted the words together" if event["ok"]
                else "Grid builder needs more words")
    if kind == "built":
        return f"Puzzle is ready with {len(event['words'])} words"
    mode = f" ({event['mode']})" if event.get("mode") else ""
    if kind == "solving":
        return f"{name_of(event['persona'])} is solving{mode}"
    if kind == "solved":
        end = ", then gave up" if event["gave_up"] else ""
        return (f"{name_of(event['persona'])}{mode} solved "
                f"{event['solved']} of {event['total']}{end}")
    if kind == "learning":
        return "Learner is studying the scores"
    if kind == "learned":
        return f"Learner made {len(event.get('changes') or [])} change(s) to the strategy"
    if kind == "warning":
        message = event["message"]
        if "retrying" in message:
            return f"Waiting and trying again: {data.explain(message) or message[:120]}"
        if hide:
            return "A warning was logged (see the terminal)"
        return f"Warning: {data.explain(message) or message[:160]}"
    if kind == "error":
        return f"Run failed: {data.explain(event['message']) or event['message'][:200]}"
    if kind == "stopped":
        return "You stopped the run (Ctrl+C)"
    if kind == "end":
        return "Run finished" if event["ok"] else "Run ended with a problem"
    return str(kind)


def status(events: list[dict], now: float) -> tuple[str, str]:
    """(state, message) for the banner."""
    last = events[-1]
    failure = next((e for e in reversed(events) if e["kind"] in ("error", "stopped")), None)
    if failure:
        return "error", sentence(failure, False)
    if last["kind"] == "end":
        return "done", "The run has finished. If you expected more, check the terminal." if last["ok"] else "The run ended with a problem."
    quiet = now - last["time"]
    if quiet > QUIET_SECONDS:
        return "quiet", (f"No news for {int(quiet // 60)} minutes. Look at your terminal: "
                         "the run may have been closed, or a model is very slow.")
    return "running", "Now: " + sentence(last, False)


def latest(events: list[dict], *kinds: str) -> dict | None:
    return next((e for e in reversed(events) if e["kind"] in kinds), None)


def cards(events: list[dict], running: bool) -> None:
    work = latest(events, *BUSY)
    active = BUSY[work["kind"]] if work and running else None
    for column, (key, title, about) in zip(st.columns(3), AGENTS):
        on = key == active
        border, note = ("#22c55e", "● WORKING NOW") if on else ("#475569", "waiting")
        column.markdown(
            f'<div style="border:2px solid {border};border-radius:12px;padding:14px;'
            f'min-height:130px;opacity:{1 if on else .6}">'
            f'<div style="font-size:1.3rem;font-weight:700">{html.escape(title)}</div>'
            f'<div>{html.escape(about)}</div>'
            f'<div style="color:{border};font-weight:700;margin-top:8px">{note}</div></div>',
            unsafe_allow_html=True)


def creator_section(now: list[dict], hide: bool) -> None:
    batches = [e for e in now if e["kind"] == "clues"]
    built = latest(now, "built")
    st.subheader("✍️ What the Creator made")
    if built:
        words = built["words"]
        left, right = st.columns([1, 2])
        with left:
            known = {}
            if not hide:
                for r, row in enumerate(built["grid"]):
                    for c, letter in enumerate(row):
                        if letter != "#":
                            known[(r, c)] = letter
            redesign.board(built, known)
        table = [{"No.": w["id"], "Clue": w["clue"],
                  **({} if hide else {"Answer": w["answer"]})} for w in words]
        right.dataframe(pd.DataFrame(table), hide_index=True, width="stretch")
    elif batches:
        st.caption("Clues accepted so far. The grid is not built yet.")
        good = [c for batch in batches for c in batch["good"]]
        if good and not hide:
            st.dataframe(pd.DataFrame(good), hide_index=True, width="stretch")
        else:
            st.write(f"{len(good)} clues accepted.")
    else:
        st.info("No clues yet.")
    rejected = [r for batch in batches for r in batch["rejected"]]
    if rejected and not hide:
        with st.expander(f"Rejected clues ({len(rejected)}) and why"):
            st.dataframe(pd.DataFrame(rejected), hide_index=True, width="stretch")


def player_section(now: list[dict], hide: bool) -> None:
    st.subheader("🎮 How the Player is doing")
    games = [e for e in now if e["kind"] == "solved"]
    columns = st.columns(3)
    playing = latest(now, "solving", "solved")
    for column, persona in zip(columns, data.NAMES):
        mine = [g for g in games if g["persona"] == persona]
        with column:
            st.markdown(f"**{name_of(persona)}**")
            if playing and playing["kind"] == "solving" and playing["persona"] == persona:
                st.info("Solving now...")
            if not mine:
                st.caption("Not played yet.")
                continue
            normal = [g for g in mine if not g["mode"]]  # not the evaluation side checks
            game = (normal or mine)[-1]
            mode = f" ({game['mode']})" if game["mode"] else ""
            st.metric(f"Words solved{mode}", f"{game['solved']} of {game['total']}")
            for attempt in game["attempts"]:
                mark = "✅" if attempt["correct"] else "❌"
                guess = "hidden" if hide else (attempt["guess"] or "no idea")
                st.markdown(f"{mark} **{guess}**")
                st.caption(attempt["clue"])
            if game["gave_up"]:
                st.caption("Gave up after too many misses in a row.")


def learner_section(events: list[dict]) -> None:
    st.subheader("🧠 What the Learner last changed")
    result = latest(events, "learned")
    if not result:
        st.info("Nothing yet. The Learner works at the end of each training round.")
        return
    for note in result.get("weaknesses") or result.get("observations") or []:
        st.write(f"- Noticed: {note}")
    changes = result.get("changes") or []
    for change in changes:
        param = change.get("param", "")
        detail = change.get("text") or (f"{change.get('from')} → {change.get('to')}"
                                        if change.get("from") else f"{change.get('delta', 0):+d}")
        st.success(f"**{PARAMS.get(param, param)}**: {detail}\n\n"
                   f"Why: {change.get('reason', '')}")
    if not changes:
        st.write("No change to the strategy this round.")


@st.fragment(run_every="2s")
def follow(path: Path) -> None:
    events = read_events(path)
    if not events:
        st.info("Waiting for a run. Open a second terminal and type: python run_loop.py")
        return
    state, message = status(events, time.time())
    script = events[0].get("script", "")
    {"running": st.info, "done": st.success, "error": st.error,
     "quiet": st.warning}[state](message)
    puzzle = latest(events, "puzzle")
    a, b, c = st.columns(3)
    a.metric("Running", SCRIPTS.get(script, script))
    b.metric("Puzzle", puzzle_label(puzzle["id"]).split(" · ")[0] if puzzle else "-")
    c.metric("News date", puzzle["day"] if puzzle else "-")
    if puzzle:
        st.caption(puzzle_label(puzzle["id"]))
    cards(events, state == "running")
    hide = not st.toggle("Show answers", value=script != "run_final.py",
                         key=f"answers-{script}",
                         help="Keep this off if you want to solve the final puzzles yourself.")
    now = events[events.index(puzzle):] if puzzle else []
    creator_section(now, hide)
    player_section(now, hide)
    learner_section(events)
    st.subheader("📜 Step by step (newest first)")
    lines = [f"`{time.strftime('%H:%M:%S', time.localtime(e['time']))}`  {sentence(e, hide)}"
             for e in reversed(events[-25:])]
    st.markdown("  \n".join(lines))


def page(path: Path) -> None:
    st.title("Live agents")
    st.caption("Updates by itself every 2 seconds. Start a run in a terminal and watch it here. "
               "This page never calls a model, so it uses none of your daily limit.")
    follow(path)
