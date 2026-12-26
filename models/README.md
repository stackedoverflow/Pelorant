# Model layer

The only part of Pelorant that knows a provider exists or holds a key. Callers name a job.
The wire contract is [`contracts/model-layer.md`](../contracts/model-layer.md). Models, prices and budgets are in [`config/models.toml`](../config/models.toml).

## Run it for free

```sh
MODELS_TOKEN=dev PELORANT_SPEND_DIR=/tmp/pelorant-spend PELORANT_SPEND_INIT=yes cargo run -p pelorant-models
curl -s localhost:8090/v1/generate -H 'Authorization: Bearer dev' -d '{
  "request_id":"1","purpose":"eval","connection":"stub","job":"answer",
  "messages":[{"role":"user","content":"hello"}],"max_output_tokens":50,"reasoning":"none"}'
```

With `PELORANT_PAID_CALLS` unset, every priced connection answers `paid_calls_off`.

## Environment

| Name | Default | Meaning |
|---|---|---|
| `MODELS_TOKEN` | required | Bearer token callers send |
| `MODELS_TOKEN_FILE` | none | A file holding the token, instead of `MODELS_TOKEN`. Setting both stops startup |
| `PELORANT_MODELS_CONFIG` | `config/models.toml` | Settings file |
| `PELORANT_MODELS_ADDR` | `0.0.0.0:8090` | Listen address |
| `PELORANT_SPEND_DIR` | none | Spending record and batch state. Needed for paid calls and for batches |
| `PELORANT_SPEND_INIT` | off | `yes` creates a missing record. Use once: a new record starts from zero |
| `PELORANT_PAID_CALLS` | off | `on` allows paid connections |
| the `key_env` names | none | Provider keys, for example `OPENAI_API_KEY` |
| `PELORANT_MAX_ATTEMPTS`, `PELORANT_RETRY_BASE_MS`, `PELORANT_DEFAULT_DEADLINE_MS` | 3, 500, 60000 | Retries, and the deadline when a call gives none |
| `PELORANT_BATCH_POLL_MS`, `PELORANT_BATCH_LOST_AFTER_MS` | 15000, 90000000 | How often batches are checked, and when an unconfirmed submit is given up |

In a container, mount the spend folder and make it writable by user 65532.

## Testing against the stub

Put a marker in the model name or any message, text or query:
`[[stub:delay_ms=200]]`, `[[stub:rate_limit]]` (always), `[[stub:rate_limit=2]]` (first two tries),
`[[stub:server_error]]`, `[[stub:broken_stream]]`, `[[stub:no_usage]]`, `[[stub:refuse]]`.
The stub is deterministic. With a `response_schema` it returns a minimal value that fits. Its vectors are hashed bags of words, so texts that share words are close.

## Behaviour worth knowing

- Streams send `start` (`{"call_id"}`), `delta` (`{"text"}`), then one `done` or `error`.
- Response schemas are sent in the provider's strict mode: every property required, `additionalProperties: false`.
- A provider answer of 400, 401, 403, 404, 413, 422 or 429 costs nothing. A 5xx, 408, 409, timeout, broken stream or success without usage is charged the full reservation.
- A half-written last line left by a crash is cut at startup, after copying the file to `ledger.jsonl.damaged-<time>`. Any other damage refuses all paid calls until a person repairs it.
- Resubmitting a batch's `request_id` returns the same batch, whatever the new body says.
- A rerank input that is too long returns `too_long` without a position: the server does not say which text it was.
- Logs hold IDs, sizes, times, costs and codes.

## Code

`service.rs` routes and runs the attempt loop, `ledger.rs` holds the money, `batch.rs` follows batches, `adapters/` has one file per kind of provider behind the `Adapter` trait.

## Checks

`cargo fmt --check && cargo clippy --all-targets -- -D warnings && cargo test`. Tests use a local fake provider and temporary folders.
