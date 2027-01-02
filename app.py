"""Web UI for the crossword engine:  streamlit run app.py"""
import json
import os
import time
from datetime import date, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import llm
import redesign
import report
from ui import data_loader as data
from ui import live as live_view
from ui import process_manager as jobs
from redesign import overview, watch
from ui.components import card, crossword, pill
from ui.styles import ACCENT, COLOURS, CSS

st.set_page_config(page_title="Crossword Engine", page_icon="🧩", layout="wide")
st.markdown(CSS, unsafe_allow_html=True)
redesign.theme()  # after CSS so the new look wins
NAMES = data.NAMES
NA = "Not available"
EDGE = {"train": "five-round training", "evaluate": "evaluation", "final": "final puzzles"}


def job_state() -> tuple[dict | None, str]:
    job = jobs.status()
    return job, job["state"] if job else "idle"


def elapsed(job: dict) -> str:
    end = job.get("ended") or (time.time() if job["state"] == "running" else None)
    return str(timedelta(seconds=int(end - job["started"]))) if end else NA


# ---------- live monitor ----------
@st.fragment(run_every="3s")
def monitor() -> None:
    job, state = job_state()
    st.markdown(f"**Status** {pill(state)}", unsafe_allow_html=True)
    if not job:
        st.info("No job has been started from this page yet.")
        return
    rows = data.parse_log(data.read_text(job["output"]))
    stages = [r["message"] for r in rows if r["module"] == "stage"]
    current = next((m for m in reversed(stages) if not m.startswith(("Model", "puzzle "))), NA)
    puzzle = next((m.split() for m in reversed(stages) if m.startswith("puzzle ")), None)
    request = next((m.split(": ")[1] for m in reversed(stages) if m.startswith("Model")), NA)
    a, b, c, d = st.columns(4)
    card(a, "Job", EDGE.get(job["kind"], job["kind"]).capitalize())
    card(b, "Elapsed", elapsed(job))
    if job["kind"] == "train":
        done = len(data.history())
        card(c, "Rounds completed", f"{done} of 5")
        st.progress(min(done, 5) / 5)
    else:
        card(c, "Puzzle", puzzle[1] if puzzle else NA)
    card(d, "News date", puzzle[-1] if puzzle else NA)
    st.write(f"**Current operation:** {current if state == 'running' else state}")
    st.write(f"**Latest model request:** {request}")
    good = next((r for r in reversed(rows) if r["level"] == "INFO" and r["module"] != "stage"), None)
    st.write(f"**Last successful step:** {good['message'] if good else NA}")
    problems = [r for r in rows if r["level"] in ("WARNING", "ERROR")]
    if problems:
        last = problems[-1]
        label = data.explain(last["message"])
        show = st.error if last["level"] == "ERROR" else st.warning
        show(f"{label + ': ' if label else ''}{last['message'][:400]}")
        if "retrying" in last["message"] and state == "running":
            st.caption("The program is retrying by itself. Do not start another job.")
    elif state == "failed":
        st.error("The job ended without reporting why. Check the output below.")
    st.code(data.redact("\n".join(data.read_text(job["output"]).splitlines()[-18:]))
            or "Waiting for output...", language=None)
    if state == "running":
        sure = st.checkbox("I want to stop this job", key="sure_stop")
        if st.button("Stop job", disabled=not sure):
            if jobs.stop():
                st.success("Stopped. Saved rounds and model replies stay on disk.")
            else:
                st.error("Could not confirm that the process stopped.")


def launcher(kind: str, label: str, args: list[str], note: str) -> None:
    _, state = job_state()
    st.caption(note)
    allowed = True
    if state != "running" and data.outside_activity():
        st.warning("The log changed in the last 10 minutes. A run may be active in a "
                   "terminal. Two runs at once waste quota and can clash.")
        allowed = st.checkbox("No run is active in a terminal", key=f"ok_{kind}")
    if st.button(label, type="primary", disabled=state == "running" or not allowed,
                 key=f"go_{kind}"):
        try:
            jobs.start(kind, args)
            st.rerun()
        except (RuntimeError, OSError) as error:
            st.error(str(error))


# ---------- pages ----------
def training() -> None:
    st.title("Run training")
    if len(data.history()) == 5:
        st.info("All five rounds are saved. Starting again reloads them and does not "
                "call the models.")
    launcher("train", "Start five-round training", [],
             "Runs run_loop.py in the background. It can take 30 minutes or more.")
    st.divider()
    monitor()


def score_chart(history, series: dict, title: str, target: bool, height=300):
    figure = go.Figure()
    for label, (values, colour) in series.items():
        figure.add_trace(go.Scatter(x=[h["round"] for h in history], y=values, name=label,
                                    mode="lines+markers", line=dict(color=colour, width=3)))
    if target:
        figure.add_hrect(y0=5, y1=6, fillcolor="#16a34a", opacity=.14, line_width=0)
        figure.update_yaxes(range=[0, 8.4], dtick=1)
    else:
        figure.update_yaxes(rangemode="tozero")
    figure.update_layout(title=title, height=height, margin=dict(l=10, r=10, t=45, b=10),
                         xaxis=dict(title="Round", dtick=1), showlegend=len(series) > 1)
    st.plotly_chart(figure, width="stretch")


def change_row(change: dict, before: dict, after: dict) -> dict:
    param = change.get("param", "")
    if param in ("topic_mix", "difficulty"):
        keys = (change.get("from"), change.get("to"))
        old = ", ".join(f"{k} {before[param][k]}" for k in keys)
        new = ", ".join(f"{k} {after[param][k]}" for k in keys)
    elif param in ("headline_words", "target_length"):
        old, new = before[param], after[param]
    elif param == "add_rule":
        old, new = "", change.get("text", "")
    else:
        rules, i = before["clue_rules"], change.get("index", 0)
        old, new = rules[i] if i < len(rules) else "", "(removed)"
    return {"Parameter": param, "Previous": str(old), "Updated": str(new),
            "Why": change.get("reason", NA), "Evidence": str(change.get("evidence", NA))}


def learning() -> None:
    st.title("Learning progress")
    history = data.history()
    if not history:
        st.info("Not available. Run the training first.")
        return
    st.dataframe(pd.DataFrame(
        [{"Round": h["round"], "News date": h["news_date"],
          **{NAMES[p]: h["solved"][p] for p in NAMES},
          "Difficulty error": h["score"]["mean_deviation"], "Loss": h["score"]["loss"],
          "Strategy": h["strategy_verdict"]} for h in history]),
        hide_index=True, width="stretch")
    st.caption("Green band: the 5 to 6 target. Each round uses different news, so single "
               "changes are noisy. The Evaluation page is the fairer test.")
    for column, name in zip(st.columns(3), NAMES):
        with column:
            score_chart(history, {NAMES[name]: ([h["solved"][name] for h in history],
                                                COLOURS[name])}, NAMES[name], True, 260)
    score_chart(history, {"Difficulty error": (
        [h["score"]["mean_deviation"] for h in history], ACCENT)},
        "Average difficulty error (lower is better)", False)
    st.subheader("Learning decisions")
    for h in history:
        with st.expander(f"Round {h['round']}: {len(h['changes'])} change(s), "
                         f"strategy {h['strategy_verdict']}", expanded=h is history[-1]):
            for title, key in (("What the learner observed", "observations"),
                               ("Weaknesses it identified", "weaknesses")):
                items = h.get(key) or []
                st.markdown(f"**{title}**")
                if items:
                    for item in items:
                        st.text(f"• {item if isinstance(item, str) else json.dumps(item)}")
                else:
                    st.caption(NA)
            if h.get("analysis"):
                st.markdown("**Where players struggled** (solved / attempted)")
                st.dataframe(pd.DataFrame(h["analysis"]).rename(columns=NAMES).fillna("-"),
                             width="stretch")
            if h["changes"]:
                if not h.get("next_strategy_tested"):
                    st.warning("These changes were proposed after the last round "
                               "and never tested.")
                elif h["strategy_verdict"] == "rolled back":
                    st.caption("This round scored worse, so changes start from the best strategy.")
                before = h["best_so_far"]["strategy"]
                st.table(pd.DataFrame([change_row(c, before, h["strategy_after"])
                                       for c in h["changes"]]).set_index("Parameter"))
            else:
                st.caption("No change was made.")


def story() -> None:
    st.title("What the agent learned")
    history = data.history()
    if not history or "champion_score" not in history[0]:
        st.info("Not available yet. Run the training first.")
        return
    st.caption(f"{len(history)} of 5 rounds. Cited evidence is the model's own claim; "
               "the score tables are measured.")
    text = report.build(history).split("\n", 2)[2]  # the page already has a title
    if data.comparison():
        text += "\n## Test on unseen days\n\n" + data.read_text(data.OUT / "comparison_report.md")
    st.markdown(text)
    st.download_button("Download report", text, "learning_report.md", "text/markdown")


def players() -> None:
    st.title("Player performance")
    history = data.history()
    rounds = [(h, data.read_json(data.OUT / "puzzles" / f"round-{h['round']}.json"))
              for h in history]
    rounds = [(h, p) for h, p in rounds if p]
    if not rounds:
        st.info("Not available. Run the training first.")
        return
    figure = go.Figure([go.Bar(x=[f"Round {h['round']}" for h, _ in rounds],
                               y=[h["solved"][n] for h, _ in rounds], name=NAMES[n],
                               marker_color=COLOURS[n]) for n in NAMES])
    figure.add_hrect(y0=5, y1=6, fillcolor="#16a34a", opacity=.14, line_width=0)
    figure.update_layout(barmode="group", height=340, yaxis_range=[0, 8.4],
                         margin=dict(l=10, r=10, t=10, b=10))
    st.plotly_chart(figure, width="stretch")
    for tab, name in zip(st.tabs(list(NAMES.values())), NAMES):
        with tab:
            table, by_topic = [], {}
            for h, puzzle in rounds:
                play = next(p for p in puzzle["plays"] if p["persona"] == name)
                words = {w["id"]: w for w in puzzle["words"]}
                solved = play["words_solved"]
                table.append({"Round": h["round"], "Score": f"{solved}/8", "Solved": solved,
                              "Missed": len(play["attempts"]) - solved,
                              "Not attempted": 8 - len(play["attempts"]),
                              "Attempts": len(play["attempts"]),
                              "Gave up": "Yes" if play["gave_up"] else "No",
                              "Status": data.status_of(solved)})
                for attempt in play["attempts"]:
                    word = words[attempt["word"]]
                    hit, total = by_topic.get(word["topic"], (0, 0))
                    by_topic[word["topic"]] = (hit + (attempt["guess"] == word["answer"]),
                                               total + 1)
            st.caption(f"Gives up after {data.persona_limit(name)} misses in a row.")
            st.dataframe(pd.DataFrame(table), hide_index=True, width="stretch")
            st.markdown("**Solved by word topic, all saved rounds**")
            st.dataframe(pd.DataFrame(
                [{"Topic": t, "Solved": h, "Attempted": n, "Rate": f"{h / n:.0%}"}
                 for t, (h, n) in sorted(by_topic.items())]), hide_index=True, width="stretch")


def evaluation() -> None:
    st.title("Evaluation")
    final = data.final_strategy()
    if not final:
        st.info("Finish the five training rounds first.")
    else:
        samples = st.radio("Puzzles per date for each strategy", [2, 1], horizontal=True,
                           help="1 is about half the work and gives weaker evidence.")
        launcher("evaluate", "Run evaluation", ["--samples", str(samples)],
                 "Runs evaluate.py in the background. A new report replaces the old one.")
    job, state = job_state()
    if job and job["kind"] == "evaluate":
        with st.expander("Evaluation run", expanded=state in ("running", "failed")):
            monitor()
    report = data.comparison()
    st.divider()
    if not report:
        st.info("Comparison report: not available yet.")
        return
    verdict = report["verdict"]
    show = (st.success if "better on every" in verdict else
            st.error if "worse on every" in verdict else st.warning)
    show(verdict)
    if report.get("caveat"):
        st.caption(report["caveat"])
    results = report.get("results") or {}
    if not results:
        return
    for column, (label, result) in zip(st.columns(2), results.items()):
        card(column, f"{label.capitalize()} difficulty error", result["mean_deviation"],
             f"loss {result['loss_mean']} (spread {result['loss_stdev']}) · in target "
             f"{result['personas_in_target']}")
    st.dataframe(pd.DataFrame(
        [{"Strategy": label, **{NAMES[p]: r["mean_solved"][p] for p in NAMES}}
         for label, r in results.items()]), hide_index=True, width="stretch")
    st.markdown("**Loss gain by date** (positive means the learned strategy did better)")
    st.dataframe(pd.DataFrame([{"Date": d, "Gain": g}
                               for d, g in report["loss_gain_by_date"].items()]),
                 hide_index=True, width="stretch")
    st.markdown("**Each evaluation puzzle**")
    st.dataframe(pd.DataFrame(
        [{"Strategy": label, "Date": p["date"],
          "Solved with no news": str(p["solved_without_any_news"]),
          "Candidate pass rate": p["candidate_pass_rate"], "Strategy fit": p["strategy_fit"]}
         for label, r in results.items() for p in r["puzzles"]]),
        hide_index=True, width="stretch")


def show_puzzle(path) -> None:
    puzzle = data.read_json(path)
    if not puzzle:
        st.warning(f"{path.name} could not be read.")
        return
    errors = data.validate(puzzle)
    st.markdown(f"**{puzzle['puzzle_id']}** · news of {puzzle['news_date']} &nbsp; "
                f"{pill('Invalid' if errors else 'Valid')}", unsafe_allow_html=True)
    for error in errors:
        st.error(error)
    answers = st.toggle("Creator view: show answers and guesses", key=f"ans_{path.name}")
    left, right = st.columns([2, 3])
    with left:
        crossword(puzzle, answers)
    with right:
        for direction in ("across", "down"):
            st.markdown(f"**{direction.capitalize()}**")
            for w in puzzle["words"]:
                if w["direction"] == direction:
                    tail = f" → {w['answer']}" if answers else f" ({len(w['answer'])})"
                    st.text(f"{w['id']}. {w['clue']}{tail}")
    with st.expander("Topics and sources"):
        st.dataframe(pd.DataFrame(
            [{"Word": w["id"], "Row": w["row"], "Column": w["col"], "Topic": w["topic"],
              "Article": w["source"]["title"], "URL": w["source"]["url"],
              "Published": w["source"]["published_date"]} for w in puzzle["words"]]),
            column_config={"URL": st.column_config.LinkColumn()},
            hide_index=True, width="stretch")
    for column, play in zip(st.columns(3), puzzle["plays"]):
        card(column, NAMES.get(play["persona"], play["persona"]), f"{play['words_solved']}/8",
             "gave up" if play["gave_up"] else "did not give up",
             data.status_of(play["words_solved"]))
        if answers:
            column.dataframe(pd.DataFrame(play["attempts"]), hide_index=True, width="stretch")
    st.download_button("Download JSON", path.read_bytes(), path.name, "application/json",
                       key=f"dl_{path.name}")


def finals() -> None:
    st.title("Puzzles")
    if data.final_strategy():
        with st.expander("Generate final puzzles", expanded=not data.puzzle_files("final")):
            from run_final import DATES
            picked = [column.date_input(f"Puzzle {i} news date", date.fromisoformat(day))
                      for i, (column, day) in enumerate(zip(st.columns(3), DATES), 1)]
            days = [d.isoformat() for d in picked]
            launcher("final", "Generate final puzzles", ["--dates", *days],
                     "Runs run_final.py. A date can be used only after it has ended (UTC), "
                     "and must not have been used for training or evaluation.")
    else:
        st.info("Final puzzles need a learned strategy. Finish the training first.")
    job, state = job_state()
    if job and job["kind"] == "final":
        with st.expander("Generation run", expanded=state in ("running", "failed")):
            monitor()
    files = data.puzzle_files("final")
    if not files:
        st.info("Final puzzles: not available yet. You can preview the training puzzles below.")
        files = data.puzzle_files("rounds")
    if files:
        chosen = st.selectbox("Puzzle", files, format_func=lambda p: p.stem)
        show_puzzle(chosen)


def logs() -> None:
    st.title("Execution logs")
    main = data.OUT / "run.log"
    outputs = sorted(jobs.FOLDER.glob("*.log"), reverse=True)
    source = st.selectbox("Log file", [main, *outputs], format_func=lambda p: p.name)
    text = data.read_text(source)
    if not text:
        st.info("Not available: no log has been written yet.")
        return
    rows = data.parse_log(text)
    a, b, c = st.columns(3)
    levels = a.multiselect("Level", ["ERROR", "WARNING", "INFO"], ["ERROR", "WARNING", "INFO"])
    modules = b.multiselect("Module", sorted({r["module"] for r in rows}))
    search = c.text_input("Search message")
    a, b = st.columns(2)
    a.metric("Errors", sum(r["level"] == "ERROR" for r in rows))
    b.metric("Warnings", sum(r["level"] == "WARNING" for r in rows))
    shown = [{**r, "meaning": data.explain(r["message"])} for r in reversed(rows)
             if r["level"] in levels and (not modules or r["module"] in modules)
             and search.lower() in r["message"].lower()]
    colours = {"ERROR": "background-color: rgba(220,38,38,.25)",
               "WARNING": "background-color: rgba(217,119,6,.22)"}
    if shown:
        frame = pd.DataFrame(shown[:1000])
        st.dataframe(frame.style.apply(
            lambda row: [colours.get(row["level"], "")] * len(row), axis=1),
            hide_index=True, width="stretch", height=480)
    else:
        st.info("No lines match.")
    st.download_button("Download log", data.redact(text), source.name, "text/plain")


def configuration() -> None:
    st.title("Configuration")
    st.caption("Read only, so a run stays reproducible. Edit .env or config/ between experiments.")
    llm.load_env(data.ROOT / ".env")
    st.dataframe(pd.DataFrame(
        [{"Setting": "Creator model", "Value": llm.model_for("CREATOR_MODEL")},
         {"Setting": "Player model", "Value": llm.model_for("PLAYER_MODEL")},
         {"Setting": "Reflection model", "Value": llm.model_for("REFLECTION_MODEL")},
         {"Setting": "News provider", "Value": os.environ.get("NEWS_PROVIDER", "guardian")},
         {"Setting": "Gemini key", "Value": "set" if os.environ.get("GEMINI_API_KEY") else "missing"},
         {"Setting": "Guardian key",
          "Value": "set" if os.environ.get("GUARDIAN_API_KEY") else "missing"}]),
        hide_index=True, width="stretch")
    from run_loop import DATES as train_dates
    from evaluate import DATES as eval_dates
    from run_final import DATES as final_dates
    st.write("**Default training dates:**", ", ".join(train_dates))
    st.write("**Default evaluation dates:**", ", ".join(eval_dates))
    st.write("**Default final dates:**", ", ".join(final_dates))
    left, right = st.columns(2)
    left.markdown("**Starting strategy (baseline)**")
    left.json(data.read_json(data.CODE_ROOT / "config" / "strategy.json") or {})
    right.markdown("**Final strategy (learned)**")
    final = data.final_strategy()
    if final:
        right.json(final["strategy"])
    else:
        right.info(NA)


def live() -> None:
    live_view.page(data.OUT / "activity.jsonl")


pages = [("Live agents", live, "📡"), ("Overview", overview, "🏠"), ("Run training", training, "🤖"),
         ("Learning progress", learning, "📊"), ("Learning story", story, "✨"),
         ("Watch agent solve", watch, "👾"),
         ("Player performance", players, "🏆"),
         ("Evaluation", evaluation, "⚖️"), ("Final puzzles", finals, "🧩"),
         ("Execution logs", logs, "💻"), ("Configuration", configuration, "⚙️")]
st.navigation([st.Page(fn, title=title, icon=icon, url_path=fn.__name__,
                       default=fn is live) for title, fn, icon in pages]).run()
