# Evidence: gate

Commit `e81d87f` with uncommitted changes, 2026-12-25T14:03:36Z

## `uv run pytest evals/tests/gate evals/tests/gate_check evals/tests/test_gates_agree.py -n 3`

Exit code 0, 75 s

```
/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/gate-a/.venv/lib/python3.14/site-packages/pytest_asyncio/plugin.py:306: PytestDeprecationWarning: The configuration option "asyncio_default_fixture_loop_scope" is unset.
The event loop scope for asynchronous fixtures will default to the fixture scope. Future versions of pytest-asyncio will default the loop scope for asynchronous fixtures to "function" scope. Set the default fixture loop scope explicitly in order to avoid unexpected behavior in the future. Valid fixture loop scopes are: "function", "class", "module", "package", "session". Set it to "fixture-scope" to keep the current behavior.

  warnings.warn(PytestDeprecationWarning(_DEFAULT_FIXTURE_LOOP_SCOPE_UNSET))
/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/gate-a/.venv/lib/python3.14/site-packages/pytest_asyncio/plugin.py:306: PytestDeprecationWarning: The configuration option "asyncio_default_fixture_loop_scope" is unset.
The event loop scope for asynchronous fixtures will default to the fixture scope. Future versions of pytest-asyncio will default the loop scope for asynchronous fixtures to "function" scope. Set the default fixture loop scope explicitly in order to avoid unexpected behavior in the future. Valid fixture loop scopes are: "function", "class", "module", "package", "session". Set it to "fixture-scope" to keep the current behavior.

  warnings.warn(PytestDeprecationWarning(_DEFAULT_FIXTURE_LOOP_SCOPE_UNSET))
/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/gate-a/.venv/lib/python3.14/site-packages/pytest_asyncio/plugin.py:306: PytestDeprecationWarning: The configuration option "asyncio_default_fixture_loop_scope" is unset.
The event loop scope for asynchronous fixtures will default to the fixture scope. Future versions of pytest-asyncio will default the loop scope for asynchronous fixtures to "function" scope. Set the default fixture loop scope explicitly in order to avoid unexpected behavior in the future. Valid fixture loop scopes are: "function", "class", "module", "package", "session". Set it to "fixture-scope" to keep the current behavior.

  warnings.warn(PytestDeprecationWarning(_DEFAULT_FIXTURE_LOOP_SCOPE_UNSET))
/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/gate-a/.venv/lib/python3.14/site-packages/pytest_asyncio/plugin.py:306: PytestDeprecationWarning: The configuration option "asyncio_default_fixture_loop_scope" is unset.
The event loop scope for asynchronous fixtures will default to the fixture scope. Future versions of pytest-asyncio will default the loop scope for asynchronous fixtures to "function" scope. Set the default fixture loop scope explicitly in order to avoid unexpected behavior in the future. Valid fixture loop scopes are: "function", "class", "module", "package", "session". Set it to "fixture-scope" to keep the current behavior.

  warnings.warn(PytestDeprecationWarning(_DEFAULT_FIXTURE_LOOP_SCOPE_UNSET))
bringing up nodes...
bringing up nodes...

........................................................................ [ 33%]
........................................................................ [ 66%]
.......................................................................  [100%]
215 passed in 75.00s (0:01:14)
```

## `uv run ruff check .`

Exit code 0, 1 s

```
All checks passed!
```

## `uv run ruff format --check .`

Exit code 0, 0 s

```
128 files already formatted
```

## `uv run mypy evals platform`

Exit code 0, 0 s

```
Success: no issues found in 96 source files
```

## `uv run python scripts/check_boundaries.py`

Exit code 0, 0 s

```
Boundaries hold in 132 files.
```

## `scripts/heavy uv run pelorant validate-gate --quick --fresh --out .data/evidence/gate-quick.json`

Exit code 0, 36 s

```
done gain_5/1
done gain_5/2
done gain_5/3
done gain_5/4
done gain_5/5
done gain_5/6
done gain_5/7
done gain_10/0
done gain_10/1
done gain_10/2
done gain_10/3
done gain_10/4
done gain_10/5
done gain_10/6
done gain_10/7
scenario                  units          promote        roll back     t-test control  median
identical_improve           300      0.1 ±0.0 ok      0.1 ±0.0 ok    5.7 ±0.4 BROKEN     200
identical_improve           900      0.2 ±0.1 ok      0.2 ±0.1 ok    9.6 ±0.5 BROKEN     500
identical_improve          2000      0.4 ±0.1 ok      0.5 ±0.1 ok   12.9 ±0.5 BROKEN     800
identical_improve          4000      0.6 ±0.1 ok      0.6 ±0.1 ok   15.4 ±0.6 BROKEN    1500
identical_improve_group     300      0.0 ±0.0 ok      0.1 ±0.0 ok    3.3 ±0.3 BROKEN     100
identical_improve_group     900      0.1 ±0.0 ok      0.2 ±0.1 ok    7.2 ±0.4 BROKEN     400
identical_improve_group    2000      0.2 ±0.1 ok      0.2 ±0.1 ok   10.8 ±0.5 BROKEN     800
identical_improve_group    4000      0.4 ±0.1 ok      0.3 ±0.1 ok   13.4 ±0.5 BROKEN    1300
margin_no_worse             300      0.1 ±0.1 ok      0.1 ±0.1 ok    5.3 ±0.4 BROKEN     300
margin_no_worse             900      0.3 ±0.1 ok      0.3 ±0.1 ok    9.6 ±0.5 BROKEN     300
margin_no_worse            2000      0.4 ±0.1 ok      0.4 ±0.1 ok   13.4 ±0.5 BROKEN     500
margin_no_worse            4000      0.4 ±0.1 ok      0.5 ±0.1 ok   16.0 ±0.6 BROKEN     800
margin_group                300      0.1 ±0.0 ok         0.1 ±0.0    5.4 ±0.4 BROKEN     200
margin_group                900      0.3 ±0.1 ok         0.1 ±0.1    9.8 ±0.5 BROKEN     500
margin_group               2000      0.4 ±0.1 ok         0.2 ±0.1   12.6 ±0.5 BROKEN     500
margin_group               4000      0.5 ±0.1 ok         0.2 ±0.1   15.4 ±0.6 BROKEN     600
identical_no_worse          300         8.1 ±0.4      0.0 ±0.0 ok          50.4 ±0.8     300
identical_no_worse          900        48.2 ±0.8      0.0 ±0.0 ok          92.8 ±0.4     600
identical_no_worse         2000        93.5 ±0.4      0.0 ±0.0 ok          99.8 ±0.1     900
identical_no_worse         4000       100.0 ±0.0      0.0 ±0.0 ok         100.0 ±0.0    1000
harmed_group                300      0.0 ±0.0 ok        28.6 ±0.7        0.0 ±0.0 ok     300
harmed_group                900      0.0 ±0.0 ok        95.7 ±0.3        0.0 ±0.0 ok     500
harmed_group               2000      0.0 ±0.0 ok       100.0 ±0.0        0.0 ±0.0 ok     500
harmed_group               4000      0.0 ±0.0 ok       100.0 ±0.0        0.0 ±0.0 ok     500
gain_1                      300         0.2 ±0.1         0.1 ±0.0           9.5 ±0.5     200
gain_1                      900         0.7 ±0.1         0.1 ±0.1          20.0 ±0.6     400
gain_1                     2000         2.1 ±0.2         0.2 ±0.1          32.5 ±0.7    1100
gain_1                     4000         5.0 ±0.3         0.2 ±0.1          48.0 ±0.8    2300
gain_2                      300         0.9 ±0.1         0.0 ±0.0          17.5 ±0.6     200
gain_2                      900         4.2 ±0.3         0.0 ±0.0          38.0 ±0.8     600
gain_2                     2000        13.5 ±0.5         0.0 ±0.0          63.6 ±0.8    1300
gain_2                     4000        36.0 ±0.8         0.0 ±0.0          87.5 ±0.5    2500
gain_5                      300         7.8 ±0.4         0.0 ±0.0          56.1 ±0.8     300
gain_5                      900        52.1 ±0.8         0.0 ±0.0          94.3 ±0.4     600
gain_5                     2000        95.7 ±0.3         0.0 ±0.0          99.9 ±0.0     900
gain_5                     4000       100.0 ±0.0         0.0 ±0.0         100.0 ±0.0     900
gain_10                     300        71.2 ±0.7         0.0 ±0.0          98.3 ±0.2     200
gain_10                     900       100.0 ±0.0         0.0 ±0.0         100.0 ±0.0     300
gain_10                    2000       100.0 ±0.0         0.0 ±0.0         100.0 ±0.0     300
gain_10                    4000       100.0 ±0.0         0.0 ±0.0         100.0 ±0.0     300
Real engine agrees with the simulation on 30 of 30 runs.
Every promise held: True.
The t-test control failed clearly: True.
Run file: .data/evidence/gate-quick.json (20 s of simulation)
```
