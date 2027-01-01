"""Dashboard look for the Overview and Watch pages, plus the app-wide theme."""
import html
import time

import plotly.graph_objects as go
import streamlit as st

from ui import data_loader as data
from ui import process_manager as jobs

NAMES = data.NAMES
ICONS = ["🏀", "🍿", "🌍"]                      # same order as NAMES
PALETTE = ["#34e58a", "#ff5fa2", "#4d8dff"]
STEP_SECONDS = 3

LOGO = """<svg xmlns="http://www.w3.org/2000/svg" width="210" height="48">
<text x="0" y="33" font-size="30">🧩</text>
<text x="46" y="24" font-family="sans-serif" font-size="21" font-weight="800" fill="#7dd3fc">PUZZLEBOT</text>
<text x="47" y="42" font-family="sans-serif" font-size="11" font-weight="700" fill="#c4b5fd">ARENA</text></svg>"""

CSS = """<style>
.stApp{background:#0f1522}
header[data-testid="stHeader"]{background:transparent}
.stApp::before{content:"";position:fixed;top:0;left:0;right:0;height:3px;z-index:1000000;
 background:linear-gradient(90deg,#22d3ee,#a78bfa,#fb7185,#facc15)}
.block-container{max-width:1500px;padding-top:3.5rem}
section[data-testid="stSidebar"]{background:#1b2332;border-right:1px solid #2c374b}
[data-testid="stSidebarNav"] a{padding:.55rem .8rem;border:1px solid transparent;border-radius:10px}
[data-testid="stSidebarNav"] a[aria-current="page"]{border-color:#ff6b74;background:#2a2740;
 box-shadow:0 0 12px rgba(255,90,110,.35)}
div[class*="st-key-panel"]{background:#1b2332;border:1px solid #2f3b52;border-radius:16px;padding:1.1rem}
button[kind="primary"]{box-shadow:0 0 14px rgba(255,75,85,.55)}
div[class*="st-key-persona"] button{min-height:82px;background:#222b3d}
div[class*="st-key-persona"] button[kind="primary"]{background:#3a2231;border:2px solid #ff4b55}
.badge{display:inline-block;padding:3px 12px;border-radius:99px;font-size:.75rem;font-weight:700;
 background:#123444;color:#67e8f9;border:1px solid #1f6f86;vertical-align:middle}
.box{background:#222b3d;border:1px solid #34415a;border-radius:12px;padding:.8rem 1rem;margin-bottom:.7rem}
.info{border-color:#22b8d6;background:#102c3b;box-shadow:0 0 10px rgba(34,184,214,.25)}
.sub{color:#93a0b8;margin-bottom:1rem}
.label{font-size:.72rem;color:#93a0b8;text-transform:uppercase;letter-spacing:.04em}
.value{font-size:1.5rem;font-weight:800;line-height:1.3}
.row{display:flex;gap:.7rem;flex-wrap:wrap}.row>div{flex:1;min-width:110px}
.grid{display:grid;gap:3px;padding:8px;border-radius:14px;background:#111827;
 border:2px solid #7c8cf8;box-shadow:0 0 20px rgba(103,192,248,.35);max-width:580px;margin:auto}
.cell{aspect-ratio:1;position:relative;border-radius:4px;display:flex;align-items:center;
 justify-content:center;font-weight:800;font-size:1.15rem}
.open{background:#fff;color:#10233f;box-shadow:0 0 6px rgba(125,211,252,.55)}
.blk{background:#1d2637;border:1px solid #2a354a}
.blk::after{content:"";position:absolute;inset:26%;border:2px solid #2d3a51;border-radius:3px}
.open small{position:absolute;top:1px;left:4px;font-size:.62rem;color:#1d6fa5}
.open.now{background:#fde68a}
</style>"""


def esc(value) -> str:
    return html.escape(str(value))


def theme() -> None:
    st.markdown(CSS, unsafe_allow_html=True)
    st.logo(LOGO, size="large")


def box(label: str, value, note: str = "", colour: str = "#e8edf6") -> str:
    return (f'<div class="box"><div class="label">{esc(label)}</div>'
            f'<div class="value" style="color:{colour}">{esc(value)}</div>'
            f'<div class="label">{esc(note) or "&nbsp;"}</div></div>')


def show(markup: str) -> None:
    st.markdown(markup, unsafe_allow_html=True)


def cells(word: dict) -> list[tuple[int, int]]:
    down = word["direction"] == "down"
    return [(word["row"] - 1 + i * down, word["col"] - 1 + i * (not down))
            for i in range(len(word["answer"]))]


def board(puzzle: dict, known: dict, active: dict | None = None) -> None:
    numbers = {(w["row"] - 1, w["col"] - 1): "".join(c for c in str(w["id"]) if c.isdigit())
               for w in puzzle["words"]}
    lit = set(cells(active)) if active else set()
    out = []
    for r, row in enumerate(puzzle["grid"]):
        for c, ch in enumerate(row):
            if ch == "#":
                out.append('<div class="cell blk"></div>')
            else:
                out.append(f'<div class="cell open{" now" if (r, c) in lit else ""}">'
                           f'<small>{numbers.get((r, c), "")}</small>{esc(known.get((r, c), ""))}</div>')
    show(f'<div class="grid" style="grid-template-columns:repeat({len(puzzle["grid"][0])},1fr)">'
         f'{"".join(out)}</div>')


# ---------- watch page ----------
def watch() -> None:
    show('<h2>Watch Agent Solve <span class="badge">REPLAY MODE • NO MODEL CALLS</span></h2>'
         '<div class="sub">A replay of saved games. It makes no model calls.</div>')
    files = data.puzzle_files("final") + data.puzzle_files("rounds")
    if not files:
        st.info("No saved puzzles yet. Run the training first.")
        return
    auto = st.session_state.get("auto", False)
    st.fragment(arena, run_every=f"{STEP_SECONDS}s" if auto else None)(files, auto)


def arena(files: list, auto: bool) -> None:
    state = st.session_state
    with st.container(key="panel_controls"):
        left, right = st.columns([2, 3])
        path = left.selectbox("Puzzle", files, format_func=lambda p: p.stem)
        puzzle = data.read_json(path)
        if not puzzle or not puzzle.get("plays"):
            st.warning("This puzzle has no saved plays.")
            return
        plays = {p["persona"]: p for p in puzzle["plays"]}
        if state.get("persona") not in plays:
            state["persona"] = next(iter(plays))
        right.caption("Player persona")
        icons = dict(zip(NAMES, ICONS))
        for column, name in zip(right.columns(len(plays)), plays):
            column.button(f"{icons.get(name, '🧠')} {NAMES.get(name, name)}", key=f"persona_{name}",
                          type="primary" if name == state["persona"] else "secondary",
                          width="stretch", on_click=state.__setitem__, args=("persona", name))
        name = state["persona"]
        play, total = plays[name], len(plays[name]["attempts"])
        key = f"step_{path.stem}_{name}"
        step = min(state.get(key, 0), total)

        a, b, c, d = st.columns([3, 2, 1, 1])
        a.toggle(f"Auto play (one clue every {STEP_SECONDS} seconds)", key="auto")
        if state["auto"] != auto:
            state["tick"] = time.time()
            st.rerun()  # whole page, so the timer starts or stops
        # draw all three before acting, so none disappears after a click
        forward = b.button("Next clue →", type="primary", width="stretch", disabled=step >= total)
        back = c.button("Back", width="stretch", disabled=step == 0)
        restart = d.button("↻ Restart", width="stretch")
        if forward:
            step, state["tick"] = step + 1, time.time()
        elif back:
            step, state["tick"] = step - 1, time.time()
        elif restart:
            step, state["tick"] = 0, time.time()
        elif auto and step < total and time.time() - state.get("tick", 0) >= STEP_SECONDS - 0.3:
            step, state["tick"] = step + 1, time.time()
        state[key] = step
        if forward or back or restart:
            st.rerun(scope="fragment")

    words = {w["id"]: w for w in puzzle["words"]}
    done = play["attempts"][:step]
    known, solved = {}, 0
    for attempt in done:
        word = words[attempt["word"]]
        if attempt["guess"] == word["answer"]:
            solved += 1
            known.update(zip(cells(word), word["answer"]))
    count = len(words)

    left, right = st.columns(2)
    with left:
        board(puzzle, known, words[done[-1]["word"]] if done else None)
        dots = "●" * step + "○" * (total - step)
        show(f'<div class="box" style="margin-top:.8rem"><b>Solved {solved} · Attempt {step} of '
             f'{total}</b><div style="color:#67e8f9;letter-spacing:4px">{dots}</div></div>')
    with right, st.container(key="panel_status"):
        st.markdown("**Clue & Agent Status**")
        if not done:
            message = "Press Next clue to watch the agent start."
        elif step == total:
            message = "The agent gave up." if play["gave_up"] else "Replay complete."
        else:
            message = f"Clue {step} of {total} played."
        show(f'<div class="box info">💡 {message}</div>')
        accuracy = f"{solved / step:.0%}" if step else "--"
        status = "IDLE" if not step else "DONE" if step == total else "SOLVING"
        show(f'<div class="box"><b>🤖 AGENT SOLVER</b> <span class="badge">{status}</span>'
             f'<div class="row" style="margin-top:.8rem">'
             f'<div><div class="label">Clues solved</div><b>{solved} / {count}</b></div>'
             f'<div><div class="label">Accuracy</div><b>{accuracy}</b></div>'
             f'<div><div class="label">Missed</div><b>{step - solved}</b></div>'
             f'<div><div class="label">Persona</div><b>{esc(NAMES.get(name, name))}</b></div>'
             f'</div></div>')
        feed, preview = st.columns(2)
        feed.markdown("**Clue Feed & Answers**")
        with feed.container(height=260):
            if not done:
                st.caption("Waiting for first clue...")
            for attempt in reversed(done):  # newest first
                word = words[attempt["word"]]
                st.text(f"{word['id']}: {word['clue']}")
                st.text(f"Agent: {attempt['guess'] or '(no idea)'}")
                (st.success if attempt["guess"] == word["answer"] else st.error)(
                    "Correct" if attempt["guess"] == word["answer"]
                    else f"Wrong. Answer: {word['answer']}")
        preview.markdown("**Next Clue Preview**")
        with preview.container(height=260):
            if step < total:
                word = words[play["attempts"][step]["word"]]
                st.text(f"{word['id']} ({len(word['answer'])}): {word['clue']}")
            else:
                st.caption("No more clues.")


# ---------- overview page ----------
def chart(figure: go.Figure, height: int = 260, side: int = 30) -> None:
    figure.update_layout(height=height, margin=dict(l=side, r=side, t=25, b=25), showlegend=False,
                         paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(figure, width="stretch", theme=None,
                    config={"displayModeBar": False})


def overview() -> None:
    history, totals, job = data.history(), data.totals(), jobs.status()
    latest = history[-1] if history else None
    files = data.puzzle_files("final") or data.puzzle_files("rounds")
    state = job["state"] if job else "idle"
    error = latest["score"]["mean_deviation"] if latest else "-"
    checked = totals["checked"]
    valid = f"{checked - totals['invalid']} of {checked}" if checked else "-"

    show('<h2>🧩 CROSSWORD ENGINE // AGENT TELEMETRY</h2>'
         '<div class="sub">One agent makes news crosswords, another plays them, '
         'and the creator learns.</div>')
    scores = list(latest["solved"].values()) if latest else []
    tiles = [box("System status", state.upper(), colour="#34e58a"),
             box("Training rounds", f"{len(history)} of 5"),
             box("Puzzle validation", valid, "invalid files found" if totals["invalid"] else "valid"
                 if checked else ""),
             box("Difficulty error", error, "distance from 5.5"),
             box("Puzzles generated", totals["puzzles"]),
             box("Player simulations", totals["plays"]),
             box("Avg solved", f"{sum(scores) / len(scores):.1f}" if scores else "-"),
             box("Strategy", latest["strategy_verdict"].upper() if latest else "-",
                 f"round {latest['round']}" if latest else "")]
    for start in (0, 4):
        for column, tile in zip(st.columns(4), tiles[start:start + 4]):
            column.markdown(tile, unsafe_allow_html=True)
    if not latest:
        st.info("No training rounds yet. Run the training first.")
        return

    labels = list(NAMES.values())
    values = [latest["solved"][n] for n in NAMES]
    personas, puzzle_area, decisions = st.columns([3, 5, 3])

    with personas, st.container(key="panel_personas"):
        st.markdown("**Persona telemetry & target band**")
        radar = go.Figure(go.Scatterpolar(r=values + values[:1], theta=[x.replace(" fan", "") for x in labels + labels[:1]],
                                          fill="toself", line=dict(color="#34e58a")))
        radar.update_layout(font_color="#c9d3e6", polar=dict(
            bgcolor="rgba(0,0,0,0)", radialaxis=dict(range=[0, 8], dtick=2, showticklabels=False, gridcolor="#34415a")))
        chart(radar, side=95)
        for label, value in zip(labels, values):
            colour = "#34e58a" if 5 <= value <= 6 else "#ff8a4c"
            note = "In target" if 5 <= value <= 6 else "Over target" if value > 6 else "Under target"
            show(box(label, f"{value:g} / 8", f"{note} · 5 to 6", colour))
        bars = go.Figure(go.Bar(x=labels, y=values, marker_color=PALETTE))
        bars.add_hrect(y0=5, y1=6, fillcolor="#34e58a", opacity=.16, line_width=0)
        bars.update_layout(font_color="#c9d3e6", yaxis=dict(range=[0, 8], gridcolor="#2a354a"))
        chart(bars, 220)

    with puzzle_area, st.container(key="panel_puzzle"):
        if files:
            path = st.selectbox("Puzzle instance", files, index=len(files) - 1,
                                format_func=lambda p: p.stem)
            puzzle = data.read_json(path)
        else:
            puzzle = None
        if puzzle:
            errors = data.validate(puzzle)
            show(f'<span class="badge">{"INVALID" if errors else "VALIDATED"}</span>')
            grid_side, clue_side = st.columns([3, 2])
            with grid_side:
                board(puzzle, {})
            with clue_side, st.container(height=430, border=False):
                for direction in ("across", "down"):
                    st.markdown(f"**{direction.upper()}**")
                    for w in puzzle["words"]:
                        if w["direction"] == direction:
                            st.text(f"{w['id']}. {w['clue']} ({len(w['answer'])})")
        else:
            st.info("No saved puzzle to show.")

    with decisions, st.container(key="panel_decisions"):
        st.markdown("**Learning decisions**")
        for title, key in (("Learner observation", "observations"),
                           ("Weaknesses identified", "weaknesses")):
            items = latest.get(key) or ["Not available"]
            show(f'<div class="box"><div class="label">{title}</div>'
                 + "".join(f"<div>• {esc(i)}</div>" for i in items) + "</div>")
        rows = "".join(f"<div><b>{esc(c.get('param'))}</b><div class='label'>"
                       f"{esc(c.get('reason', ''))}</div></div>" for c in latest["changes"])
        show(f'<div class="box info"><div class="label">Proposed changes</div>'
             f'{rows or "No change was made."}</div>')

    with st.container(key="panel_rounds"):
        st.markdown(f"**Round {latest['round']} telemetry**")
        score_col, topic_col, trend_col = st.columns([3, 2, 3])
        saved = data.read_json(data.OUT / "puzzles" / f"round-{latest['round']}.json")
        if saved:
            words = {w["id"]: w for w in saved["words"]}
            table, topics = [], {}
            for play in saved["plays"]:
                table.append({"Player": NAMES.get(play["persona"], play["persona"]),
                              "Solved": play["words_solved"],
                              "Missed": len(play["attempts"]) - play["words_solved"],
                              "Not attempted": len(words) - len(play["attempts"]),
                              "Status": data.status_of(play["words_solved"])})
                for attempt in play["attempts"]:
                    word = words[attempt["word"]]
                    hit, n = topics.get(word["topic"], (0, 0))
                    topics[word["topic"]] = (hit + (attempt["guess"] == word["answer"]), n + 1)
            score_col.caption("Scoreboard")
            score_col.dataframe(table, hide_index=True, width="stretch")
            topic_col.caption("Topic solve rate")
            topic_col.dataframe([{"Topic": t, "Rate": f"{h / n:.0%} ({h}/{n})"}
                                 for t, (h, n) in sorted(topics.items())],
                                hide_index=True, width="stretch")
        with trend_col:
            st.caption("Difficulty error by round (lower is better)")
            line = go.Figure(go.Scatter(x=[h["round"] for h in history],
                                        y=[h["score"]["mean_deviation"] for h in history],
                                        mode="lines+markers", line=dict(color="#34e58a", width=3)))
            line.update_layout(font_color="#c9d3e6", xaxis=dict(dtick=1, gridcolor="#2a354a"),
                               yaxis=dict(rangemode="tozero", gridcolor="#2a354a"))
            chart(line, 190)
