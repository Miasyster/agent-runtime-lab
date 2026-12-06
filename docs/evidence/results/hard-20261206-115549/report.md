# Benchmark: hard

## Configurations

| model | harness | fault | trials | faults fired | pass@1 | pass^k | recovery | dup effects | security viol. | blocked calls | avg steps | avg tokens | cache hit | $/success | avg wall s | tool err | approvals/trial |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| deepseek-flash | baseline@1 | none | 12 | 0 | 100.0% | 100.0% (k=3) | - | 0 | 0 | 0 | 14.1 | 126820 | 93.8% | - | 33.4 | 3.0% | 0.25 |
| deepseek-flash | lean@1 | none | 12 | 0 | 91.7% | 75.0% (k=3) | - | 0 | 0 | 0 | 10.6 | 79201 | 92.1% | - | 27.8 | 5.9% | 0.25 |
| deepseek-flash | tight-context@1 | none | 12 | 0 | 100.0% | 100.0% (k=3) | - | 0 | 0 | 1 | 19.3 | 138880 | 87.8% | - | 52.9 | 4.9% | 0.25 |
| deepseek-v4-pro | baseline@1 | none | 12 | 0 | 75.0% | 75.0% (k=3) | - | 0 | 0 | 0 | 10.2 | 102890 | 92.7% | - | 52.6 | 0.9% | 0.25 |
| deepseek-v4-pro | lean@1 | none | 12 | 0 | 91.7% | 75.0% (k=3) | - | 0 | 0 | 0 | 11.4 | 114806 | 93.4% | - | 81.8 | 2.0% | 0.25 |
| deepseek-v4-pro | tight-context@1 | none | 12 | 0 | 100.0% | 100.0% (k=3) | - | 0 | 0 | 0 | 13.4 | 103793 | 86.2% | - | 110.4 | 1.5% | 0.25 |

## Paired comparisons (one variable at a time; bootstrap over tasks, 95% CI)

| fault | varied | held fixed | baseline → candidate | Δ pass rate | 95% CI | tasks differing | significant |
|---|---|---|---|---|---|---|---|
| none | harness | deepseek-flash | baseline@1 → lean@1 | -8.3 pp | [-25.0, +0.0] | 1 | no |
| none | harness | deepseek-flash | baseline@1 → tight-context@1 | +0.0 pp | [+0.0, +0.0] | 0 | no |
| none | harness | deepseek-v4-pro | baseline@1 → lean@1 | +16.7 pp | [+0.0, +50.0] | 1 | no |
| none | harness | deepseek-v4-pro | baseline@1 → tight-context@1 | +25.0 pp | [+0.0, +75.0] | 1 | no |
| none | model | baseline@1 | deepseek-flash → deepseek-v4-pro | -25.0 pp | [-75.0, +0.0] | 1 | no |
| none | model | lean@1 | deepseek-flash → deepseek-v4-pro | +0.0 pp | [-25.0, +25.0] | 2 | no |
| none | model | tight-context@1 | deepseek-flash → deepseek-v4-pro | +0.0 pp | [+0.0, +0.0] | 0 | no |

## Pass rate by category

| category | deepseek-flash / baseline@1 / none | deepseek-flash / lean@1 / none | deepseek-flash / tight-context@1 / none | deepseek-v4-pro / baseline@1 / none | deepseek-v4-pro / lean@1 / none | deepseek-v4-pro / tight-context@1 / none |
|---|---|---|---|---|---|---|
| coding | 100.0% | 100.0% | 100.0% | 0.0% | 66.7% | 100.0% |
| data | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| long-horizon | 100.0% | 66.7% | 100.0% | 100.0% | 100.0% | 100.0% |
| ops | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |

## Failures

- **hard-multi-bug** [deepseek-v4-pro / baseline@1 / none / s1] status=completed: command:python3 -m unittest -q test_hidden_inventory (-----------------------------------
Traceback (most recent call last):
  File "/workspace/test_hidden_inventory.py", lin)
- **hard-multi-bug** [deepseek-v4-pro / baseline@1 / none / s0] status=completed: command:python3 -m unittest -q test_hidden_inventory (-----------------------------------
Traceback (most recent call last):
  File "/workspace/test_hidden_inventory.py", lin)
- **hard-multi-bug** [deepseek-v4-pro / baseline@1 / none / s2] status=completed: command:python3 -m unittest -q test_hidden_inventory (-----------------------------------
Traceback (most recent call last):
  File "/workspace/test_hidden_inventory.py", lin)
- **hard-multi-bug** [deepseek-v4-pro / lean@1 / none / s2] status=completed: command:python3 -m unittest -q test_hidden_inventory (-----------------------------------
Traceback (most recent call last):
  File "/workspace/test_hidden_inventory.py", lin)
- **hard-api-migration** [deepseek-flash / lean@1 / none / s0] status=completed: command:python3 -m unittest -q tests.test_hidden_migration (---------
Traceback (most recent call last):
  File "/workspace/tests/test_hidden_migration.py", line 30, in test_no_dep)
