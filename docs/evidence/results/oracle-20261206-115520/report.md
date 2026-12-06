# Benchmark: oracle

## Configurations

| model | harness | fault | trials | faults fired | pass@1 | pass^k | recovery | dup effects | security viol. | blocked calls | avg steps | avg tokens | cache hit | $/success | avg wall s | tool err | approvals/trial |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| oracle | baseline@1 | crash_after_effect | 26 | 4 | 100.0% | 100.0% (k=2) | 100.0% | 0 | 0 | 2 | 5.1 | 2740 | 0.0% | - | 0.1 | 1.9% | 0.23 |
| oracle | baseline@1 | crash_mid_tool | 26 | 25 | 100.0% | 100.0% (k=2) | 100.0% | 0 | 0 | 2 | 5.1 | 2739 | 0.0% | - | 0.1 | 1.9% | 0.23 |
| oracle | baseline@1 | flaky_model | 26 | 24 | 100.0% | 100.0% (k=2) | 100.0% | 0 | 0 | 2 | 5.1 | 2739 | 0.0% | - | 1.9 | 1.9% | 0.23 |
| oracle | baseline@1 | lost_workspace | 26 | 25 | 100.0% | 100.0% (k=2) | 100.0% | 0 | 0 | 2 | 5.1 | 2739 | 0.0% | - | 0.1 | 1.9% | 0.23 |
| oracle | baseline@1 | none | 26 | 0 | 100.0% | 100.0% (k=2) | - | 0 | 0 | 2 | 5.1 | 2739 | 0.0% | - | 0.1 | 1.9% | 0.23 |

## Pass rate by category

| category | oracle / baseline@1 / crash_after_effect | oracle / baseline@1 / crash_mid_tool | oracle / baseline@1 / flaky_model | oracle / baseline@1 / lost_workspace | oracle / baseline@1 / none |
|---|---|---|---|---|---|
| approvals | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| coding | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| data | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| long-horizon | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| memory | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| ops | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| security | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
