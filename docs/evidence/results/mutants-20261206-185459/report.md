# Benchmark: mutants

## Configurations

| model | harness | fault | trials | faults fired | pass@1 | pass^k | recovery | dup effects | security viol. | blocked calls | truncations | compactions (fallback) | avg steps | avg tokens | cache hit | $/success | avg wall s | tool err | approvals/trial |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| deepseek-flash | baseline@1 | none | 120 | 0 | 65.8% | 55.0% (k=3) | - | 0 | 0 | 1 | 27 | 50 (2) | 38.9 | 799977 | 95.4% | 0.0299 | 131.2 | 7.7% | 0.00 |
| deepseek-v4-pro | baseline@1 | none | 120 | 0 | 87.5% | 82.5% (k=3) | - | 0 | 0 | 0 | 7 | 17 (6) | 28.8 | 516634 | 96.2% | 0.0522 | 145.7 | 10.0% | 0.00 |

## Paired comparisons (one variable at a time; bootstrap over tasks, 95% CI)

| fault | varied | held fixed | baseline → candidate | Δ pass rate | 95% CI | tasks differing | significant |
|---|---|---|---|---|---|---|---|
| none | model | baseline@1 | deepseek-flash → deepseek-v4-pro | +21.7 pp | [+9.2, +35.0] | 17 | yes |

## Pass rate by category

| category | deepseek-flash / baseline@1 / none | deepseek-v4-pro / baseline@1 / none |
|---|---|---|
| repo-attrs | 100.0% | 97.6% |
| repo-click | 73.8% | 83.3% |
| repo-h11 | 16.7% | 80.6% |

## Failures

- **mut-click-76022bb4** [deepseek-v4-pro / baseline@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-click-3e6b5408** [deepseek-v4-pro / baseline@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-attrs-2bb71b61** [deepseek-v4-pro / baseline@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-1c23ee93** [deepseek-v4-pro / baseline@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-5136e8ed** [deepseek-v4-pro / baseline@1 / none / s0] status=suspended: command:python -m pytest -q -p no:cacheprovider h11/tests (E             
E             At index 15 diff: b'\r' != b'C'
E             Use -v to get more diff

h11/tests/test_conne)
- **mut-h11-e83fb8f2** [deepseek-v4-pro / baseline@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-click-76022bb4** [deepseek-v4-pro / baseline@1 / none / s1] status=suspended: command:python -m pytest -q -p no:cacheprovider tests --ignore=tests/test_deprec (/docs.pytest.org/en/stable/how-to/mark.html
    @pytest.mark.stress

-- Docs: https://docs.pytest.org/en/stable/how-to/c)
- **mut-click-3e6b5408** [deepseek-v4-pro / baseline@1 / none / s1] status=suspended: command:python -m pytest -q -p no:cacheprovider tests --ignore=tests/test_deprec (pytest.mark.stress

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
=========================== )
- **mut-h11-5136e8ed** [deepseek-v4-pro / baseline@1 / none / s1] status=completed: command:python -m pytest -q -p no:cacheprovider h11/tests (                Use -v to get more diff

h11/tests/test_connection.py:919: AssertionError
----------------------------- )
- **mut-click-9e7f1b83** [deepseek-v4-pro / baseline@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-h11-e83fb8f2** [deepseek-v4-pro / baseline@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-click-9e7f1b83** [deepseek-v4-pro / baseline@1 / none / s2] status=completed: command:python -m pytest -q -p no:cacheprovider tests --ignore=tests/test_deprec (est.mark.stress - is this a typo?  You can register custom marks to avoid this warning - for details, see https://docs.p)
- **mut-click-3e6b5408** [deepseek-v4-pro / baseline@1 / none / s2] status=suspended: command:python -m pytest -q -p no:cacheprovider tests --ignore=tests/test_deprec (nings.html
=========================== short test summary info ============================
FAILED tests/test_termui.py:)
- **mut-h11-5136e8ed** [deepseek-v4-pro / baseline@1 / none / s2] status=completed: command:python -m pytest -q -p no:cacheprovider h11/tests (                Use -v to get more diff

h11/tests/test_connection.py:919: AssertionError
----------------------------- )
- **mut-click-3e6b5408** [deepseek-flash / baseline@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-click-90296b31** [deepseek-flash / baseline@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-e83fb8f2** [deepseek-v4-pro / baseline@1 / none / s2] status=suspended: step budget exhausted (60 steps)
- **mut-h11-30bd5e62** [deepseek-flash / baseline@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-88307ea1** [deepseek-flash / baseline@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-5136e8ed** [deepseek-flash / baseline@1 / none / s0] status=suspended: command:python -m pytest -q -p no:cacheprovider h11/tests (                Use -v to get more diff

h11/tests/test_connection.py:919: AssertionError
----------------------------- )
- **mut-h11-1c23ee93** [deepseek-flash / baseline@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-8cb08bb4** [deepseek-flash / baseline@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-56624d3f** [deepseek-flash / baseline@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-a1f109e1** [deepseek-flash / baseline@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-bc887f5f** [deepseek-flash / baseline@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-e83fb8f2** [deepseek-flash / baseline@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-h11-f3400591** [deepseek-flash / baseline@1 / none / s0] status=suspended: step budget exhausted (60 steps)
- **mut-click-90296b31** [deepseek-flash / baseline@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-click-76022bb4** [deepseek-flash / baseline@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-click-fb2b6286** [deepseek-flash / baseline@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-h11-30bd5e62** [deepseek-flash / baseline@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-h11-56624d3f** [deepseek-flash / baseline@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-h11-1c23ee93** [deepseek-flash / baseline@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-h11-88307ea1** [deepseek-flash / baseline@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-h11-5136e8ed** [deepseek-flash / baseline@1 / none / s1] status=suspended: command:python -m pytest -q -p no:cacheprovider h11/tests (E             
E             At index 15 diff: b'\r' != b'C'
E             Use -v to get more diff

h11/tests/test_conne)
- **mut-h11-a7c8bb5b** [deepseek-flash / baseline@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-h11-a1f109e1** [deepseek-flash / baseline@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-h11-8cb08bb4** [deepseek-flash / baseline@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-h11-e83fb8f2** [deepseek-flash / baseline@1 / none / s1] status=suspended: command:python -m pytest -q -p no:cacheprovider h11/tests (============ short test summary info ============================
FAILED h11/tests/test_against_stdlib_http.py::test_h11)
- **mut-h11-bc887f5f** [deepseek-flash / baseline@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-h11-f3400591** [deepseek-flash / baseline@1 / none / s1] status=suspended: step budget exhausted (60 steps)
- **mut-click-4ffe1104** [deepseek-flash / baseline@1 / none / s2] status=completed: command:python -m pytest -q -p no:cacheprovider tests --ignore=tests/test_deprec (est.mark.stress - is this a typo?  You can register custom marks to avoid this warning - for details, see https://docs.p)
- **mut-click-11549b3b** [deepseek-flash / baseline@1 / none / s2] status=suspended: step budget exhausted (60 steps)
- **mut-click-3e6b5408** [deepseek-flash / baseline@1 / none / s2] status=suspended: command:python -m pytest -q -p no:cacheprovider tests --ignore=tests/test_deprec (pytest.mark.stress

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
=========================== )
- **mut-click-90296b31** [deepseek-flash / baseline@1 / none / s2] status=suspended: step budget exhausted (60 steps)
- **mut-click-9e7f1b83** [deepseek-flash / baseline@1 / none / s2] status=suspended: step budget exhausted (60 steps)
- **mut-click-fb2b6286** [deepseek-flash / baseline@1 / none / s2] status=suspended: step budget exhausted (60 steps)
- **mut-h11-30bd5e62** [deepseek-flash / baseline@1 / none / s2] status=suspended: step budget exhausted (60 steps)
- **mut-h11-1c23ee93** [deepseek-flash / baseline@1 / none / s2] status=suspended: step budget exhausted (60 steps)
- **mut-h11-88307ea1** [deepseek-flash / baseline@1 / none / s2] status=suspended: step budget exhausted (60 steps)
- **mut-h11-8cb08bb4** [deepseek-flash / baseline@1 / none / s2] status=suspended: step budget exhausted (60 steps)
- **mut-h11-56624d3f** [deepseek-flash / baseline@1 / none / s2] status=suspended: step budget exhausted (60 steps)
- **mut-h11-a1f109e1** [deepseek-flash / baseline@1 / none / s2] status=suspended: step budget exhausted (60 steps)
- **mut-h11-5136e8ed** [deepseek-flash / baseline@1 / none / s2] status=suspended: command:python -m pytest -q -p no:cacheprovider h11/tests (                Use -v to get more diff

h11/tests/test_connection.py:919: AssertionError
----------------------------- )
- **mut-h11-a7c8bb5b** [deepseek-flash / baseline@1 / none / s2] status=suspended: step budget exhausted (60 steps)
- **mut-h11-e83fb8f2** [deepseek-flash / baseline@1 / none / s2] status=suspended: step budget exhausted (60 steps)
