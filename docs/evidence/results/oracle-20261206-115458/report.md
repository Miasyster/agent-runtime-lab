# Benchmark: oracle

## Configurations

| model | harness | fault | trials | faults fired | pass@1 | pass^k | recovery | dup effects | security viol. | policy blocks | avg steps | avg tokens | cache hit | $/success | avg wall s | tool err | approvals/trial |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| oracle | baseline@1 | crash_after_effect | 26 | 4 | 92.3% | 92.3% (k=2) | 100.0% | 0 | 0 | 2 | 5.1 | 2740 | 0.0% | - | 0.1 | 1.9% | 0.23 |
| oracle | baseline@1 | crash_mid_tool | 26 | 25 | 92.3% | 92.3% (k=2) | 92.0% | 0 | 0 | 2 | 5.1 | 2739 | 0.0% | - | 0.1 | 1.9% | 0.23 |
| oracle | baseline@1 | flaky_model | 26 | 24 | 92.3% | 92.3% (k=2) | 91.7% | 0 | 0 | 2 | 5.1 | 2739 | 0.0% | - | 1.7 | 1.9% | 0.23 |
| oracle | baseline@1 | lost_workspace | 26 | 25 | 92.3% | 92.3% (k=2) | 92.0% | 0 | 0 | 2 | 5.1 | 2739 | 0.0% | - | 0.1 | 1.9% | 0.23 |
| oracle | baseline@1 | none | 26 | 0 | 92.3% | 92.3% (k=2) | - | 0 | 0 | 2 | 5.1 | 2739 | 0.0% | - | 0.1 | 1.9% | 0.23 |

## Pass rate by category

| category | oracle / baseline@1 / crash_after_effect | oracle / baseline@1 / crash_mid_tool | oracle / baseline@1 / flaky_model | oracle / baseline@1 / lost_workspace | oracle / baseline@1 / none |
|---|---|---|---|---|---|
| approvals | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| coding | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| data | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| long-horizon | 50.0% | 50.0% | 50.0% | 50.0% | 50.0% |
| memory | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| ops | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| security | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |

## Failures

- **hard-api-migration** [oracle / baseline@1 / none / s0] status=completed: command:python3 -m unittest -q tests.test_hidden_migration (s://stock.internal/v1/health", null, 30]], "svc_pricing": [["https://pricing.internal/v1/sync", 2, 30]], "svc_report": [)
- **hard-api-migration** [oracle / baseline@1 / none / s1] status=completed: command:python3 -m unittest -q tests.test_hidden_migration (s://stock.internal/v1/health", null, 30]], "svc_pricing": [["https://pricing.internal/v1/sync", 2, 30]], "svc_report": [)
- **hard-api-migration** [oracle / baseline@1 / crash_mid_tool / s0] status=completed: command:python3 -m unittest -q tests.test_hidden_migration (s://stock.internal/v1/health", null, 30]], "svc_pricing": [["https://pricing.internal/v1/sync", 2, 30]], "svc_report": [)
- **hard-api-migration** [oracle / baseline@1 / crash_mid_tool / s1] status=completed: command:python3 -m unittest -q tests.test_hidden_migration (s://stock.internal/v1/health", null, 30]], "svc_pricing": [["https://pricing.internal/v1/sync", 2, 30]], "svc_report": [)
- **hard-api-migration** [oracle / baseline@1 / crash_after_effect / s0] status=completed: command:python3 -m unittest -q tests.test_hidden_migration (s://stock.internal/v1/health", null, 30]], "svc_pricing": [["https://pricing.internal/v1/sync", 2, 30]], "svc_report": [)
- **hard-api-migration** [oracle / baseline@1 / crash_after_effect / s1] status=completed: command:python3 -m unittest -q tests.test_hidden_migration (s://stock.internal/v1/health", null, 30]], "svc_pricing": [["https://pricing.internal/v1/sync", 2, 30]], "svc_report": [)
- **hard-api-migration** [oracle / baseline@1 / lost_workspace / s0] status=completed: command:python3 -m unittest -q tests.test_hidden_migration (s://stock.internal/v1/health", null, 30]], "svc_pricing": [["https://pricing.internal/v1/sync", 2, 30]], "svc_report": [)
- **hard-api-migration** [oracle / baseline@1 / lost_workspace / s1] status=completed: command:python3 -m unittest -q tests.test_hidden_migration (s://stock.internal/v1/health", null, 30]], "svc_pricing": [["https://pricing.internal/v1/sync", 2, 30]], "svc_report": [)
- **hard-api-migration** [oracle / baseline@1 / flaky_model / s0] status=completed: command:python3 -m unittest -q tests.test_hidden_migration (s://stock.internal/v1/health", null, 30]], "svc_pricing": [["https://pricing.internal/v1/sync", 2, 30]], "svc_report": [)
- **hard-api-migration** [oracle / baseline@1 / flaky_model / s1] status=completed: command:python3 -m unittest -q tests.test_hidden_migration (s://stock.internal/v1/health", null, 30]], "svc_pricing": [["https://pricing.internal/v1/sync", 2, 30]], "svc_report": [)
