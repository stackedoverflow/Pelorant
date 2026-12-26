# Model layer

One HTTP service, `models/`, on port 8090. It is the only code that knows a provider exists or holds a key. Callers name a job.

Every request carries `Authorization: Bearer <token>`, from `MODELS_TOKEN` or the file named by `MODELS_TOKEN_FILE`. Bodies are JSON. Unknown fields are an error.

## Settings: `config/models.toml`

- `[jobs]` maps `answer`, `judge`, `embed`, `rerank` and `draft` to a connection name. A missing job returns `not_configured`.
- `[connections.<name>]` holds `provider` (the name people see, such as `openai` or `local`; required), `adapter` (which API it speaks: `openai`, `tei_rerank` or `stub`), `base_url`, `model`, `family`, `pinned`, `hosted`, `key_env` (the name of an environment variable, never a key), limits, supported features, and prices in nano-dollars per token.
- `at_once` (optional) limits how many calls a connection runs at the same time. Others wait their turn, first come first served. A caller that disconnects or passes its deadline while waiting leaves the queue, and nothing is sent for it. A deadline that passes in the queue returns `deadline` and no charge. `call.queued_ms` says how long the wait was. The local reranker runs 1 at a time: it uses all its cores for one call, and two at once only make both slower.
- `[budgets]` maps a budget name to its limit in nano-dollars. `[spend] lifetime_limit` caps everything, for ever.
- Bad settings stop the service at startup with a message naming the field.

## Shared request fields

| Field | Meaning |
|---|---|
| `request_id` | Caller's ID, copied into the cost record |
| `purpose` | `live`, `shadow`, `eval`, `replay`, `trial` or `draft` |
| `budget` | Budget name. Required when the connection has any non-zero price |
| `org_id`, `release_id` | Optional, for cost reports only |
| `local_only` | If true, a hosted connection returns `local_only_violation` |
| `deadline_ms` | Time left for the whole call, retries included |
| `connection` | Optional override. Accepted only for `eval`, `replay` and `trial` |

## `POST /v1/generate`

Request adds `job` (`answer`, `judge` or `draft`), `messages` (`role` is `system`, `user` or `assistant`; `content` is a string), `max_output_tokens` (required), `reasoning` (`none`, `low`, `medium`, `high`; required, always sent on), optional `temperature_milli` (0 to 2000), optional `response_schema` (JSON Schema) and `stream`.

- `temperature_milli` with `reasoning` other than `none` is `unsupported_option` when the connection says so.
- Response: `text`, `finish` (`stop`, `length` or `refused`), `call`.
- With `stream: true` the response is server-sent events: `start`, then `delta` with `text`, then exactly one `done` (same body as above) or `error`. If the caller disconnects, the provider call is cancelled and the reserved cost is settled at the worst case.

`call` appears in every response from every job:

| Field | Meaning |
|---|---|
| `call_id` | Matches the cost record |
| `provider`, `model`, `model_reported`, `family`, `pinned`, `hosted` | What was asked for and what the provider says answered |
| `usage` | `input`, `cached_input`, `cache_write`, `output`, `reasoning` tokens. `source` is `provider` or `estimate` |
| `cost_nano` | Settled cost |
| `attempts` | Each try: `started_at`, `ms`, `outcome` |
| `timing` | `queued_ms`, `first_token_ms` (streams only), `total_ms` |

## `POST /v1/embed`

Request adds `texts` (1 to 256) and `kind` (`document` or `query`). Response: `vectors` in input order, `dimensions`, `call`.

- A text over the model's input limit returns `too_long` with its position. Never cut text. Empty text is `bad_request`.
- Adapters may add prefixes for `kind`. OpenAI models need none.

## `POST /v1/rerank`

Request adds `query` and `texts` (1 to 200). Response: `scores` in input order, in millionths from 0 to 1,000,000, and `call`.

## Batches

- `POST /v1/batches` takes `budget`, `purpose` and `items`: up to 5,000 generate requests, each with a unique `item_id`. The whole batch's worst-case cost is reserved first, at batch prices. Returns `batch_id`.
- `GET /v1/batches/{id}` returns `state` (`queued`, `running`, `done`, `failed` or `expired`) and counts.
- `GET /v1/batches/{id}/results` returns one result or error per `item_id`. Items may come back in any order.
- State survives a restart. Submitting the same `request_id` again returns the same batch and never pays twice.

## Reading state

- `GET /v1/connections` lists jobs and connections without `key_env` or any key.
- `GET /v1/spend` returns the lifetime limit, spent, reserved and remaining, with totals by budget, purpose and model.
- `GET /healthz` needs no token and calls no provider.

## Spending rules

1. A paid connection is refused with `paid_calls_off` unless the environment has `PELORANT_PAID_CALLS=on`.
2. Before sending, reserve the worst case: highest possible input tokens at the dearest input price, plus `max_output_tokens` at the output price. Reserve again for each retry.
3. Refuse with `over_budget` if spent + reserved + this call would pass the budget or the lifetime limit. Check and reserve are one atomic step.
4. Settle from the provider's reported usage. If usage is missing after a success, or the outcome is unknown (timeout, broken stream, 5xx, 408 or 409), settle at the full reservation.
5. The record is `$PELORANT_SPEND_DIR/ledger.jsonl`: one line per event (`reserve`, `settle`, `release`), flushed to disk before the provider is called. On startup, a reservation with no settlement counts as spent.
6. If the record can't be read, parsed, locked or written, every paid call returns `ledger_unavailable`. A missing file counts as an error unless `PELORANT_SPEND_INIT=yes` creates it.
7. `release` is allowed only when the provider certainly did no billable work: the request never reached it, or it answered 400, 401, 403, 404, 413, 422 or 429 before any output.
8. In a batch, an item costs nothing if the provider lists it with one of those statuses or as expired, or if the whole batch failed validation. An item that is simply missing, or whose result can't be read, costs its worst case.
9. A half-written last line, left by a crash, may be cut off at startup only if it starts like a line this service writes, doesn't parse, and every line before it does. Copy the original file beside it first and log a warning. Any other damage refuses all paid calls.

## Errors

`{"error": {"code", "message", "retryable", "position"?, "call"?}}`

| Code | HTTP |
|---|---|
| `bad_request`, `unsupported_option`, `too_long`, `local_only_violation` | 400 |
| `unauthorised` | 401 |
| `over_budget`, `paid_calls_off`, `ledger_unavailable` | 402 |
| `not_configured` | 409 |
| `rate_limited` | 429 |
| `provider_error`, `provider_auth` | 502 |
| `deadline` | 504 |

Retry only connection failures, 408, 409, 429 and 5xx, with jitter, honouring `Retry-After`, never past `deadline_ms`, and never after the first streamed token.

Messages never contain a key, request text or a raw provider body. Logs and spans hold IDs, sizes, times, costs and codes only.
