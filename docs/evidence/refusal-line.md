# Evidence: refusal-line

Commit `a637695`, 2026-12-26T06:43:15Z

## `uv run python -c "import json;[print(f\"{r['name']:24} runs {r['runs']}  clear {r['clear']:5} ({r['clear_share']:.2%}, 95% {r['clear_share_lower']:.2%} to {r['clear_share_upper']:.2%})  a line helps: {r['a_line_helps']}\") for r in json.load(open('evals/runs/refusal-line/false-clear.json'))['results']]"`

Exit code 0, 1 s

```
neutral_60               runs 2000  clear    63 (3.15%, 95% 2.47% to 4.01%)  a line helps: False
neutral_240              runs 2000  clear    60 (3.00%, 95% 2.34% to 3.84%)  a line helps: False
neutral_900              runs 2000  clear    72 (3.60%, 95% 2.87% to 4.51%)  a line helps: False
neutral_240_even         runs 2000  clear    75 (3.75%, 95% 3.00% to 4.68%)  a line helps: False
neutral_240_few_scores   runs 2000  clear    64 (3.20%, 95% 2.51% to 4.07%)  a line helps: False
neutral_units            runs 2000  clear    52 (2.60%, 95% 1.99% to 3.39%)  a line helps: False
neutral_30               runs 2000  clear    59 (2.95%, 95% 2.29% to 3.79%)  a line helps: False
harmful_240              runs 2000  clear     0 (0.00%, 95% 0.00% to 0.19%)  a line helps: False
no_unanswerable_240      runs 2000  clear     0 (0.00%, 95% 0.00% to 0.19%)  a line helps: False
helps_a_little_240       runs 2000  clear   208 (10.40%, 95% 9.14% to 11.81%)  a line helps: True
helps_240                runs 2000  clear  1988 (99.40%, 95% 98.95% to 99.66%)  a line helps: True
```

## `PELORANT_REPLAY_ALL=1 uv run pytest platform/tests/test_refusal_line.py -n 3 -p no:warnings`

Exit code 0, 445 s

```
bringing up nodes...
bringing up nodes...

...                                                                      [100%]
3 passed in 443.23s (0:07:23)
```

## `uv run pytest platform/tests -n 3 -p no:warnings`

Exit code 1, 226 s

```
bringing up nodes...
bringing up nodes...

....................................................................ssss [ 23%]
sssss.ssssssssssssssss.................................................. [ 47%]
......................................................................s. [ 71%]
..........................................F...................ssssssssss [ 95%]
ssssssssss...                                                            [100%]
=================================== FAILURES ===================================
_____________ test_migrations_produce_exactly_the_contract_schema ______________
[gw2] darwin -- Python 3.14.11 /Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/refusal-line/.venv/bin/python

settings = Settings(secrets_dir=PosixPath('/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.data/secrets'), contracts_dir=Po...e6', s3_endpoint='http://127.0.0.1:58333', s3_bucket='test-platform-gw2-5df85de6', models_url='http://127.0.0.1:58090')

    async def test_migrations_produce_exactly_the_contract_schema(settings: Settings) -> None:
        name = f"test_platform_contract_{secrets.token_hex(4)}"
        admin_url = replace(settings, db_name="postgres").owner_url()
        loaded = replace(settings, db_name=name)
        await execute_owner(admin_url, f"CREATE DATABASE {name}")
        try:
            engine = create_async_engine(loaded.owner_url(), poolclass=NullPool)
            async with engine.begin() as conn:
                raw = (await conn.get_raw_connection()).driver_connection
                assert raw is not None
                await raw.execute((settings.contracts_dir / "schema.sql").read_text(encoding="utf-8"))
            await engine.dispose()
            expected, actual = await catalog(loaded.owner_url()), await catalog(settings.owner_url())
            for part in CATALOG:
>               assert actual[part] == expected[part], part
E               AssertionError: tables
E               assert {('access_gra...owner}'), ...} == {('access_gra...owner}'), ...}
E                 
E                 Extra items in the right set:
E                 ('safety_checks_pkey', 'i', False, False, 'pelorant_owner', None)
E                 ('safety_checks', 'r', False, False, 'pelorant_owner', '{pelorant_owner=arwdDxtm/pelorant_owner}')
E                 Use -v to get more diff

platform/tests/test_schema.py:58: AssertionError
=========================== short test summary info ============================
FAILED platform/tests/test_schema.py::test_migrations_produce_exactly_the_contract_schema
1 failed, 254 passed, 46 skipped in 223.85s (0:03:43)
```

## `uv run pytest evals/tests -n 3 -p no:warnings`

Exit code 0, 108 s

```
bringing up nodes...
bringing up nodes...

........................................................................ [ 12%]
........................................................................ [ 25%]
........................................................................ [ 38%]
........................................................................ [ 50%]
........................................................................ [ 63%]
........................................................................ [ 76%]
........................................................................ [ 89%]
.............................................................            [100%]
565 passed in 107.15s (0:01:47)
```

## `uv run ruff check .`

Exit code 0, 0 s

```
All checks passed!
```

## `uv run ruff format --check .`

Exit code 0, 0 s

```
222 files already formatted
```

## `uv run mypy evals platform`

Exit code 0, 2 s

```
Success: no issues found in 174 source files
```

## `uv run python scripts/check_boundaries.py`

Exit code 0, 1 s

```
Boundaries hold in 367 files.
```
