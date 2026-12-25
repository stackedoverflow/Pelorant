# Evidence: gateway-core

Commit `44aebfa` with uncommitted changes, 2026-12-25T13:54:20Z

## `cargo fmt --all --check`

Exit code 0, 0 s

```

```

## `cargo clippy --workspace --all-targets -j 6 -- -D warnings`

Exit code 0, 2 s

```
    Checking assay-gateway v0.1.0 (/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/gateway-core/gateway)
    Finished `dev` profile [unoptimized + debuginfo] target(s) in 1.67s
```

## `cargo test --workspace -j 6`

Exit code 101, 20 s

```
event: stage
data: {"ms":11,"name":"scope","seq":3,"status":"ok"}

event: stage
data: {"ms":53,"name":"release","seq":4,"status":"ok"}

event: stage
data: {"ms":1,"name":"embed","seq":5,"status":"ok"}

event: stage
data: {"ms":2,"name":"dense","seq":6,"status":"ok"}

event: stage
data: {"ms":3,"name":"keyword","seq":7,"status":"ok"}

event: stage
data: {"ms":0,"name":"fusion","seq":8,"status":"ok"}

event: stage
data: {"ms":5,"name":"access_filter","seq":9,"status":"ok"}

event: stage
data: {"ms":2,"name":"rerank","seq":10,"status":"ok"}

event: stage
data: {"ms":0,"name":"pack","seq":11,"status":"ok"}

event: stage
data: {"ms":0,"name":"refusal","seq":12,"status":"ok"}

event: sources
data: {"passages":[{"document_id":"01a2ad7b-740b-741a-a9bd-022aa54f2966","page":1,"passage":1,"text":"Parental leave is 18 weeks for all staff.","title":"Leave","version":"1"}],"seq":13}

event: delta
data: {"seq":14,"text":"18 weeks"}

event: citation
data: {"check":"not_checked","end":8,"passages":[1],"seq":15,"start":0}

event: delta
data: {"seq":16,"text":"."}

event: stage
data: {"ms":1273,"name":"generate","seq":17,"status":"timed_out"}

event: done
data: {"degraded":false,"outcome":"access_removed","seq":18,"timing":{"first_token_ms":83,"total_ms":1502},"usage":{"cost_nano":0,"input_tokens":22,"output_tokens":14},"why":[{"code":"access_removed","values":{}},{"code":"top_source","values":{"dense":1,"final":1,"keyword":1,"title":"Leave","version":"1"}},{"code":"slowest_stage","values":{"ms":1273,"stage":"generate","total":1502}}]}


  left: String("access_removed")
 right: "incomplete"
note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace


failures:
    outcomes::no_stage_outlives_the_request_deadline_stubbed

test result: FAILED. 39 passed; 1 failed; 1 ignored; 0 measured; 0 filtered out; finished in 16.37s

error: test failed, to rerun pass `-p assay-gateway --test it`
```

## `cargo deny check`

Exit code 0, 2 s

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

Exit code 0, 0 s

```
Boundaries hold in 147 files.
```

## `scripts/heavy cargo test --release -p assay-gateway -j 6 --test it -- --ignored --nocapture`

Exit code 0, 69 s

```
   Compiling assay-gateway v0.1.0 (/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/gateway-core/gateway)
    Finished `release` profile [optimized] target(s) in 58.39s
     Running tests/it/main.rs (/Users/rawatrah/work/Upbott/apps/end-of-year-madness/target/release/build/assay-gateway/04f7441083c67ce9/out/it-04f7441083c67ce9)

running 1 test
15 passages found, 8 packed
200 requests one after another
client, request to last byte: p50 11.75 ms, p95 13.38 ms, max 18.74 ms
trace total_us: p50 11.51 ms, p95 13.13 ms, max 18.40 ms
gateway own time, total_us - upstream_wait_us: p50 0.30 ms, p95 0.42 ms, max 0.48 ms
test overhead::measure_the_gateways_own_time_stubbed ... ok

test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 40 filtered out; finished in 9.39s
```
