# Baseline vs learned (2026-12-27, 2026-12-28, 2026-12-29, 2026-12-30)

| | Baseline | Learned |
|---|---|---|
| loss_mean | 2.729 | 3.0 |
| loss_stdev | 0.574 | 0.782 |
| mean_deviation | 1.667 | 1.875 |
| mean_solved | {'sports_fan': 6.88, 'entertainment_fan': 7.25, 'current_affairs_fan': 7.25} | {'sports_fan': 7.25, 'entertainment_fan': 7, 'current_affairs_fan': 6.62} |
| personas_in_target | 3/24 | 3/24 |
| independent_puzzles | 8 | 8 |
| puzzle_loss_stdev | 0.574 | 0.782 |
| article_only_mean_solved | 4.88 | 3.92 |
| rejected_by_reviewer | 118 | 185 |

Loss gain by date: {'2026-12-27': 0.167, '2026-12-28': -0.333, '2026-12-29': -1.167, '2026-12-30': 0.25}
Inconclusive: the result differs between dates.
Only 4 dates; this is not a significance test.