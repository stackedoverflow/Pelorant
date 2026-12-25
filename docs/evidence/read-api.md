# Evidence: read-api

Commit `f78f8e8` with uncommitted changes, 2026-12-25T19:18:18Z

## `uv run pytest platform/tests -n 4`

Exit code 0, 105 s

```
/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/read-api/.venv/lib/python3.14/site-packages/pytest_asyncio/plugin.py:306: PytestDeprecationWarning: The configuration option "asyncio_default_fixture_loop_scope" is unset.
The event loop scope for asynchronous fixtures will default to the fixture scope. Future versions of pytest-asyncio will default the loop scope for asynchronous fixtures to "function" scope. Set the default fixture loop scope explicitly in order to avoid unexpected behavior in the future. Valid fixture loop scopes are: "function", "class", "module", "package", "session". Set it to "fixture-scope" to keep the current behavior.

  warnings.warn(PytestDeprecationWarning(_DEFAULT_FIXTURE_LOOP_SCOPE_UNSET))
/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/read-api/.venv/lib/python3.14/site-packages/pytest_asyncio/plugin.py:306: PytestDeprecationWarning: The configuration option "asyncio_default_fixture_loop_scope" is unset.
The event loop scope for asynchronous fixtures will default to the fixture scope. Future versions of pytest-asyncio will default the loop scope for asynchronous fixtures to "function" scope. Set the default fixture loop scope explicitly in order to avoid unexpected behavior in the future. Valid fixture loop scopes are: "function", "class", "module", "package", "session". Set it to "fixture-scope" to keep the current behavior.

  warnings.warn(PytestDeprecationWarning(_DEFAULT_FIXTURE_LOOP_SCOPE_UNSET))
/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/read-api/.venv/lib/python3.14/site-packages/pytest_asyncio/plugin.py:306: PytestDeprecationWarning: The configuration option "asyncio_default_fixture_loop_scope" is unset.
The event loop scope for asynchronous fixtures will default to the fixture scope. Future versions of pytest-asyncio will default the loop scope for asynchronous fixtures to "function" scope. Set the default fixture loop scope explicitly in order to avoid unexpected behavior in the future. Valid fixture loop scopes are: "function", "class", "module", "package", "session". Set it to "fixture-scope" to keep the current behavior.

  warnings.warn(PytestDeprecationWarning(_DEFAULT_FIXTURE_LOOP_SCOPE_UNSET))
/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/read-api/.venv/lib/python3.14/site-packages/pytest_asyncio/plugin.py:306: PytestDeprecationWarning: The configuration option "asyncio_default_fixture_loop_scope" is unset.
The event loop scope for asynchronous fixtures will default to the fixture scope. Future versions of pytest-asyncio will default the loop scope for asynchronous fixtures to "function" scope. Set the default fixture loop scope explicitly in order to avoid unexpected behavior in the future. Valid fixture loop scopes are: "function", "class", "module", "package", "session". Set it to "fixture-scope" to keep the current behavior.

  warnings.warn(PytestDeprecationWarning(_DEFAULT_FIXTURE_LOOP_SCOPE_UNSET))
/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/read-api/.venv/lib/python3.14/site-packages/pytest_asyncio/plugin.py:306: PytestDeprecationWarning: The configuration option "asyncio_default_fixture_loop_scope" is unset.
The event loop scope for asynchronous fixtures will default to the fixture scope. Future versions of pytest-asyncio will default the loop scope for asynchronous fixtures to "function" scope. Set the default fixture loop scope explicitly in order to avoid unexpected behavior in the future. Valid fixture loop scopes are: "function", "class", "module", "package", "session". Set it to "fixture-scope" to keep the current behavior.

  warnings.warn(PytestDeprecationWarning(_DEFAULT_FIXTURE_LOOP_SCOPE_UNSET))
bringing up nodes...
bringing up nodes...

........................................................................ [ 38%]
........................................................................ [ 77%]
..s.......................................                               [100%]
185 passed, 1 skipped in 101.86s (0:01:41)
```

## `uv run ruff check .`

Exit code 0, 0 s

```
All checks passed!
```

## `uv run ruff format --check .`

Exit code 0, 0 s

```
155 files already formatted
```

## `uv run mypy evals platform`

Exit code 0, 2 s

```
Success: no issues found in 118 source files
```

## `uv run python scripts/check_boundaries.py`

Exit code 0, 0 s

```
Boundaries hold in 231 files.
```

## `ASSAY_SCALE=1 uv run pytest platform/tests/test_reads_scale.py -s -p no:warnings`

Exit code 0, 122 s

```

wrote 100,000 traces over 30 days in 14 s
machine: arm64, 10 CPUs; Postgres in Docker; 5 runs each

as org_admin:
  answers, newest page of 50                 median     235 ms, worst     381 ms  total 100,000
  answers, only errors                       median     251 ms, worst     273 ms  total 16,666
  answers, slowest                           median     341 ms, worst     387 ms  total 100,000
  answers, lowest score                      median    2877 ms, worst    5878 ms  total 100,000
  answers, searched text                     median    2172 ms, worst    2331 ms  total 500
  one trace                                  median     614 ms, worst     739 ms  
  analytics, one day, time.total             median     192 ms, worst     255 ms  read 3,334 of 3,334
  analytics, one day, time.stage             median     771 ms, worst    1190 ms  read 3,334 of 3,334
  analytics, one day, cost.answer            median     338 ms, worst     459 ms  read 3,334 of 3,334
  analytics, one day, rerank.changed_prompt  median     886 ms, worst     951 ms  read 3,334 of 3,334
  analytics, 30 days, time.total             median    1589 ms, worst    1932 ms  read 20,000 of 100,000

as member:
  answers, newest page of 50                 median    1133 ms, worst    1303 ms  total 90,001
  answers, only errors                       median     361 ms, worst     456 ms  total 16,666
  answers, slowest                           median    1573 ms, worst    2061 ms  total 90,001
  answers, lowest score                      median    3379 ms, worst    3995 ms  total 90,001
  answers, searched text                     median    1928 ms, worst    2215 ms  total 500
  one trace                                  median      32 ms, worst      45 ms  
.
1 passed in 118.84s (0:01:58)
```
