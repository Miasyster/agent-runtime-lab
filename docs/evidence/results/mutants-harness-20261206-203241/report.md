# Benchmark: mutants-harness

## Configurations

| model | harness | fault | trials | faults fired | pass@1 | pass^k | recovery | dup effects | security viol. | blocked calls | truncations | compactions (fallback) | avg steps | avg tokens | cache hit | $/success | avg wall s | tool err | approvals/trial |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| deepseek-flash | baseline@1 | none | 80 | 0 | 68.8% | 60.0% (k=2) | - | 0 | 0 | 1 | 22 | 35 (5) | 38.6 | 798058 | 95.1% | 0.0288 | 124.9 | 5.1% | 0.00 |
| deepseek-flash | lean@1 | none | 80 | 0 | 66.2% | 57.5% (k=2) | - | 0 | 0 | 3 | 23 | 42 (1) | 41.1 | 846650 | 95.0% | 0.0325 | 131.8 | 5.6% | 0.00 |
| deepseek-flash | tight-context@1 | none | 80 | 0 | 46.2% | 42.5% (k=2) | - | 0 | 0 | 3 | 1 | 370 (9) | 46.0 | 393020 | 83.4% | 0.0633 | 165.2 | 8.9% | 0.00 |

## Paired comparisons (one variable at a time; bootstrap over tasks, 95% CI)

| fault | varied | held fixed | baseline → candidate | Δ pass rate | 95% CI | tasks differing | significant |
|---|---|---|---|---|---|---|---|
| none | harness | deepseek-flash | baseline@1 → lean@1 | -2.5 pp | [-12.5, +6.2] | 10 | no |
| none | harness | deepseek-flash | baseline@1 → tight-context@1 | -22.5 pp | [-35.0, -11.2] | 16 | yes |

## Pass rate by category

| category | deepseek-flash / baseline@1 / none | deepseek-flash / lean@1 / none | deepseek-flash / tight-context@1 / none |
|---|---|---|---|
| repo-attrs | 96.4% | 100.0% | 82.1% |
| repo-click | 78.6% | 67.9% | 42.9% |
| repo-h11 | 25.0% | 25.0% | 8.3% |

## Failures

- **mut-click-4ffe1104** [deepseek-flash / baseline@1 / none / s0] status=completed: command:python -m pytest -q -p no:cacheprovider tests --ignore=tests/test_deprec (est.mark.stress - is this a typo?  You can register custom marks to avoid this warning - for details, see https://docs.p)
- **mut-attrs-df615c45** [deepseek-flash / baseline@1 / none / s0] status=suspended: command:python -m pytest -q -p no:cacheprovider tests (y:448: ValueError
=========================== short test summary info ============================
FAILED tests/test_val)
- **mut-click-3e6b5408** [deepseek-flash / baseline@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-click-90296b31** [deepseek-flash / baseline@1 / none / s0] status=suspended: command:python -m pytest -q -p no:cacheprovider tests --ignore=tests/test_deprec (...
FAILED tests/test_termui.py::test_progressbar_format_eta[90-00:01:30] - Asser...
FAILED tests/test_termui.py::test_p)
- **mut-h11-30bd5e62** [deepseek-flash / baseline@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-5136e8ed** [deepseek-flash / baseline@1 / none / s0] status=suspended: command:python -m pytest -q -p no:cacheprovider h11/tests (E             
E             At index 15 diff: b'\r' != b'C'
E             Use -v to get more diff

h11/tests/test_conne)
- **mut-h11-56624d3f** [deepseek-flash / baseline@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-1c23ee93** [deepseek-flash / baseline@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-bc887f5f** [deepseek-flash / baseline@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-a7c8bb5b** [deepseek-flash / baseline@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-e83fb8f2** [deepseek-flash / baseline@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-a1f109e1** [deepseek-flash / baseline@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-88307ea1** [deepseek-flash / baseline@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-f3400591** [deepseek-flash / baseline@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-8cb08bb4** [deepseek-flash / baseline@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-click-90296b31** [deepseek-flash / baseline@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-click-3e6b5408** [deepseek-flash / baseline@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-click-9e7f1b83** [deepseek-flash / baseline@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-h11-1c23ee93** [deepseek-flash / baseline@1 / none / s1] status=suspended: command:python -m pytest -q -p no:cacheprovider h11/tests (0
>       raw_items = headers._full_items
E       AttributeError: 'list' object has no attribute '_full_items'

h11/_wri)
- **mut-h11-30bd5e62** [deepseek-flash / baseline@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-h11-5136e8ed** [deepseek-flash / baseline@1 / none / s1] status=suspended: command:python -m pytest -q -p no:cacheprovider h11/tests (                Use -v to get more diff

h11/tests/test_connection.py:919: AssertionError
----------------------------- )
- **mut-h11-e83fb8f2** [deepseek-flash / baseline@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-h11-f3400591** [deepseek-flash / baseline@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-h11-bc887f5f** [deepseek-flash / baseline@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-h11-8cb08bb4** [deepseek-flash / baseline@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-click-3e6b5408** [deepseek-flash / lean@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-click-90296b31** [deepseek-flash / lean@1 / none / s0] status=suspended: command:python -m pytest -q -p no:cacheprovider tests --ignore=tests/test_deprec (...
FAILED tests/test_termui.py::test_progressbar_format_eta[90-00:01:30] - Asser...
FAILED tests/test_termui.py::test_p)
- **mut-click-d81a2c12** [deepseek-flash / lean@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-click-fb2b6286** [deepseek-flash / lean@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-click-d14d17dd** [deepseek-flash / lean@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-1c23ee93** [deepseek-flash / lean@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-5136e8ed** [deepseek-flash / lean@1 / none / s0] status=suspended: command:python -m pytest -q -p no:cacheprovider h11/tests (E             
E             At index 15 diff: b'\r' != b'C'
E             Use -v to get more diff

h11/tests/test_conne)
- **mut-h11-56624d3f** [deepseek-flash / lean@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-30bd5e62** [deepseek-flash / lean@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-8cb08bb4** [deepseek-flash / lean@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-a7c8bb5b** [deepseek-flash / lean@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-bc887f5f** [deepseek-flash / lean@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-f3400591** [deepseek-flash / lean@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-e83fb8f2** [deepseek-flash / lean@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-a1f109e1** [deepseek-flash / lean@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-click-90296b31** [deepseek-flash / lean@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-h11-1c23ee93** [deepseek-flash / lean@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-click-9e7f1b83** [deepseek-flash / lean@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-click-d81a2c12** [deepseek-flash / lean@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-h11-56624d3f** [deepseek-flash / lean@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-h11-30bd5e62** [deepseek-flash / lean@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-click-fb2b6286** [deepseek-flash / lean@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-h11-88307ea1** [deepseek-flash / lean@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-h11-5136e8ed** [deepseek-flash / lean@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-h11-8cb08bb4** [deepseek-flash / lean@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-h11-f3400591** [deepseek-flash / lean@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-h11-a1f109e1** [deepseek-flash / lean@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-attrs-2bbc6928** [deepseek-flash / tight-context@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-attrs-2bb71b61** [deepseek-flash / tight-context@1 / none / s0] status=suspended: command:python -m pytest -q -p no:cacheprovider tests (          for i in val
                ]
E               TypeError: Coordinates.__new__() missing 1 required positional )
- **mut-click-3e6b5408** [deepseek-flash / tight-context@1 / none / s0] status=suspended: command:python -m pytest -q -p no:cacheprovider tests --ignore=tests/test_deprec (nings.html
=========================== short test summary info ============================
FAILED tests/test_termui.py:)
- **mut-click-76022bb4** [deepseek-flash / tight-context@1 / none / s0] status=suspended: command:python -m pytest -q -p no:cacheprovider tests --ignore=tests/test_deprec (/docs.pytest.org/en/stable/how-to/mark.html
    @pytest.mark.stress

-- Docs: https://docs.pytest.org/en/stable/how-to/c)
- **mut-click-90296b31** [deepseek-flash / tight-context@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-click-fb2b6286** [deepseek-flash / tight-context@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-1c23ee93** [deepseek-flash / tight-context@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-click-9e7f1b83** [deepseek-flash / tight-context@1 / none / s0] status=suspended: command:python -m pytest -q -p no:cacheprovider tests --ignore=tests/test_deprec (erate-3]
FAILED tests/test_termui.py::test_progressbar_lands_on_final_position[iterate-7]
FAILED tests/test_termui.py::t)
