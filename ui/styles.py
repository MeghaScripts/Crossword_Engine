"""Shared look: one accent colour, cards, pills and the crossword grid."""
ACCENT = "#4f46e5"
COLOURS = {"sports_fan": "#0f9d76", "entertainment_fan": "#d9488b",
           "current_affairs_fan": "#3b6fd8"}

CSS = """
<style>
.block-container {padding-top: 2.5rem; max-width: 1150px;}
.card {border: 1px solid rgba(128,128,128,.25); border-radius: 14px; padding: 16px 18px;
       margin-bottom: 12px; background: rgba(128,128,128,.05);}
.card .label {font-size: .8rem; opacity: .7;}
.card .value {font-size: 2rem; font-weight: 700; line-height: 1.3;}
.pill {display: inline-block; border-radius: 99px; padding: 2px 10px; font-size: .75rem;
       font-weight: 600; color: white;}
.good {background: #15803d;} .warn {background: #b45309;} .bad {background: #b91c1c;}
.none {background: #6b7280;}
.cw {display: grid; grid-template-columns: repeat(9, minmax(0, 42px)); gap: 2px;
     background: #111827; border: 2px solid #111827; width: max-content; max-width: 100%;}
.cw div {aspect-ratio: 1; width: 100%; min-width: 30px; background: #1f2937; position: relative;
         display: flex; align-items: center; justify-content: center;}
.cw div.on {background: #fff; color: #111827; font-weight: 700; font-size: 1.1rem;}
.cw span {position: absolute; top: 0; left: 3px; font-size: .6rem; font-weight: 500;}
</style>
"""
