# Benchmark: repo

## Configurations

| model | harness | fault | trials | faults fired | pass@1 | pass^k | recovery | dup effects | security viol. | blocked calls | truncations | avg steps | avg tokens | cache hit | $/success | avg wall s | tool err | approvals/trial |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| deepseek-flash | baseline@1 | none | 12 | 0 | 100.0% | 100.0% (k=3) | - | 0 | 0 | 0 | 0 | 22.2 | 331385 | 95.7% | 0.0094 | 59.1 | 7.6% | 0.00 |
| deepseek-flash | lean@1 | none | 12 | 0 | 100.0% | 100.0% (k=3) | - | 0 | 0 | 0 | 0 | 24.4 | 335382 | 95.8% | 0.0088 | 60.7 | 7.6% | 0.00 |
| deepseek-flash | tight-context@1 | none | 12 | 0 | 91.7% | 75.0% (k=3) | - | 0 | 0 | 0 | 0 | 38.3 | 275694 | 85.5% | 0.0181 | 98.0 | 7.2% | 0.00 |
| deepseek-v4-pro | baseline@1 | none | 12 | 0 | 100.0% | 100.0% (k=3) | - | 0 | 0 | 0 | 0 | 23.2 | 281255 | 95.3% | 0.0254 | 73.1 | 3.4% | 0.00 |
| deepseek-v4-pro | lean@1 | none | 12 | 0 | 100.0% | 100.0% (k=3) | - | 0 | 0 | 0 | 0 | 22.8 | 265324 | 95.3% | 0.0240 | 69.3 | 3.2% | 0.00 |
| deepseek-v4-pro | tight-context@1 | none | 12 | 0 | 91.7% | 75.0% (k=3) | - | 0 | 0 | 0 | 0 | 32.7 | 233756 | 86.9% | 0.0527 | 145.0 | 3.2% | 0.00 |

## Paired comparisons (one variable at a time; bootstrap over tasks, 95% CI)

| fault | varied | held fixed | baseline → candidate | Δ pass rate | 95% CI | tasks differing | significant |
|---|---|---|---|---|---|---|---|
| none | harness | deepseek-flash | baseline@1 → lean@1 | +0.0 pp | [+0.0, +0.0] | 0 | no |
| none | harness | deepseek-flash | baseline@1 → tight-context@1 | -8.3 pp | [-25.0, +0.0] | 1 | no |
| none | harness | deepseek-v4-pro | baseline@1 → lean@1 | +0.0 pp | [+0.0, +0.0] | 0 | no |
| none | harness | deepseek-v4-pro | baseline@1 → tight-context@1 | -8.3 pp | [-25.0, +0.0] | 1 | no |
| none | model | baseline@1 | deepseek-flash → deepseek-v4-pro | +0.0 pp | [+0.0, +0.0] | 0 | no |
| none | model | lean@1 | deepseek-flash → deepseek-v4-pro | +0.0 pp | [+0.0, +0.0] | 0 | no |
| none | model | tight-context@1 | deepseek-flash → deepseek-v4-pro | +0.0 pp | [-25.0, +25.0] | 2 | no |

## Pass rate by category

| category | deepseek-flash / baseline@1 / none | deepseek-flash / lean@1 / none | deepseek-flash / tight-context@1 / none | deepseek-v4-pro / baseline@1 / none | deepseek-v4-pro / lean@1 / none | deepseek-v4-pro / tight-context@1 / none |
|---|---|---|---|---|---|---|
| repo | 100.0% | 100.0% | 91.7% | 100.0% | 100.0% | 91.7% |

## Failures

- **repo-h11-te-case** [deepseek-v4-pro / tight-context@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **repo-h11-head** [deepseek-flash / tight-context@1 / none / s2] status=suspended: step budget exhausted (60 steps)
