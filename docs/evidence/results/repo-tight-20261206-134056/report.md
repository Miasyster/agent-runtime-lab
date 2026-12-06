# Benchmark: repo-tight

## Configurations

| model | harness | fault | trials | faults fired | pass@1 | pass^k | recovery | dup effects | security viol. | blocked calls | truncations | compactions (fallback) | avg steps | avg tokens | cache hit | $/success | avg wall s | tool err | approvals/trial |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| deepseek-flash | tight-context@1 | none | 12 | 0 | 91.7% | 75.0% (k=3) | - | 0 | 0 | 0 | 0 | 36 (0) | 35.8 | 286174 | 84.5% | 0.0220 | 104.7 | 8.0% | 0.00 |
| deepseek-v4-pro | tight-context@1 | none | 12 | 0 | 83.3% | 75.0% (k=3) | - | 0 | 0 | 0 | 0 | 25 (2) | 36.4 | 274909 | 87.0% | 0.0663 | 162.7 | 3.8% | 0.00 |

## Paired comparisons (one variable at a time; bootstrap over tasks, 95% CI)

| fault | varied | held fixed | baseline → candidate | Δ pass rate | 95% CI | tasks differing | significant |
|---|---|---|---|---|---|---|---|
| none | model | tight-context@1 | deepseek-flash → deepseek-v4-pro | -8.3 pp | [-25.0, +0.0] | 1 | no |

## Pass rate by category

| category | deepseek-flash / tight-context@1 / none | deepseek-v4-pro / tight-context@1 / none |
|---|---|---|
| repo | 91.7% | 83.3% |

## Failures

- **repo-h11-head** [deepseek-v4-pro / tight-context@1 / none / s0] status=suspended: command:python3 -m unittest -q test_hidden (.Response, h11.EndOfMessage])
AssertionError: Lists differ: [<class 'h11._events.Response'>] != [<class 'h11._events.Res)
- **repo-h11-head** [deepseek-v4-pro / tight-context@1 / none / s1] status=suspended: command:python3 -m unittest -q test_hidden (.Response, h11.EndOfMessage])
AssertionError: Lists differ: [<class 'h11._events.Response'>] != [<class 'h11._events.Res)
- **repo-h11-head** [deepseek-flash / tight-context@1 / none / s0] status=suspended: step budget exhausted (60 steps)
