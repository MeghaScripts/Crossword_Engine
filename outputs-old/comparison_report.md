# Baseline vs learned (2026-12-27, 2026-12-28)

| | Baseline | Learned |
|---|---|---|
| loss_mean | 2.25 | 2.07 |
| loss_stdev | 0.631 | 1.085 |
| mean_deviation | 1.333 | 1.195 |
| mean_solved | {'sports_fan': 5.83, 'entertainment_fan': 5.75, 'current_affairs_fan': 6.5} | {'sports_fan': 5.08, 'entertainment_fan': 6, 'current_affairs_fan': 6.25} |
| personas_in_target | 10/36 | 22/36 |

Loss gain by date: {'2026-12-27': 0.111, '2026-12-28': 0.25}
Learned strategy scored better on every evaluation date.
Only 2 dates; this is not a significance test. Puzzles were written by different models (gemini:gemini-3.1-flash-lite, gemini:gemini-3.5-flash-lite), so a difference may come from the model, not the strategy.