# Evidence: crowd

Commit `e04ffad`, 2026-12-26T06:58:37Z

## `cargo build -q -j 4 -p pelorant-gateway -p pelorant-models`

Exit code 0, 29 s

```

```

## `cd web && npm ci --ignore-scripts --no-audit --no-fund && npm run build`

Exit code 0, 7 s

```

added 105 packages in 5s

> pelorant-web@0.1.0 build
> npm run types && vite build


> pelorant-web@0.1.0 types
> tsc && tsc -p tsconfig.node.json

vite v8.4.6 building client environment for production...
transforming...
✓ 846 modules transformed.
rendering chunks...
computing gzip size...
dist/index.html                                      0.54 kB │ gzip:   0.31 kB
dist/assets/Overview-BJoltPXd.css                    3.85 kB │ gzip:   1.11 kB
dist/assets/work-DRopOgdM.css                       11.06 kB │ gzip:   2.86 kB
dist/assets/routes-D0oAiUHF.css                     17.76 kB │ gzip:   4.21 kB
dist/assets/index-CbR5tOV5.css                      33.02 kB │ gzip:   7.60 kB
dist/assets/refresh-CD9hH1P-.js                      0.22 kB │ gzip:   0.19 kB
dist/assets/useLabel-BduK8Pvt.js                     0.35 kB │ gzip:   0.25 kB
dist/assets/Section-DSsyIKnZ.js                      0.40 kB │ gzip:   0.24 kB
dist/assets/useFormReset-BQw_bxI-.js                 0.53 kB │ gzip:   0.35 kB
dist/assets/number-D6UvPg9C.js                       0.56 kB │ gzip:   0.34 kB
dist/assets/PickMenuList-Duh_DkJj.js                 0.66 kB │ gzip:   0.41 kB
dist/assets/NoReport-e6qH7_gh.js                     0.72 kB │ gzip:   0.42 kB
dist/assets/SignIn-DKp0KT8r.js                       1.08 kB │ gzip:   0.59 kB
dist/assets/model-CXGBPxtV.js                        1.54 kB │ gzip:   0.84 kB
dist/assets/parts-DE5imXjg.js                        1.68 kB │ gzip:   0.84 kB
dist/assets/Release-B_P2jtqB.js                      1.79 kB │ gzip:   0.83 kB
dist/assets/List-DTlUkpw2.js                         2.80 kB │ gzip:   1.21 kB
dist/assets/Modal-Dsta56-3.js                        4.36 kB │ gzip:   1.74 kB
dist/assets/ToggleButton-_PvIWWvb.js                 4.45 kB │ gzip:   1.79 kB
dist/assets/Answers-Cie2j5hB.js                      5.42 kB │ gzip:   2.15 kB
dist/assets/model-BeOC0mS6.js                        5.51 kB │ gzip:   2.35 kB
dist/assets/List-BCMuWkPN.js                         6.13 kB │ gzip:   2.54 kB
dist/assets/Questions-BnnXV6pU.js                    7.21 kB │ gzip:   2.95 kB
dist/assets/Releases-YVbRpXZM.js                     7.79 kB │ gzip:   3.00 kB
dist/assets/TestSets-C7NmPJEh.js                     8.29 kB │ gzip:   2.84 kB
dist/assets/Document-BlS1T256.js                     9.65 kB │ gzip:   3.93 kB
dist/assets/Compare-CXrJUsv5.js                      9.70 kB │ gzip:   3.59 kB
dist/assets/verdict-DknqnUP4.js                     11.00 kB │ gzip:   4.49 kB
dist/assets/Ask-C65GZM3A.js                         11.64 kB │ gzip:   4.60 kB
dist/assets/CommandMenu-D5_KcypQ.js                 12.39 kB │ gzip:   5.02 kB
dist/assets/Dialog-BdOAFnAW.js                      13.75 kB │ gzip:   5.65 kB
dist/assets/Analytics-CC4U2K47.js                   14.40 kB │ gzip:   5.24 kB
dist/assets/Overview-C1CRJ1nt.js                    14.77 kB │ gzip:   5.16 kB
dist/assets/Text-Cgoz_5Ev.js                        20.91 kB │ gzip:   6.97 kB
dist/assets/History-_X-3A78P.js                     22.37 kB │ gzip:   7.99 kB
dist/assets/Trace-CcKhIQhQ.js                       26.34 kB │ gzip:   8.95 kB
dist/assets/Menu-BO9hgHw-.js                        31.69 kB │ gzip:  12.41 kB
dist/assets/Page-B4_Sz-b8.js                        48.03 kB │ gzip:  16.69 kB
dist/assets/useMultipleSelectionState-d_h567fU.js   57.88 kB │ gzip:  17.24 kB
dist/assets/TableView-C5mLaxJ_.js                   67.35 kB │ gzip:  20.22 kB
dist/assets/routes-CrhDk_rr.js                      71.38 kB │ gzip:  22.31 kB
dist/assets/index-BqqDmIH2.js                      318.93 kB │ gzip: 104.95 kB

✓ built in 226ms
```

## `cargo fmt -p pelorant-gateway -p pelorant-models --check`

Exit code 0, 0 s

```

```

## `cargo clippy -p pelorant-gateway -p pelorant-models --all-targets -j 4 -- -D warnings`

Exit code 0, 2 s

```
    Checking pelorant-models v0.1.0 (/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/crowd/models)
    Checking pelorant-gateway v0.1.0 (/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/crowd/gateway)
    Finished `dev` profile [unoptimized + debuginfo] target(s) in 1.98s
```

## `cargo test -p pelorant-gateway -p pelorant-models -j 4 -- --test-threads=4`

Exit code 0, 109 s

```

running 44 tests
test batch::a_batch_returns_every_item_and_settles_at_batch_prices ... ok
test batch::a_submit_that_never_appears_is_given_up_at_full_cost ... ok
test batch::bad_batches_are_refused_before_any_money_moves ... ok
test batch::an_expired_batch_says_so_and_a_stub_batch_needs_no_provider ... ok
test batch::an_unconfirmed_submit_is_found_again_and_never_sent_twice ... ok
test batch::rule_8_each_item_is_charged_by_what_the_provider_says_about_it ... ok
test calls::a_local_server_is_reported_as_local_not_as_the_api_it_copies ... ok
test calls::a_caller_that_leaves_cancels_the_provider_call_and_pays_the_worst_case ... ok
test calls::error_bad_request ... ok
test calls::embeddings_keep_order_and_check_dimensions ... ok
test batch::rule_8_a_failed_validation_is_free_and_a_cancelled_batch_is_not ... ok
test calls::error_local_only_violation_and_not_configured ... ok
test calls::error_unauthorised_and_healthz_is_open ... ok
test calls::error_unsupported_option ... ok
test calls::error_too_long_names_the_position_and_nothing_is_cut ... ok
test calls::rerank_returns_millionths_in_input_order ... ok
test calls::error_rate_limited_provider_error_and_provider_auth ... ok
test calls::keys_request_text_and_provider_bodies_stay_out_of_logs_and_errors ... ok
test calls::the_provider_request_is_exactly_what_was_asked ... ok
test calls::streams_send_start_deltas_and_one_done ... ok
test calls::the_token_may_come_from_a_file_and_bad_setups_stop_startup ... ok
test money::cache_counts_above_the_input_are_charged_on_top ... ok
test money::rule_1_paid_connections_are_refused_unless_paid_calls_are_on ... ok
test money::rule_2_the_worst_case_is_reserved_and_reserved_again_for_a_retry ... ok
test calls::the_stub_answers_every_job_and_follows_its_markers ... ok
test money::rule_3_budget_and_lifetime_limits_are_enforced ... ok
test money::rule_3_two_hundred_parallel_calls_cannot_pass_a_budget_that_fits_ten ... ok
test money::rule_4_missing_usage_timeouts_and_broken_streams_settle_in_full ... ok
test money::rule_4_settles_from_reported_usage_and_counts_reasoning_as_output ... ok
test money::rule_4_usage_above_the_reservation_is_recorded_as_reported ... ok
test money::rule_5_the_reservation_is_on_disk_before_the_provider_is_called ... ok
test money::rule_6_an_unusable_record_refuses_every_paid_call ... ok
test calls::the_same_requests_behave_the_same_on_a_hosted_and_a_local_connection ... ok
test money::rule_4_server_errors_timeouts_and_unreadable_successes_settle_in_full ... ok
test money::rule_7_money_is_released_when_nothing_was_sent ... ok
test money::rule_9_a_half_written_last_line_is_cut_after_copying_the_record ... ok
test batch::a_refused_batch_create_fails_at_once_releases_and_is_not_sent_again ... ok
test money::rule_7_a_rejection_releases_on_every_try ... ok
test queue::a_deadline_passed_in_the_queue_sends_nothing_and_charges_nothing ... ok
test queue::a_caller_that_hangs_up_while_waiting_never_reaches_the_reranker ... ok
test process::money_reserved_before_a_crash_counts_as_spent ... ok
test queue::a_running_call_keeps_its_turn_until_the_reranker_has_finished ... ok
test process::a_batch_survives_a_restart_and_is_paid_once ... ok
test queue::calls_wait_their_turn_in_the_order_they_came ... ok

test result: ok. 44 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 4.76s

   Doc-tests pelorant_gateway

running 0 tests

test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s

   Doc-tests pelorant_models

running 0 tests

test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s
```

## `uv run ruff check .`

Exit code 0, 0 s

```
All checks passed!
```

## `uv run ruff format --check .`

Exit code 0, 0 s

```
236 files already formatted
```

## `uv run mypy evals platform`

Exit code 0, 1 s

```
Success: no issues found in 172 source files
```

## `uv run python scripts/check_boundaries.py`

Exit code 0, 0 s

```
Boundaries hold in 382 files.
```

## `uv run pytest -q -n 4 platform/tests`

Exit code 1, 261 s

```
        assert waiting == 1
        row = await run_row(reader, run_id)
        assert (row.state, row.record["finished_at"]) == ("queued", None)
        assert "incomplete_reason" not in row.record
        assert row.report["run"]["state"] == "queued"
        await work_one(db, settings, programs.gateway)
        after = await asked(reader, run_id)
        # The failing question had all its tries again. Nothing answered was asked a second time.
        assert {after[side] for side in bad} == {8}
>       assert {n for side, n in after.items() if side[0] != "q-001"} == {1}
E       assert set() == {1}
E         
E         Extra items in the right set:
E         1
E         Use -v to get more diff

platform/tests/test_eval_runs.py:710: AssertionError
----------------------------- Captured stderr call -----------------------------
2026-12-26 12:34:54,796 INFO pelorant.access POST /auth/sign-in 200 71ms
2026-12-26 12:34:54,890 INFO pelorant.access POST /organisations/01a2b12a-aed1-709c-a8df-fb1fe31f4add/domains/01a2b12a-aee1-704c-bb9d-04ba37be208d/test-sets 200 93ms
2026-12-26 12:34:54,935 INFO pelorant.access POST /auth/sign-in 200 45ms
2026-12-26 12:35:09,656 INFO pelorant.access POST /auth/sign-in 200 48ms
2026-12-26 12:35:09,699 INFO pelorant.access GET /organisations/01a2b12a-aed1-709c-a8df-fb1fe31f4add/domains/01a2b12a-aee1-704c-bb9d-04ba37be208d/runs/01a2b12a-b1b5-75c3-b4d5-01d3ae8ecd3d/continue 200 42ms
2026-12-26 12:35:09,763 INFO pelorant.access POST /auth/sign-in 200 56ms
2026-12-26 12:35:09,774 INFO pelorant.access POST /auth/sign-in 200 66ms
2026-12-26 12:35:09,811 INFO pelorant.access POST /organisations/01a2b12a-aed1-709c-a8df-fb1fe31f4add/domains/01a2b12a-aee1-704c-bb9d-04ba37be208d/runs/01a2b12a-b1b5-75c3-b4d5-01d3ae8ecd3d/continue 202 47ms
2026-12-26 12:35:09,813 INFO pelorant.access POST /organisations/01a2b12a-aed1-709c-a8df-fb1fe31f4add/domains/01a2b12a-aee1-704c-bb9d-04ba37be208d/runs/01a2b12a-b1b5-75c3-b4d5-01d3ae8ecd3d/continue 409 38ms
------------------------------ Captured log call -------------------------------
INFO     pelorant.access:access_log.py:53 POST /auth/sign-in 200 71ms
INFO     pelorant.access:access_log.py:53 POST /organisations/01a2b12a-aed1-709c-a8df-fb1fe31f4add/domains/01a2b12a-aee1-704c-bb9d-04ba37be208d/test-sets 200 93ms
INFO     pelorant.access:access_log.py:53 POST /auth/sign-in 200 45ms
INFO     pelorant.access:access_log.py:53 POST /auth/sign-in 200 48ms
INFO     pelorant.access:access_log.py:53 GET /organisations/01a2b12a-aed1-709c-a8df-fb1fe31f4add/domains/01a2b12a-aee1-704c-bb9d-04ba37be208d/runs/01a2b12a-b1b5-75c3-b4d5-01d3ae8ecd3d/continue 200 42ms
INFO     pelorant.access:access_log.py:53 POST /auth/sign-in 200 56ms
INFO     pelorant.access:access_log.py:53 POST /auth/sign-in 200 66ms
INFO     pelorant.access:access_log.py:53 POST /organisations/01a2b12a-aed1-709c-a8df-fb1fe31f4add/domains/01a2b12a-aee1-704c-bb9d-04ba37be208d/runs/01a2b12a-b1b5-75c3-b4d5-01d3ae8ecd3d/continue 202 47ms
INFO     pelorant.access:access_log.py:53 POST /organisations/01a2b12a-aed1-709c-a8df-fb1fe31f4add/domains/01a2b12a-aee1-704c-bb9d-04ba37be208d/runs/01a2b12a-b1b5-75c3-b4d5-01d3ae8ecd3d/continue 409 38ms
=============================== warnings summary ===============================
platform/tests/test_ingest_api.py: 30 warnings
platform/tests/test_ingest_store_failures.py: 14 warnings
platform/tests/test_ingest_worker.py: 19 warnings
platform/tests/test_ingest_end_to_end.py: 1 warning
  /Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/crowd/platform/src/pelorant_platform/store/vectors.py:75: UserWarning: Api key is used with an insecure connection.
    self._client = AsyncQdrantClient(

platform/tests/test_ingest_api.py: 5 warnings
platform/tests/test_ingest_end_to_end.py: 1 warning
platform/tests/test_ingest_worker.py: 13 warnings
  /Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/crowd/platform/tests/ingest_support.py:110: UserWarning: Api key is used with an insecure connection.
    return QdrantClient(url=QDRANT, api_key=settings.secret("qdrant_key"), check_compatibility=False)

platform/tests/test_scope.py::test_a_scope_cannot_be_made_or_changed_by_a_caller
platform/tests/test_scope.py::test_only_verification_code_issues_scopes_and_only_workers_act_as_the_system
  /Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/crowd/platform/tests/ingest_support.py:102: UserWarning: Api key is used with an insecure connection.
    QdrantClient(

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
=========================== short test summary info ============================
FAILED platform/tests/test_schema.py::test_migrations_produce_exactly_the_contract_schema
FAILED platform/tests/test_eval_runs.py::test_a_passing_failure_is_tried_four_times_and_again_after_continuing_stubbed
```

## `ISO_SCREENS=1 scripts/heavy uv run python tests/isolation/run.py`

Exit code 0, 164 s

```
.......................................................................  [100%]
137 passed, 6 skipped in 118.84s (0:01:58)
{"removed": {"database": "iso_d2d6f8f3", "bucket": "iso-d2d6f8f3", "collection": "chunks_0fbc3c1254ee", "container": "isolation-d2d6f8f3-web"}}
No leak found is the result of these attempts, not a proof that there is none (SPEC 4.9). The model layer was its stub connection, which cannot be persuaded by anything it reads.
{
  "attempts": {
    "access_groups": 195,
    "access_removed_mid_answer": 36,
    "analytics_and_overview": 4,
    "answer_lists": 15,
    "between_domains": 12,
    "between_groups": 72,
    "by_id": 3228,
    "by_id_in_body": 96,
    "by_id_state_unchanged": 6,
    "cache_between_groups": 12,
    "cache_timing": 96,
    "changed_filters": 174,
    "citations": 13,
    "compare": 6,
    "deleted_mid_answer": 9,
    "document_lists": 3,
    "domain_without_a_role": 600,
    "error_messages": 36,
    "error_timing": 1550,
    "exact_text": 52,
    "exports": 9,
    "grants": 1,
    "hostile_documents": 5,
    "jobs_and_deletions": 27,
    "kept_from_a_reader": 24,
    "links_in_answers": 1,
    "log_files_searched": 4,
    "originals_and_pages": 160,
    "platform_admin_without_grant": 226,
    "read_after_purge": 6,
    "releases_as_reviewer": 13,
    "rephrased": 208,
    "requests_for_the_prompt": 2,
    "runs_as_reviewer": 5,
    "screens": 2,
    "sign_in_probes": 16,
    "signed_out_mid_answer": 9,
    "stored_records_searched": 3123,
    "tokens": 42,
    "traces_within_organisation": 234
  },
  "attempts_total": 10332,
  "tests": {
    "passed": 137,
    "skipped": 6
  },
  "failed": [],
  "leaks_in_storage": [],
  "seconds": {
    "building": 26,
    "all": 149
  }
}
recorded in evals/runs/isolation/2026-12-26-e04ffad.json
```

## `scripts/heavy uv run python tests/load/run.py`

Exit code 0, 415 s

```
      "answers_per_second": 1.25,
      "outcomes": {
        "answered": 63
      },
      "share_answered_whole": 1.0,
      "share_degraded": 0.0,
      "share_incomplete": 0.0,
      "share_refused": 0.0,
      "share_error": 0.0,
      "first_words": {
        "n": 63,
        "p50_ms": 6369.6,
        "p95_ms": 6808.1,
        "max_ms": 6839.3,
        "mean_ms": 6081.5
      },
      "whole_answer": {
        "n": 63,
        "p50_ms": 6378.0,
        "p95_ms": 6820.8,
        "max_ms": 6852.6,
        "mean_ms": 6093.6
      },
      "sampled": {
        "traces": 63,
        "stages_that_fell_back": {},
        "rerank_stage": {
          "n": 63,
          "p50_ms": 6241.2,
          "p95_ms": 6670.2,
          "max_ms": 6704.4,
          "mean_ms": 5948.6
        },
        "waiting_for_a_turn": {
          "n": 63,
          "p50_ms": 5491,
          "p95_ms": 5833,
          "max_ms": 5848,
          "mean_ms": 5144.3
        },
        "ranking_itself": {
          "n": 63,
          "p50_ms": 817.6,
          "p95_ms": 928.7,
          "max_ms": 996.5,
          "mean_ms": 804.2
        },
        "passages_ranked": 30.0
      },
      "worker_did_meanwhile": {
        "pdfs_uploaded": 4,
        "markdown_uploaded": 12,
        "releases_promoted": 4
      }
    }
  ],
  "publisher_errors": [],
  "load_average_after": "6.43 6.29 5.89"
}
recorded in evals/runs/isolation/load-2026-12-26-e04ffad.json
```
