# Evidence: ingest

Commit `7118d0e`, 2026-12-25T20:32:23Z

## `uv run pytest platform/tests -n 4`

Exit code 0, 101 s

```
/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/ingest/.venv/lib/python3.14/site-packages/pytest_asyncio/plugin.py:306: PytestDeprecationWarning: The configuration option "asyncio_default_fixture_loop_scope" is unset.
The event loop scope for asynchronous fixtures will default to the fixture scope. Future versions of pytest-asyncio will default the loop scope for asynchronous fixtures to "function" scope. Set the default fixture loop scope explicitly in order to avoid unexpected behavior in the future. Valid fixture loop scopes are: "function", "class", "module", "package", "session". Set it to "fixture-scope" to keep the current behavior.

  warnings.warn(PytestDeprecationWarning(_DEFAULT_FIXTURE_LOOP_SCOPE_UNSET))
/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/ingest/.venv/lib/python3.14/site-packages/pytest_asyncio/plugin.py:306: PytestDeprecationWarning: The configuration option "asyncio_default_fixture_loop_scope" is unset.
The event loop scope for asynchronous fixtures will default to the fixture scope. Future versions of pytest-asyncio will default the loop scope for asynchronous fixtures to "function" scope. Set the default fixture loop scope explicitly in order to avoid unexpected behavior in the future. Valid fixture loop scopes are: "function", "class", "module", "package", "session". Set it to "fixture-scope" to keep the current behavior.

  warnings.warn(PytestDeprecationWarning(_DEFAULT_FIXTURE_LOOP_SCOPE_UNSET))
/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/ingest/.venv/lib/python3.14/site-packages/pytest_asyncio/plugin.py:306: PytestDeprecationWarning: The configuration option "asyncio_default_fixture_loop_scope" is unset.
The event loop scope for asynchronous fixtures will default to the fixture scope. Future versions of pytest-asyncio will default the loop scope for asynchronous fixtures to "function" scope. Set the default fixture loop scope explicitly in order to avoid unexpected behavior in the future. Valid fixture loop scopes are: "function", "class", "module", "package", "session". Set it to "fixture-scope" to keep the current behavior.

  warnings.warn(PytestDeprecationWarning(_DEFAULT_FIXTURE_LOOP_SCOPE_UNSET))
/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/ingest/.venv/lib/python3.14/site-packages/pytest_asyncio/plugin.py:306: PytestDeprecationWarning: The configuration option "asyncio_default_fixture_loop_scope" is unset.
The event loop scope for asynchronous fixtures will default to the fixture scope. Future versions of pytest-asyncio will default the loop scope for asynchronous fixtures to "function" scope. Set the default fixture loop scope explicitly in order to avoid unexpected behavior in the future. Valid fixture loop scopes are: "function", "class", "module", "package", "session". Set it to "fixture-scope" to keep the current behavior.

  warnings.warn(PytestDeprecationWarning(_DEFAULT_FIXTURE_LOOP_SCOPE_UNSET))
/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/ingest/.venv/lib/python3.14/site-packages/pytest_asyncio/plugin.py:306: PytestDeprecationWarning: The configuration option "asyncio_default_fixture_loop_scope" is unset.
The event loop scope for asynchronous fixtures will default to the fixture scope. Future versions of pytest-asyncio will default the loop scope for asynchronous fixtures to "function" scope. Set the default fixture loop scope explicitly in order to avoid unexpected behavior in the future. Valid fixture loop scopes are: "function", "class", "module", "package", "session". Set it to "fixture-scope" to keep the current behavior.

  warnings.warn(PytestDeprecationWarning(_DEFAULT_FIXTURE_LOOP_SCOPE_UNSET))
bringing up nodes...
bringing up nodes...

........................................................................ [ 34%]
........................................................................ [ 69%]
...............................................................          [100%]
=============================== warnings summary ===============================
platform/tests/test_ingest_api.py: 26 warnings
platform/tests/test_ingest_store_failures.py: 10 warnings
platform/tests/test_ingest_end_to_end.py: 1 warning
platform/tests/test_ingest_worker.py: 16 warnings
  /Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/ingest/platform/src/pelorant_platform/store/vectors.py:75: UserWarning: Api key is used with an insecure connection.
    self._client = AsyncQdrantClient(

platform/tests/test_ingest_api.py: 5 warnings
platform/tests/test_ingest_end_to_end.py: 1 warning
platform/tests/test_ingest_worker.py: 13 warnings
  /Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/ingest/platform/tests/ingest_support.py:123: UserWarning: Api key is used with an insecure connection.
    return QdrantClient(url=QDRANT, api_key=settings.secret("qdrant_key"), check_compatibility=False)

platform/tests/test_scope.py::test_only_verification_code_issues_scopes_and_only_workers_act_as_the_system
platform/tests/test_ingest_worker.py::test_a_killed_build_finishes_and_embeds_nothing_twice_stubbed[index:second-batch]
platform/tests/test_ingest_worker.py::test_a_killed_purge_finishes_with_the_same_numbers_stubbed[purge:check]
platform/tests/test_isolation.py::test_a_missing_scope_returns_no_rows_and_accepts_no_writes
  /Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/ingest/platform/tests/ingest_support.py:115: UserWarning: Api key is used with an insecure connection.
    QdrantClient(

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
207 passed, 76 warnings in 99.09s (0:01:39)
```

## `uv run ruff check .`

Exit code 0, 0 s

```
All checks passed!
```

## `uv run ruff format --check .`

Exit code 0, 1 s

```
170 files already formatted
```

## `uv run mypy evals platform`

Exit code 0, 2 s

```
Success: no issues found in 133 source files
```

## `uv run python scripts/check_boundaries.py`

Exit code 0, 0 s

```
Boundaries hold in 246 files.
```

## `uv run python -m pelorant_platform.store.lint`

Exit code 0, 1 s

```
Qdrant is used only in store/, and every call takes a tenant.
```

## `docker compose config --quiet`

Exit code 0, 0 s

```

```

## `uv run python platform/tests/ingest_measure.py`

Exit code 0, 371 s

```
machine: Darwin arm64
documents: 56, passages: 361
characters in no passage: 0
documents with problems: 0
lowest words shared with the plain parser: 10000 bp
seconds per document, median and slowest: 5.7, 13.1
highest peak memory of a parser process: 2018918400 bytes
quoted versions with no PDF: 0
evidence quotes: {'total': 741, 'as_written': 645, 'without_outer_bars': 740, 'inside_one_passage': 740}
fact quotes: {'total': 1121, 'as_written': 1004, 'without_outer_bars': 1120, 'inside_one_passage': 1120}
not inside one passage: signal-maintenance/SM-110.v2.pdf: 1. Close the road with the traffic controller. 2. Isolate the machine at its switch. 3. Pr
```

## `scripts/heavy docker build -q -f platform/Dockerfile -t ingest-test-platform .`

Exit code 0, 117 s

```
heavy: waiting for process 44570
heavy: waiting for process 44570
heavy: waiting for process 44570
heavy: waiting for process 44570
sha256:5aabc59fd348150ebaca11cc6e57911d690010008b075268350c23714104c129
```

## `docker image inspect ingest-test-platform --format 'image size: {{.Size}} bytes'`

Exit code 0, 0 s

```
image size: 3121810819 bytes
```

## `docker run --rm --name ingest-test-parse --network none --memory 4g --tmpfs /tmp:size=256m -v "$PWD/fixtures/build/halden-rail:/fixtures:ro" -v "$PWD/platform/tests/ingest_measure_container.py:/measure.py:ro" ingest-test-platform python /measure.py`

Exit code 0, 51 s

```
hr-policy/AWAY.v1.pdf: 13.6 s, parser peak 1350926336 bytes, 638 words, problems 0
hr-policy/SICK.v1.pdf: 10.9 s, parser peak 1542025216 bytes, 866 words, problems 0
signal-maintenance/SM-101.v1.pdf: 12.9 s, parser peak 1528995840 bytes, 760 words, problems 0
signal-maintenance/SM-101.v2.pdf: 12.9 s, parser peak 1529679872 bytes, 810 words, problems 0
page image: 0.3 s, 302218 bytes
container memory peak: 2246443008 bytes
```
