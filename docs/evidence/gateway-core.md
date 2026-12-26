# Evidence: gateway-core

Commit `fe1ea51` with uncommitted changes, 2026-12-25T14:34:04Z

## `cargo fmt --all --check`

Exit code 0, 0 s

```

```

## `cargo clippy --workspace --all-targets -j 6 -- -D warnings`

Exit code 0, 1 s

```
    Checking pelorant-gateway v0.1.0 (/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/gateway-core/gateway)
    Finished `dev` profile [unoptimized + debuginfo] target(s) in 1.20s
```

## `cargo test --workspace -j 6`

Exit code 0, 21 s

```

test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s

     Running tests/it/main.rs (/Users/rawatrah/work/Upbott/apps/end-of-year-madness/target/debug/build/pelorant-models/f0f147848595b782/out/it-f0f147848595b782)

running 40 tests
test calls::a_local_server_is_reported_as_local_not_as_the_api_it_copies ... ok
test batch::bad_batches_are_refused_before_any_money_moves ... ok
test calls::error_bad_request ... ok
test calls::embeddings_keep_order_and_check_dimensions ... ok
test calls::a_caller_that_leaves_cancels_the_provider_call_and_pays_the_worst_case ... ok
test calls::error_local_only_violation_and_not_configured ... ok
test calls::error_unauthorised_and_healthz_is_open ... ok
test calls::error_too_long_names_the_position_and_nothing_is_cut ... ok
test calls::error_unsupported_option ... ok
test batch::a_batch_returns_every_item_and_settles_at_batch_prices ... ok
test batch::rule_8_each_item_is_charged_by_what_the_provider_says_about_it ... ok
test calls::rerank_returns_millionths_in_input_order ... ok
test batch::a_submit_that_never_appears_is_given_up_at_full_cost ... ok
test calls::the_provider_request_is_exactly_what_was_asked ... ok
test batch::an_unconfirmed_submit_is_found_again_and_never_sent_twice ... ok
test calls::the_token_may_come_from_a_file_and_bad_setups_stop_startup ... ok
test calls::error_rate_limited_provider_error_and_provider_auth ... ok
test money::cache_counts_above_the_input_are_charged_on_top ... ok
test money::rule_1_paid_connections_are_refused_unless_paid_calls_are_on ... ok
test calls::streams_send_start_deltas_and_one_done ... ok
test money::rule_2_the_worst_case_is_reserved_and_reserved_again_for_a_retry ... ok
test calls::keys_request_text_and_provider_bodies_stay_out_of_logs_and_errors ... ok
test calls::the_stub_answers_every_job_and_follows_its_markers ... ok
test batch::an_expired_batch_says_so_and_a_stub_batch_needs_no_provider ... ok
test money::rule_4_settles_from_reported_usage_and_counts_reasoning_as_output ... ok
test money::rule_4_usage_above_the_reservation_is_recorded_as_reported ... ok
test money::rule_5_the_reservation_is_on_disk_before_the_provider_is_called ... ok
test money::rule_3_budget_and_lifetime_limits_are_enforced ... ok
test batch::rule_8_a_failed_validation_is_free_and_a_cancelled_batch_is_not ... ok
test money::rule_4_missing_usage_timeouts_and_broken_streams_settle_in_full ... ok
test money::rule_6_an_unusable_record_refuses_every_paid_call ... ok
test money::rule_3_two_hundred_parallel_calls_cannot_pass_a_budget_that_fits_ten ... ok
test money::rule_7_money_is_released_when_nothing_was_sent ... ok
test money::rule_9_a_half_written_last_line_is_cut_after_copying_the_record ... ok
test money::rule_7_a_rejection_releases_on_every_try ... ok
test money::rule_4_server_errors_timeouts_and_unreadable_successes_settle_in_full ... ok
test calls::the_same_requests_behave_the_same_on_a_hosted_and_a_local_connection ... ok
test batch::a_refused_batch_create_fails_at_once_releases_and_is_not_sent_again ... ok
test process::money_reserved_before_a_crash_counts_as_spent ... ok
test process::a_batch_survives_a_restart_and_is_paid_once ... ok

test result: ok. 40 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 3.97s

   Doc-tests pelorant_gateway

running 0 tests

test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s

   Doc-tests pelorant_models

running 0 tests

test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s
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
          ├── pelorant-gateway v0.1.0
          ├── jsonwebtoken v12.0.0
          │   └── pelorant-gateway v0.1.0 (*)
          ├── rustls v0.23.49
          │   ├── hyper-rustls v0.27.11
          │   │   └── reqwest v0.13.5
          │   │       ├── pelorant-gateway v0.1.0 (*)
          │   │       └── pelorant-models v0.1.0
          │   │           └── (dev) pelorant-gateway v0.1.0 (*)
          │   ├── reqwest v0.13.5 (*)
          │   ├── rustls-platform-verifier v0.7.1
          │   │   └── reqwest v0.13.5 (*)
          │   └── tokio-rustls v0.26.6
          │       ├── hyper-rustls v0.27.11 (*)
          │       ├── reqwest v0.13.5 (*)
          │       └── tonic v0.14.11
          │           ├── qdrant-client v1.21.0
          │           │   └── pelorant-gateway v0.1.0 (*)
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
      │   │   │       ├── pelorant-gateway v0.1.0
      │   │   │       └── pelorant-models v0.1.0
      │   │   │           └── (dev) pelorant-gateway v0.1.0 (*)
      │   │   ├── reqwest v0.13.5 (*)
      │   │   ├── rustls-platform-verifier v0.7.1
      │   │   │   └── reqwest v0.13.5 (*)
      │   │   └── tokio-rustls v0.26.6
      │   │       ├── hyper-rustls v0.27.11 (*)
      │   │       ├── reqwest v0.13.5 (*)
      │   │       └── tonic v0.14.11
      │   │           ├── qdrant-client v1.21.0
      │   │           │   └── pelorant-gateway v0.1.0 (*)
      │   │           └── tonic-prost v0.14.11
      │   │               └── qdrant-client v1.21.0 (*)
      │   └── rustls-webpki v0.103.17
      │       ├── rustls v0.23.49 (*)
      │       └── rustls-platform-verifier v0.7.1 (*)
      └── rustls-webpki v0.103.17 (*)

advisories ok, bans ok, licenses ok, sources ok
```

## `python3 scripts/check_boundaries.py`

Exit code 0, 0 s

```
Boundaries hold in 169 files.
```

## `cargo test -p pelorant-gateway -j 6 --test it cross_service -- --ignored`

Exit code 0, 5 s

```
    Finished `test` profile [unoptimized + debuginfo] target(s) in 0.10s
     Running tests/it/main.rs (/Users/rawatrah/work/Upbott/apps/end-of-year-madness/target/debug/build/pelorant-gateway/ac6bbf64e96f7773/out/it-ac6bbf64e96f7773)

running 1 test
Created platform admin 01a2ad9f-f33e-706e-85a4-ce242d4fb47f.
test cross_service::a_platform_sign_in_asks_the_gateway_and_signing_out_stops_it_stubbed ... ok

test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 47 filtered out; finished in 4.37s
```

## `docker compose config --quiet`

Exit code 0, 0 s

```

```

## `scripts/heavy docker build -q -f gateway/Dockerfile -t pelorant-gateway .`

Exit code 0, 63 s

```
sha256:d103678a74f5eda2d8fd4960a5e9496de2c2ea8f618fa9ff67b3aaca703a26b7
```

## `scripts/heavy cargo test --release -p pelorant-gateway -j 6 --test it measure -- --ignored --nocapture`

Exit code 0, 79 s

```
   Compiling pelorant-gateway v0.1.0 (/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/gateway-core/gateway)
    Finished `release` profile [optimized] target(s) in 1m 11s
     Running tests/it/main.rs (/Users/rawatrah/work/Upbott/apps/end-of-year-madness/target/release/build/pelorant-gateway/04f7441083c67ce9/out/it-04f7441083c67ce9)

running 1 test
15 passages found, 8 packed
200 requests one after another
client, request to last byte: p50 8.11 ms, p95 8.49 ms, max 16.58 ms
trace total_us: p50 7.95 ms, p95 8.33 ms, max 16.31 ms
gateway own time, total_us - upstream_wait_us: p50 0.19 ms, p95 0.21 ms, max 0.43 ms
test overhead::measure_the_gateways_own_time_stubbed ... ok

test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 47 filtered out; finished in 7.70s
```
