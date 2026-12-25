# Evidence: gateway-core

Commit `460a859` with uncommitted changes, 2026-12-25T13:52:08Z

## `cargo fmt --all --check`

Exit code 0, 0 s

```

```

## `cargo clippy --workspace --all-targets -j 6 -- -D warnings`

Exit code 0, 2 s

```
    Checking assay-gateway v0.1.0 (/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/gateway-core/gateway)
    Finished `dev` profile [unoptimized + debuginfo] target(s) in 1.34s
```

## `cargo test --workspace -j 6`

Exit code 101, 25 s

```


test [0m[1mtests/compile_fail/client_is_private.rs[0m ... [0m[32mok
[0mtest [0m[1mtests/compile_fail/no_fetch_by_id_and_no_caller_filter.rs[0m ... [0m[32mok
[0mtest [0m[1mtests/compile_fail/scope_cannot_be_built.rs[0m ... [0m[32mok
[0mtest [0m[1mtests/compile_fail/search_needs_a_verified_scope.rs[0m ... [0m[32mok
[0m

test a_caller_cannot_make_or_bypass_a_verified_scope ... ok
test isolation::signing_out_ends_access_at_once_stubbed ... FAILED
test isolation::row_security_blocks_what_the_vector_filter_lets_through_stubbed ... ok
test isolation::only_a_current_ed25519_token_for_this_service_is_accepted_stubbed ... ok
test isolation::a_trace_that_cannot_be_written_is_counted_and_shown_by_readiness_stubbed ... ok
test isolation::logs_carry_the_trace_id_and_no_question_or_document_text_stubbed ... ok
test isolation::a_group_removed_between_questions_applies_to_the_next_one_stubbed ... ok
test isolation::keyword_scores_do_not_move_when_another_tenant_adds_documents ... ok
test isolation::one_tenants_answer_and_record_hold_nothing_of_another_stubbed ... ok
test isolation::another_tenants_objects_look_exactly_like_missing_ones_stubbed ... ok
test isolation::the_search_filter_keeps_tenants_access_dates_and_deletions_apart ... ok
test lifecycle::a_release_that_does_not_match_its_id_is_not_used_stubbed ... ok
test lifecycle::naming_a_release_is_for_owners_and_marks_an_experiment_stubbed ... ok
test lifecycle::canary_sessions_keep_their_side_until_the_experiment_ends_stubbed ... ok
test lifecycle::a_source_removed_before_the_first_token_is_never_answered_from_stubbed ... ok
test outcomes::a_disconnect_cancels_upstream_work_and_is_recorded_stubbed ... ok
test lifecycle::a_release_change_mid_request_does_not_mix_releases_stubbed ... ok
test outcomes::a_full_prompt_leaves_passages_out_and_says_so_stubbed ... ok
test lifecycle::the_real_model_layer_with_stub_connections_answers_stubbed ... ok
test lifecycle::a_tombstone_during_the_answer_withdraws_it_stubbed ... ok
test outcomes::an_answer_streams_in_order_and_is_fully_explained_stubbed ... ok
test outcomes::a_slow_embedding_leaves_keyword_search_stubbed ... ok
test outcomes::both_searches_failing_is_an_error_with_a_record_stubbed ... ok
test outcomes::a_slow_reranker_is_cut_off_at_its_budget_stubbed ... ok
test overhead::measure_the_gateways_own_time_stubbed ... ignored, a measurement, run by hand in a release build
test outcomes::bad_requests_are_refused_without_echoing_them_stubbed ... ok
test outcomes::a_low_score_refuses_without_calling_the_model_stubbed ... ok
test outcomes::broken_long_and_failed_generation_each_end_as_the_contract_says_stubbed ... ok
test outcomes::invented_sources_and_unsupported_numbers_are_caught_stubbed ... ok
test outcomes::a_stopped_reranker_gives_fused_order_marked_degraded_stubbed ... ok
test outcomes::the_refusal_signal_is_never_shown_stubbed ... ok
test outcomes::searches_running_side_by_side_are_waited_for_once_stubbed ... ok
test outcomes::the_reranker_decides_the_order_and_what_is_cut_stubbed ... ok
test outcomes::no_stage_outlives_the_request_deadline_stubbed ... ok

failures:

---- isolation::signing_out_ends_access_at_once_stubbed stdout ----

thread 'isolation::signing_out_ends_access_at_once_stubbed' (6379495) panicked at gateway/tests/it/isolation.rs:315:5:
assertion `left == right` failed
  left: 401
 right: 200
note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace


failures:
    isolation::signing_out_ends_access_at_once_stubbed

test result: FAILED. 39 passed; 1 failed; 1 ignored; 0 measured; 0 filtered out; finished in 18.82s

error: test failed, to rerun pass `-p assay-gateway --test it`
```

## `cargo deny check`

Exit code 0, 1 s

```
      └── zerovec-derive v0.11.7
          └── zerovec v0.11.9 (*)

warning[duplicate]: found 2 duplicate entries for crate 'untrusted'
    ┌─ /Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/gateway-core/Cargo.lock:261:1
    │  
261 │ ╭ untrusted 0.7.1 registry+https://github.com/rust-lang/crates.io-index
262 │ │ untrusted 0.9.0 registry+https://github.com/rust-lang/crates.io-index
    │ ╰─────────────────────────────────────────────────────────────────────┘ lock entries
    │  
    ├ untrusted v0.7.1
      └── aws-lc-rs v1.20.0
          ├── assay-gateway v0.1.0
          ├── jsonwebtoken v12.0.0
          │   └── assay-gateway v0.1.0 (*)
          ├── rustls v0.23.49
          │   ├── hyper-rustls v0.27.11
          │   │   └── reqwest v0.13.5
          │   │       ├── assay-gateway v0.1.0 (*)
          │   │       └── assay-models v0.1.0
          │   │           └── (dev) assay-gateway v0.1.0 (*)
          │   ├── reqwest v0.13.5 (*)
          │   ├── rustls-platform-verifier v0.7.1
          │   │   └── reqwest v0.13.5 (*)
          │   └── tokio-rustls v0.26.6
          │       ├── hyper-rustls v0.27.11 (*)
          │       ├── reqwest v0.13.5 (*)
          │       └── tonic v0.14.11
          │           ├── qdrant-client v1.21.0
          │           │   └── assay-gateway v0.1.0 (*)
          │           └── tonic-prost v0.14.11
          │               └── qdrant-client v1.21.0 (*)
          └── rustls-webpki v0.103.17
              ├── rustls v0.23.49 (*)
              └── rustls-platform-verifier v0.7.1 (*)
    ├ untrusted v0.9.0
      ├── ring v0.17.14
      │   ├── rustls v0.23.49
      │   │   ├── hyper-rustls v0.27.11
      │   │   │   └── reqwest v0.13.5
      │   │   │       ├── assay-gateway v0.1.0
      │   │   │       └── assay-models v0.1.0
      │   │   │           └── (dev) assay-gateway v0.1.0 (*)
      │   │   ├── reqwest v0.13.5 (*)
      │   │   ├── rustls-platform-verifier v0.7.1
      │   │   │   └── reqwest v0.13.5 (*)
      │   │   └── tokio-rustls v0.26.6
      │   │       ├── hyper-rustls v0.27.11 (*)
      │   │       ├── reqwest v0.13.5 (*)
      │   │       └── tonic v0.14.11
      │   │           ├── qdrant-client v1.21.0
      │   │           │   └── assay-gateway v0.1.0 (*)
      │   │           └── tonic-prost v0.14.11
      │   │               └── qdrant-client v1.21.0 (*)
      │   └── rustls-webpki v0.103.17
      │       ├── rustls v0.23.49 (*)
      │       └── rustls-platform-verifier v0.7.1 (*)
      └── rustls-webpki v0.103.17 (*)

advisories ok, bans ok, licenses ok, sources ok
```

## `python3 scripts/check_boundaries.py`

Exit code 0, 1 s

```
Boundaries hold in 147 files.
```

## `scripts/heavy cargo test --release -p assay-gateway -j 6 --test it -- --ignored --nocapture`

Exit code 0, 91 s

```
heavy: waiting for process 98430
   Compiling assay-gateway v0.1.0 (/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/gateway-core/gateway)
    Finished `release` profile [optimized] target(s) in 1m 16s
     Running tests/it/main.rs (/Users/rawatrah/work/Upbott/apps/end-of-year-madness/target/release/build/assay-gateway/04f7441083c67ce9/out/it-04f7441083c67ce9)

running 1 test
15 passages found, 8 packed
200 requests one after another
client, request to last byte: p50 13.07 ms, p95 16.67 ms, max 24.78 ms
trace total_us: p50 12.78 ms, p95 16.36 ms, max 24.48 ms
gateway own time, total_us - upstream_wait_us: p50 0.45 ms, p95 0.51 ms, max 0.67 ms
test overhead::measure_the_gateways_own_time_stubbed ... ok

test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 40 filtered out; finished in 12.40s
```
