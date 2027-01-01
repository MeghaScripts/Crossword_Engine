"""Small reusable pieces."""
import html

import streamlit as st

PILLS = {"In target": "good", "Too easy": "warn", "Too hard": "bad", "Not available": "none",
         "running": "warn", "completed": "good", "failed": "bad", "stopped": "none",
         "idle": "none", "Valid": "good", "Invalid": "bad"}


def pill(text: str) -> str:
    return f'<span class="pill {PILLS.get(text, "none")}">{html.escape(text)}</span>'


def card(column, label: str, value, note: str = "", status: str = "") -> None:
    column.markdown(
        f'<div class="card"><div class="label">{html.escape(label)}</div>'
        f'<div class="value">{html.escape(str(value))}</div>'
        f'<div class="label">{html.escape(note)}</div>{pill(status) if status else ""}</div>',
        unsafe_allow_html=True)


def crossword(puzzle: dict, show_answers: bool) -> None:
    numbers = {(w["row"] - 1, w["col"] - 1): w["id"][:-1] for w in puzzle["words"]}
    cells = []
    for r, row in enumerate(puzzle["grid"]):
        for c, letter in enumerate(row):
            if letter == "#":
                cells.append("<div></div>")
                continue
            number = f"<span>{html.escape(numbers[(r, c)])}</span>" if (r, c) in numbers else ""
            shown = html.escape(letter) if show_answers else ""
            cells.append(f'<div class="on">{number}{shown}</div>')
    st.markdown(f'<div class="cw">{"".join(cells)}</div>', unsafe_allow_html=True)
