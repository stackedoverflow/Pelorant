# Evidence: isolation

Commit `8f277e1`, 2026-12-26T06:12:13Z

## `cargo build -q -j 4 -p pelorant-gateway -p pelorant-models`

Exit code 0, 4 s

```

```

## `cd web && npm ci --ignore-scripts --no-audit --no-fund && npm run build`

Exit code 0, 5 s

```

added 105 packages in 3s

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
dist/assets/refresh-alA7dZgb.js                      0.22 kB │ gzip:   0.18 kB
dist/assets/useLabel-C_mc-f2A.js                     0.35 kB │ gzip:   0.25 kB
dist/assets/Section-D5Xz870p.js                      0.40 kB │ gzip:   0.23 kB
dist/assets/useFormReset-BLde6YiC.js                 0.53 kB │ gzip:   0.35 kB
dist/assets/number-D6UvPg9C.js                       0.56 kB │ gzip:   0.34 kB
dist/assets/PickMenuList-WJF2ZiTk.js                 0.66 kB │ gzip:   0.41 kB
dist/assets/NoReport-BTU0cpT5.js                     0.72 kB │ gzip:   0.42 kB
dist/assets/SignIn-BRS6hZKN.js                       1.08 kB │ gzip:   0.59 kB
dist/assets/model-CXGBPxtV.js                        1.54 kB │ gzip:   0.84 kB
dist/assets/parts-BgdBiCpq.js                        1.68 kB │ gzip:   0.84 kB
dist/assets/Release-CqjKL44J.js                      1.79 kB │ gzip:   0.83 kB
dist/assets/List-DL7H8wd-.js                         2.80 kB │ gzip:   1.21 kB
dist/assets/Modal-CR9oigrl.js                        4.36 kB │ gzip:   1.74 kB
dist/assets/ToggleButton-B7AXPHPf.js                 4.45 kB │ gzip:   1.79 kB
dist/assets/Answers-CGAD3ebb.js                      5.42 kB │ gzip:   2.15 kB
dist/assets/model-Dz4VA5k8.js                        5.51 kB │ gzip:   2.35 kB
dist/assets/List-mZ_p1jFw.js                         6.13 kB │ gzip:   2.54 kB
dist/assets/Questions-7qapzjQB.js                    7.21 kB │ gzip:   2.95 kB
dist/assets/Releases-qiamr242.js                     7.79 kB │ gzip:   2.99 kB
dist/assets/TestSets-stZc8tES.js                     8.29 kB │ gzip:   2.84 kB
dist/assets/Document-BmItj536.js                     9.65 kB │ gzip:   3.93 kB
dist/assets/Compare-CSqaFXID.js                      9.70 kB │ gzip:   3.59 kB
dist/assets/verdict-BPEXqOGM.js                     11.00 kB │ gzip:   4.49 kB
dist/assets/Ask-CZb1tuam.js                         11.64 kB │ gzip:   4.60 kB
dist/assets/CommandMenu-Cyn4maAw.js                 12.39 kB │ gzip:   5.02 kB
dist/assets/Dialog-CJBnR8Ok.js                      13.75 kB │ gzip:   5.65 kB
dist/assets/Analytics-KMuzQTC9.js                   14.40 kB │ gzip:   5.24 kB
dist/assets/Overview-BItD3MkF.js                    14.77 kB │ gzip:   5.16 kB
dist/assets/Text-D2DhFJMW.js                        20.91 kB │ gzip:   6.97 kB
dist/assets/History-Di7JEmxX.js                     22.37 kB │ gzip:   7.99 kB
dist/assets/Trace-DcyFvnfK.js                       26.34 kB │ gzip:   8.95 kB
dist/assets/Menu-C2nc0K-j.js                        31.69 kB │ gzip:  12.41 kB
dist/assets/Page-Bz-42xrY.js                        48.03 kB │ gzip:  16.69 kB
dist/assets/useMultipleSelectionState-DpjNkGrj.js   57.88 kB │ gzip:  17.24 kB
dist/assets/TableView-AUjOVlBr.js                   67.35 kB │ gzip:  20.22 kB
dist/assets/routes-C5CkWUB2.js                      71.38 kB │ gzip:  22.30 kB
dist/assets/index-DBcDZIai.js                      318.84 kB │ gzip: 104.93 kB

✓ built in 179ms
```

## `ISO_SCREENS=1 scripts/heavy uv run python tests/isolation/run.py`

Exit code 0, 131 s

```
.......................x.ssssss......................................... [ 52%]
................xxx....x..............x...........x..............        [100%]
124 passed, 6 skipped, 7 xfailed in 98.08s (0:01:38)
{"removed": {"database": "iso_7905bc71", "bucket": "iso-7905bc71", "collection": "chunks_0d02bda3026f", "container": "isolation-7905bc71-web"}}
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
    "error_timing": 1500,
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
    "screens": 2,
    "sign_in_probes": 16,
    "signed_out_mid_answer": 9,
    "stored_records_searched": 3139,
    "tokens": 42,
    "traces_within_organisation": 234
  },
  "attempts_total": 10293,
  "tests": {
    "passed": 124,
    "skipped": 13
  },
  "failed": [],
  "leaks_in_storage": [],
  "seconds": {
    "building": 24,
    "all": 127
  }
}
recorded in evals/runs/isolation/2026-12-26-8f277e1.json
```

## `cargo fmt -p pelorant-gateway --check`

Exit code 0, 0 s

```

```

## `cargo clippy -p pelorant-gateway --all-targets -j 4 -- -D warnings`

Exit code 0, 2 s

```
    Checking pelorant-gateway v0.1.0 (/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/isolation/gateway)
    Finished `dev` profile [unoptimized + debuginfo] target(s) in 2.01s
```

## `cargo test -p pelorant-gateway -j 4 -- --test-threads=4`

Exit code 0, 112 s

```
test isolation::logs_carry_the_trace_id_and_no_question_or_document_text_stubbed ... ok
test isolation::keyword_scores_do_not_move_when_another_tenant_adds_documents ... ok
test isolation::no_pooled_connection_keeps_a_callers_tenant_or_user_stubbed ... ok
test isolation::only_a_current_ed25519_token_for_this_service_is_accepted_stubbed ... ok
test isolation::one_tenants_answer_and_record_hold_nothing_of_another_stubbed ... ok
test isolation::nobody_continues_another_persons_session_stubbed ... ok
test isolation::row_security_blocks_what_the_vector_filter_lets_through_stubbed ... ok
test isolation::the_search_filter_keeps_tenants_access_dates_and_deletions_apart ... ok
test isolation::signing_out_ends_access_at_once_stubbed ... ok
test lifecycle::a_release_change_mid_request_does_not_mix_releases_stubbed ... ok
test lifecycle::a_release_that_does_not_match_its_id_is_not_used_stubbed ... ok
test lifecycle::a_tombstone_during_the_answer_withdraws_it_stubbed ... ok
test lifecycle::a_source_removed_before_the_first_token_is_never_answered_from_stubbed ... ok
test lifecycle::an_answer_whose_last_check_cannot_run_is_withdrawn_as_unconfirmed_stubbed ... ok
test lifecycle::canary_sessions_keep_their_side_until_the_experiment_ends_stubbed ... ok
test load::load_at_a_fixed_rate_stubbed ... ignored, a measurement, run by hand in a release build
test lifecycle::naming_a_release_is_for_owners_and_marks_an_experiment_stubbed ... ok
test lifecycle::someone_deactivated_mid_answer_still_leaves_a_record_without_the_text_stubbed ... ok
test outcomes::a_low_score_refuses_without_calling_the_model_stubbed ... ok
test lifecycle::the_real_model_layer_with_stub_connections_answers_stubbed ... ok
test outcomes::a_disconnect_cancels_upstream_work_and_is_recorded_stubbed ... ok
test outcomes::a_full_prompt_leaves_passages_out_and_says_so_stubbed ... ok
test outcomes::a_number_worked_out_in_the_answer_is_supported_and_others_are_not_stubbed ... ok
test outcomes::a_slow_reranker_is_cut_off_at_its_budget_stubbed ... ok
test outcomes::a_reply_from_a_model_the_release_does_not_pin_is_not_used_stubbed ... ok
test outcomes::a_slow_embedding_leaves_keyword_search_stubbed ... ok
test outcomes::bad_requests_are_refused_without_echoing_them_stubbed ... ok
test outcomes::an_answer_streams_in_order_and_is_fully_explained_stubbed ... ok
test outcomes::a_stopped_reranker_gives_fused_order_marked_degraded_stubbed ... ok
test outcomes::both_searches_failing_is_an_error_with_a_record_stubbed ... ok
test outcomes::both_searches_running_out_of_time_is_a_deadline_stubbed ... ok
test outcomes::invented_sources_and_unsupported_numbers_are_caught_stubbed ... ok
test outcomes::broken_long_and_failed_generation_each_end_as_the_contract_says_stubbed ... ok
test outcomes::the_reranker_decides_the_order_and_what_is_cut_stubbed ... ok
test outcomes::the_refusal_signal_is_never_shown_stubbed ... ok
test overhead::measure_the_gateways_own_time_stubbed ... ignored, a measurement, run by hand in a release build
test outcomes::searches_running_side_by_side_are_waited_for_once_stubbed ... ok
test outcomes::no_stage_outlives_the_request_deadline_stubbed ... ok
test outcomes::tokens_nobody_counted_are_not_recorded_as_counts_stubbed ... ok
test storage::a_key_that_does_not_open_is_said_on_the_record_stubbed ... ok
test storage::a_passage_is_stored_again_after_a_deletion_stubbed ... ok
test storage::a_refused_upload_is_tried_again_and_only_what_is_missing_stubbed ... ok
test storage::one_missing_text_leaves_the_others_referred_to_stubbed ... ok
test storage::texts_that_cannot_be_stored_are_said_to_be_missing_stubbed ... ok
test telemetry::telemetry_carries_ids_and_figures_and_no_text_or_key_stubbed ... ok
test traffic::either_search_failing_leaves_the_other_and_says_so_stubbed ... ok
test traffic::every_file_a_record_points_to_is_stored_stubbed ... ok
test traffic::the_stored_best_score_is_the_one_the_refusal_check_compared_stubbed ... ok
test traffic::releases_swapped_under_load_drop_nothing_and_mix_nothing_stubbed ... ok
test traffic::stage_waiting_fits_inside_each_stage_and_agrees_with_the_total_stubbed ... ok
test traffic::too_many_requests_from_a_person_or_an_organisation_are_told_to_wait_stubbed ... ok
test telemetry::a_slow_or_missing_collector_does_not_slow_an_answer_stubbed ... ok

test result: ok. 73 passed; 0 failed; 3 ignored; 0 measured; 0 filtered out; finished in 103.01s

   Doc-tests pelorant_gateway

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
233 files already formatted
```

## `uv run python scripts/check_boundaries.py`

Exit code 0, 1 s

```
Boundaries hold in 378 files.
```
