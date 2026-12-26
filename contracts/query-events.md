# Asking a question

`POST /v1/ask` on the gateway. Body: `domain_id`, `question` (1 to 4,000 characters), optional `session_id`, optional `as_of` (date, default today), optional `release_id`. Naming a release needs the action `question.ask_as_release` and marks the request `experiment`.

**Eval requests** add `eval`: `{run_id, question_id, role, as_groups?}`. This also needs `question.ask_as_release`, and `release_id`. The run must exist in this domain and be `running`. The trace then has `kind` = `eval`, `traffic` = `simulated`, and the run, question and role given. `as_groups` lists access groups: the answer uses only what both the caller and those groups can read. It can narrow access, never widen it. An eval request always starts its own session and never uses the answer cache. Its model calls carry `purpose` = `eval`, and the budget named by `PELORANT_EVAL_BUDGET`.

The response is server-sent events. Each has `event`, and `data` with `seq` (from 1, no gaps) and its own fields.

| Event | Fields | Rule |
|---|---|---|
| `accepted` | `trace_id`, `session_id`, `release` (`id`, `display`), `role` (`live` or `candidate`) | Always first |
| `stage` | `name`, `status`, `ms` | One per finished stage |
| `sources` | `passages`: `passage` (number from 1), `chunk_id`, `document_id`, `title`, `version`, `page`, `text` | Before any answer text. Only passages in the prompt |
| `delta` | `text` | Answer text, in order |
| `citation` | `start`, `end`, `passages`, `check` (`supported`, `partly`, `unsupported`, `not_checked`) | After the text it covers |
| `done` | `outcome`, `degraded`, `why`, `usage`, `timing`, `cached` | Last, unless `error` |
| `error` | `code`, `message`, `trace_id` | Last |

`outcome`:

- `answered`
- `refused`: `sources` then holds the nearest readable passages, and no `delta` was sent
- `incomplete`: the answer stopped early (deadline, length or a broken stream). Text already shown stays, marked incomplete
- `access_removed`: a source was withdrawn, or there was no time to confirm it wasn't. The screen must clear the answer and its sources

`usage` holds `input_tokens`, `output_tokens`, `cost_nano` and `estimated`. `estimated` is true when any call's figures are the model layer's estimate and aren't all zero, or a call was cut off before reporting. A local model with nothing to report doesn't make a total approximate. Show such totals as approximate.

Error codes: `bad_request` 400, `unauthorised` 401, `not_found` 404, `rate_limited` 429, `no_release` 409, `models_unavailable` 503, `deadline` 504, `internal` 500. Before `accepted`, use the HTTP status; after it, the `error` event.

Citations in model output are `[n]`, with n a passage number from the prompt. The gateway strips markers from `delta` text and turns them into `citation` events. A number that wasn't in the prompt is dropped and recorded as `invented_source`.

The answer's shape, and the `NOT_IN_SOURCES` signal, are in `answer-format.md`. Hold back output until it is clear that the reply isn't that signal.

Answers are plain text with light Markdown: paragraphs, lists, tables, bold. No raw HTML, images or outside links. The gateway makes this true before anything leaves, for the stream, the record and the cache alike:

- An image is removed. A Markdown link becomes its text. A tag is removed, and its text stays.
- A web or mail address stays, as plain text, only when a passage in the prompt has exactly that address. Otherwise it becomes "[link removed]".
- Text is held back while it could still be the start of one of these, so half a link never shows.
- The record gets the decision `link_removed` with the count, and `why` says so. The addresses themselves aren't recorded: they may carry data out.
