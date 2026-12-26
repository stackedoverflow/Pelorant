# Evidence: gateway-query-path

Commit `80b6bcc`, 2026-12-25T20:30:32Z

## `cargo fmt --all --check`

Exit code 0, 1 s

```

```

## `cargo clippy --workspace --all-targets -j 6 -- -D warnings`

Exit code 0, 3 s

```
    Checking pelorant-gateway v0.1.0 (/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/gateway-2/gateway)
    Finished `dev` profile [unoptimized + debuginfo] target(s) in 2.26s
```

## `cargo test --workspace -j 6 -- --test-threads=4`

Exit code 0, 92 s

```

test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s

     Running tests/it/main.rs (/Users/rawatrah/work/Upbott/apps/end-of-year-madness/target/debug/build/pelorant-models/8fdef9b7b65679af/out/it-8fdef9b7b65679af)

running 40 tests
test batch::a_batch_returns_every_item_and_settles_at_batch_prices ... ok
test batch::a_submit_that_never_appears_is_given_up_at_full_cost ... ok
test batch::an_expired_batch_says_so_and_a_stub_batch_needs_no_provider ... ok
test batch::bad_batches_are_refused_before_any_money_moves ... ok
test batch::rule_8_each_item_is_charged_by_what_the_provider_says_about_it ... ok
test batch::an_unconfirmed_submit_is_found_again_and_never_sent_twice ... ok
test calls::a_local_server_is_reported_as_local_not_as_the_api_it_copies ... ok
test calls::embeddings_keep_order_and_check_dimensions ... ok
test calls::a_caller_that_leaves_cancels_the_provider_call_and_pays_the_worst_case ... ok
test batch::rule_8_a_failed_validation_is_free_and_a_cancelled_batch_is_not ... ok
test calls::error_bad_request ... ok
test calls::error_local_only_violation_and_not_configured ... ok
test calls::error_unauthorised_and_healthz_is_open ... ok
test calls::error_too_long_names_the_position_and_nothing_is_cut ... ok
test calls::error_unsupported_option ... ok
test calls::rerank_returns_millionths_in_input_order ... ok
test calls::error_rate_limited_provider_error_and_provider_auth ... ok
test calls::the_provider_request_is_exactly_what_was_asked ... ok
test calls::keys_request_text_and_provider_bodies_stay_out_of_logs_and_errors ... ok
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
test money::rule_4_server_errors_timeouts_and_unreadable_successes_settle_in_full ... ok
test calls::the_same_requests_behave_the_same_on_a_hosted_and_a_local_connection ... ok
test money::rule_7_money_is_released_when_nothing_was_sent ... ok
test money::rule_9_a_half_written_last_line_is_cut_after_copying_the_record ... ok
test money::rule_7_a_rejection_releases_on_every_try ... ok
test batch::a_refused_batch_create_fails_at_once_releases_and_is_not_sent_again ... ok
test process::money_reserved_before_a_crash_counts_as_spent ... ok
test process::a_batch_survives_a_restart_and_is_paid_once ... ok

test result: ok. 40 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 4.05s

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
          │   │       ├── pelorant-models v0.1.0
          │   │       │   └── (dev) pelorant-gateway v0.1.0 (*)
          │   │       ├── opentelemetry-http v0.33.1
          │   │       │   └── opentelemetry-otlp v0.33.1
          │   │       │       └── pelorant-gateway v0.1.0 (*)
          │   │       └── opentelemetry-otlp v0.33.1 (*)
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
      │   │   │       ├── pelorant-models v0.1.0
      │   │   │       │   └── (dev) pelorant-gateway v0.1.0 (*)
      │   │   │       ├── opentelemetry-http v0.33.1
      │   │   │       │   └── opentelemetry-otlp v0.33.1
      │   │   │       │       └── pelorant-gateway v0.1.0 (*)
      │   │   │       └── opentelemetry-otlp v0.33.1 (*)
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

Exit code 0, 1 s

```
Boundaries hold in 280 files.
```

## `cargo test -p pelorant-gateway -j 6 --test it cross_service -- --ignored`

Exit code 0, 8 s

```
    Finished `test` profile [unoptimized + debuginfo] target(s) in 0.29s
     Running tests/it/main.rs (/Users/rawatrah/work/Upbott/apps/end-of-year-madness/target/debug/build/pelorant-gateway/e5e402cf958dda89/out/it-e5e402cf958dda89)

running 1 test
Created platform admin 01a2aee7-7b68-724c-bf0c-6c758ee60cdb.
test cross_service::a_platform_sign_in_asks_the_gateway_and_signing_out_stops_it_stubbed ... ok

test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 72 filtered out; finished in 8.63s
```

## `scripts/heavy docker build -q -f gateway/Dockerfile -t pelorant-gateway-check .`

Exit code 0, 94 s

```
sha256:9452c29a7a4590a9b8bfd6afe98538317aa8e9a9779f315b58503de8ce7a17e5
```

## `scripts/heavy cargo test --release -p pelorant-gateway -j 6 --test it load_at -- --ignored --nocapture`

Exit code 0, 502 s

```
   Compiling pelorant-gateway v0.1.0 (/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/gateway-2/gateway)
    Finished `release` profile [optimized] target(s) in 1m 52s
     Running tests/it/main.rs (/Users/rawatrah/work/Upbott/apps/end-of-year-madness/target/release/build/pelorant-gateway/7444b0e70fd53966/out/it-7444b0e70fd53966)

running 1 test
test load::load_at_a_fixed_rate_stubbed has been running for over 60 seconds
{"answers_by_release":[1200],"degraded":0,"files_failed_to_store":0,"from_due_to_last_byte_us":{"max":304094,"p50":274536,"p95":277450,"p99":279387,"p999":296504},"gateway_own_us":{"max":630,"p50":238,"p95":333,"p99":411,"p999":496},"gateway_total_us":{"max":302942,"p50":272170,"p95":275050,"p99":277027,"p999":293577},"kind":"new questions, answer cache off","load_average_after":"{ 5.00 6.51 7.51 }","load_average_before":"{ 8.27 7.24 7.83 }","outcomes":{"200 answered":1200},"release_differs_between_stream_and_record":0,"release_swaps":null,"requests":1200,"requests_per_second":20,"requests_with_no_stored_trace":0,"sample_columns":["due_us","late_us","latency_us","status","total_us","upstream_wait_us"],"seconds":60.226432458,"sent_late_us":{"max":2632,"p50":2563,"p95":2571,"p99":2588,"p999":2603},"served_from_cache":0,"trace_queue_drain_ms":11,"traces_failed_to_write":0,"waiting_for_others_us":{"max":302312,"p50":271928,"p95":274785,"p99":276774,"p999":293211}}
{"answers_by_release":[3000],"degraded":0,"files_failed_to_store":0,"from_due_to_last_byte_us":{"max":289476,"p50":271141,"p95":273733,"p99":276423,"p999":285494},"gateway_own_us":{"max":508,"p50":234,"p95":368,"p99":419,"p999":484},"gateway_total_us":{"max":288793,"p50":269590,"p95":272599,"p99":275396,"p999":283748},"kind":"new questions, answer cache off","load_average_after":"{ 4.23 5.95 7.23 }","load_average_before":"{ 5.00 6.51 7.51 }","outcomes":{"200 answered":3000},"release_differs_between_stream_and_record":0,"release_swaps":null,"requests":3000,"requests_per_second":50,"requests_with_no_stored_trace":0,"sample_columns":["due_us","late_us","latency_us","status","total_us","upstream_wait_us"],"seconds":60.256289042,"sent_late_us":{"max":2377,"p50":1109,"p95":1835,"p99":2005,"p999":2369},"served_from_cache":0,"trace_queue_drain_ms":10,"traces_failed_to_write":0,"waiting_for_others_us":{"max":288558,"p50":269355,"p95":272278,"p99":275028,"p999":283519}}
{"answers_by_release":[6000],"degraded":0,"files_failed_to_store":0,"from_due_to_last_byte_us":{"max":371239,"p50":271761,"p95":279254,"p99":290305,"p999":342223},"gateway_own_us":{"max":707,"p50":274,"p95":467,"p99":534,"p999":600},"gateway_total_us":{"max":370256,"p50":271058,"p95":278479,"p99":289363,"p999":341408},"kind":"new questions, answer cache off","load_average_after":"{ 5.67 6.00 7.15 }","load_average_before":"{ 4.37 5.96 7.23 }","outcomes":{"200 answered":6000},"release_differs_between_stream_and_record":0,"release_swaps":null,"requests":6000,"requests_per_second":100,"requests_with_no_stored_trace":0,"sample_columns":["due_us","late_us","latency_us","status","total_us","upstream_wait_us"],"seconds":60.261255666,"sent_late_us":{"max":2970,"p50":516,"p95":866,"p99":1163,"p999":1714},"served_from_cache":0,"trace_queue_drain_ms":11,"traces_failed_to_write":0,"waiting_for_others_us":{"max":369747,"p50":270790,"p95":278031,"p99":288906,"p999":341003}}
{"answers_by_release":[12000],"degraded":0,"files_failed_to_store":0,"from_due_to_last_byte_us":{"max":434923,"p50":279931,"p95":293105,"p99":311064,"p999":395155},"gateway_own_us":{"max":1833,"p50":446,"p95":552,"p99":613,"p999":716},"gateway_total_us":{"max":434228,"p50":279241,"p95":292357,"p99":310213,"p999":394313},"kind":"new questions, answer cache off","load_average_after":"{ 6.57 6.16 7.12 }","load_average_before":"{ 5.54 5.97 7.13 }","outcomes":{"200 answered":12000},"release_differs_between_stream_and_record":0,"release_swaps":null,"requests":12000,"requests_per_second":200,"requests_with_no_stored_trace":0,"sample_columns":["due_us","late_us","latency_us","status","total_us","upstream_wait_us"],"seconds":60.271123667,"sent_late_us":{"max":1570,"p50":470,"p95":558,"p99":659,"p999":1136},"served_from_cache":0,"trace_queue_drain_ms":11,"traces_failed_to_write":0,"waiting_for_others_us":{"max":433838,"p50":278805,"p95":291835,"p99":309675,"p999":393934}}
{"answers_by_release":[6000],"degraded":0,"files_failed_to_store":0,"from_due_to_last_byte_us":{"max":559449,"p50":6817,"p95":15569,"p99":188904,"p999":444688},"gateway_own_us":{"max":1774,"p50":131,"p95":301,"p99":421,"p999":692},"gateway_total_us":{"max":558061,"p50":5751,"p95":14402,"p99":187435,"p999":442934},"kind":"one question repeated, answer cache on","load_average_after":"{ 3.61 5.43 6.77 }","load_average_before":"{ 6.09 6.07 7.08 }","outcomes":{"200 answered":6000},"release_differs_between_stream_and_record":0,"release_swaps":null,"requests":6000,"requests_per_second":100,"requests_with_no_stored_trace":0,"sample_columns":["due_us","late_us","latency_us","status","total_us","upstream_wait_us"],"seconds":59.996651416,"sent_late_us":{"max":5694,"p50":939,"p95":1141,"p99":1576,"p999":2865},"served_from_cache":5976,"trace_queue_drain_ms":11,"traces_failed_to_write":0,"waiting_for_others_us":{"max":557639,"p50":5620,"p95":14107,"p99":186707,"p999":442406}}
{"answers_by_release":[1507,1493],"degraded":0,"files_failed_to_store":0,"from_due_to_last_byte_us":{"max":301660,"p50":270753,"p95":272615,"p99":276064,"p999":285772},"gateway_own_us":{"max":337,"p50":213,"p95":241,"p99":269,"p999":318},"gateway_total_us":{"max":301017,"p50":269143,"p95":270738,"p99":274221,"p999":285032},"kind":"new questions while the live release is swapped, answer cache off","load_average_after":"{ 2.90 4.84 6.45 }","load_average_before":"{ 3.61 5.43 6.77 }","outcomes":{"200 answered":3000},"release_differs_between_stream_and_record":0,"release_swaps":120,"requests":3000,"requests_per_second":50,"requests_with_no_stored_trace":0,"sample_columns":["due_us","late_us","latency_us","status","total_us","upstream_wait_us"],"seconds":60.256193334,"sent_late_us":{"max":2501,"p50":1613,"p95":2055,"p99":2230,"p999":2483},"served_from_cache":0,"trace_queue_drain_ms":0,"traces_failed_to_write":0,"waiting_for_others_us":{"max":300812,"p50":268932,"p95":270494,"p99":274015,"p999":284781}}
[{"documents":100,"us":{"max":3596,"p50":431,"p95":559,"p99":1124,"p999":1124}},{"documents":1000,"us":{"max":1311,"p50":1008,"p95":1096,"p99":1098,"p999":1098}},{"documents":10000,"us":{"max":6837,"p50":6017,"p95":6498,"p99":6809,"p999":6809}}]
written to /Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/gateway-2/gateway/../evals/runs/gateway-load/2026-12-25-80b6bcc.json
test load::load_at_a_fixed_rate_stubbed ... ok

test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 72 filtered out; finished in 389.09s
```
