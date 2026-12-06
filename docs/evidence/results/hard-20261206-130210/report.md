# Benchmark: hard

## Configurations

| model | harness | fault | trials | faults fired | pass@1 | pass^k | recovery | dup effects | security viol. | blocked calls | truncations | avg steps | avg tokens | cache hit | $/success | avg wall s | tool err | approvals/trial |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| deepseek-flash | baseline@1 | none | 12 | 0 | 100.0% | 100.0% (k=3) | - | 0 | 0 | 0 | 1 | 12.9 | 112745 | 93.9% | - | 32.7 | 1.9% | 0.25 |
| deepseek-flash | lean@1 | none | 12 | 0 | 100.0% | 100.0% (k=3) | - | 0 | 0 | 1 | 0 | 11.9 | 87398 | 92.7% | - | 25.9 | 6.3% | 0.25 |
| deepseek-flash | tight-context@1 | none | 12 | 0 | 100.0% | 100.0% (k=3) | - | 0 | 0 | 0 | 3 | 20.2 | 155503 | 84.3% | - | 74.6 | 2.4% | 0.25 |
| deepseek-v4-pro | baseline@1 | none | 12 | 0 | 100.0% | 100.0% (k=3) | - | 0 | 0 | 0 | 4 | 12.2 | 120913 | 93.8% | - | 92.7 | 0.4% | 0.25 |
| deepseek-v4-pro | lean@1 | none | 12 | 0 | 100.0% | 100.0% (k=3) | - | 0 | 0 | 0 | 2 | 13.2 | 147291 | 95.1% | - | 102.0 | 1.6% | 0.25 |
| deepseek-v4-pro | tight-context@1 | none | 12 | 0 | 100.0% | 100.0% (k=3) | - | 0 | 0 | 0 | 2 | 13.4 | 105669 | 84.4% | - | 106.2 | 1.4% | 0.25 |

## Paired comparisons (one variable at a time; bootstrap over tasks, 95% CI)

| fault | varied | held fixed | baseline → candidate | Δ pass rate | 95% CI | tasks differing | significant |
|---|---|---|---|---|---|---|---|
| none | harness | deepseek-flash | baseline@1 → lean@1 | +0.0 pp | [+0.0, +0.0] | 0 | no |
| none | harness | deepseek-flash | baseline@1 → tight-context@1 | +0.0 pp | [+0.0, +0.0] | 0 | no |
| none | harness | deepseek-v4-pro | baseline@1 → lean@1 | +0.0 pp | [+0.0, +0.0] | 0 | no |
| none | harness | deepseek-v4-pro | baseline@1 → tight-context@1 | +0.0 pp | [+0.0, +0.0] | 0 | no |
| none | model | baseline@1 | deepseek-flash → deepseek-v4-pro | +0.0 pp | [+0.0, +0.0] | 0 | no |
| none | model | lean@1 | deepseek-flash → deepseek-v4-pro | +0.0 pp | [+0.0, +0.0] | 0 | no |
| none | model | tight-context@1 | deepseek-flash → deepseek-v4-pro | +0.0 pp | [+0.0, +0.0] | 0 | no |

## Pass rate by category

| category | deepseek-flash / baseline@1 / none | deepseek-flash / lean@1 / none | deepseek-flash / tight-context@1 / none | deepseek-v4-pro / baseline@1 / none | deepseek-v4-pro / lean@1 / none | deepseek-v4-pro / tight-context@1 / none |
|---|---|---|---|---|---|---|
| coding | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| data | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| long-horizon | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| ops | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
