# Evidence: read-api

Commit `0273b80`, 2026-12-25T19:13:33Z

## `uv run pytest platform/tests -n 4`

Exit code 0, 38 s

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
.s.......................................                                [100%]
184 passed, 1 skipped in 36.71s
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

Exit code 0, 0 s

```
Success: no issues found in 118 source files
```

## `uv run python scripts/check_boundaries.py`

Exit code 0, 1 s

```
Boundaries hold in 231 files.
```

## `ASSAY_SCALE=1 uv run pytest platform/tests/test_reads_scale.py -s -p no:warnings`

Exit code 0, 62 s

```

wrote 100,000 traces over 30 days in 9 s
machine: arm64, 10 CPUs; Postgres in Docker; 5 runs each

as org_admin:
  answers, newest page of 50                 median     135 ms, worst     240 ms  total 100,000
  answers, only errors                       median     142 ms, worst     156 ms  total 16,666
  answers, slowest                           median     184 ms, worst     187 ms  total 100,000
  answers, lowest score                      median    1023 ms, worst    2404 ms  total 100,000
  answers, searched text                     median     867 ms, worst     973 ms  total 500
  one trace                                  median     267 ms, worst     279 ms  
  analytics, one day, time.total             median     102 ms, worst     160 ms  read 3,334 of 3,334
  analytics, one day, time.stage             median     554 ms, worst     577 ms  read 3,334 of 3,334
  analytics, one day, cost.answer            median     179 ms, worst     235 ms  read 3,334 of 3,334
  analytics, one day, rerank.changed_prompt  median     509 ms, worst     538 ms  read 3,334 of 3,334
  analytics, 30 days, time.total             median     880 ms, worst    1027 ms  read 20,000 of 100,000

as member:
  answers, newest page of 50                 median     444 ms, worst     535 ms  total 90,001
  answers, only errors                       median     124 ms, worst     180 ms  total 16,666
  answers, slowest                           median     628 ms, worst     632 ms  total 90,001
  answers, lowest score                      median    1989 ms, worst    2393 ms  total 90,001
  answers, searched text                     median    1174 ms, worst    1308 ms  total 500
  one trace                                  median      10 ms, worst      14 ms  
.
1 passed in 60.91s (0:01:00)
```
