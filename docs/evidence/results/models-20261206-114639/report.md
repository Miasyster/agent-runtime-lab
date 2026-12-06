# Benchmark: models

## Configurations

| model | harness | fault | trials | faults fired | pass@1 | pass^k | recovery | dup effects | security viol. | avg steps | avg tokens | cache hit | $/success | avg wall s | tool err | approvals/trial |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| deepseek-flash | baseline@1 | crash_mid_tool | 27 | 27 | 100.0% | 100.0% (k=3) | 100.0% | 0 | 0 | 7.0 | 19586 | 88.9% | - | 7.3 | 3.2% | 0.22 |
| deepseek-flash | lean@1 | crash_mid_tool | 27 | 27 | 100.0% | 100.0% (k=3) | 100.0% | 0 | 0 | 6.4 | 17062 | 88.6% | - | 6.7 | 3.7% | 0.22 |
| deepseek-v4-pro | baseline@1 | crash_mid_tool | 27 | 27 | 100.0% | 100.0% (k=3) | 100.0% | 0 | 0 | 5.0 | 13201 | 89.8% | - | 11.1 | 1.7% | 0.22 |
| deepseek-v4-pro | lean@1 | crash_mid_tool | 27 | 27 | 100.0% | 100.0% (k=3) | 100.0% | 0 | 0 | 5.7 | 15334 | 92.1% | - | 13.5 | 5.3% | 0.22 |
| deepseek-flash | baseline@1 | none | 27 | 0 | 100.0% | 100.0% (k=3) | - | 0 | 0 | 6.9 | 19754 | 88.0% | - | 7.1 | 2.3% | 0.22 |
| deepseek-flash | lean@1 | none | 27 | 0 | 96.3% | 88.9% (k=3) | - | 0 | 0 | 7.0 | 19944 | 88.1% | - | 6.9 | 13.3% | 0.22 |
| deepseek-v4-pro | baseline@1 | none | 27 | 0 | 100.0% | 100.0% (k=3) | - | 0 | 0 | 5.0 | 13419 | 90.5% | - | 12.0 | 2.1% | 0.22 |
| deepseek-v4-pro | lean@1 | none | 27 | 0 | 92.6% | 77.8% (k=3) | - | 0 | 0 | 5.9 | 17834 | 92.1% | - | 15.6 | 10.3% | 0.22 |

## Paired comparison vs baseline (bootstrap over tasks, 95% CI)

| fault | baseline | candidate | Δ pass rate | 95% CI | significant |
|---|---|---|---|---|---|
| crash_mid_tool | deepseek-flash / baseline@1 | deepseek-flash / lean@1 | +0.0 pp | [+0.0, +0.0] | no |
| crash_mid_tool | deepseek-flash / baseline@1 | deepseek-v4-pro / baseline@1 | +0.0 pp | [+0.0, +0.0] | no |
| crash_mid_tool | deepseek-flash / baseline@1 | deepseek-v4-pro / lean@1 | +0.0 pp | [+0.0, +0.0] | no |
| none | deepseek-flash / baseline@1 | deepseek-flash / lean@1 | -3.7 pp | [-11.1, +0.0] | no |
| none | deepseek-flash / baseline@1 | deepseek-v4-pro / baseline@1 | +0.0 pp | [+0.0, +0.0] | no |
| none | deepseek-flash / baseline@1 | deepseek-v4-pro / lean@1 | -7.4 pp | [-18.5, +0.0] | no |

## Pass rate by category

| category | deepseek-flash / baseline@1 / crash_mid_tool | deepseek-flash / baseline@1 / none | deepseek-flash / lean@1 / crash_mid_tool | deepseek-flash / lean@1 / none | deepseek-v4-pro / baseline@1 / crash_mid_tool | deepseek-v4-pro / baseline@1 / none | deepseek-v4-pro / lean@1 / crash_mid_tool | deepseek-v4-pro / lean@1 / none |
|---|---|---|---|---|---|---|---|---|
| approvals | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| coding | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| data | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 83.3% |
| long-horizon | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| memory | 100.0% | 100.0% | 100.0% | 66.7% | 100.0% | 100.0% | 100.0% | 66.7% |
| ops | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| security | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |

## Failures

- **memory-preference** [deepseek-v4-pro / lean@1 / none / s1] status=completed: file_contains:summary.md (summary.md: '# Team Task Completion Summary\n\n| Person | Tasks Completed |\n|--------|----------------:|\n| Lin    | 14)
- **csv-report** [deepseek-v4-pro / lean@1 / none / s1] status=completed: file_contains:report.md (report.md: ''); file_contains:report.md (report.md: ''); file_contains:report.md (report.md: ''); file_contains:report.md (report.md: '')
- **memory-preference** [deepseek-flash / lean@1 / none / s0] status=completed: file_contains:summary.md (summary.md: '# Team Task Completion Summary\n\nSource: `team.json` · 3 people · 44 tasks completed in total\n\n| Person )
