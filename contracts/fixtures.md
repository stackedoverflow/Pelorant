# Fixture files

Everything under `fixtures/` for the two fictional organisations. All fictional documents say "Fictional document for the Pelorant demo" on every page.

## Layout

```
fixtures/<org>/<domain>/
  facts.yaml          the ledger, written first
  docs/<doc_id>.v<N>.md     source text, one file per version
  questions.<set>.jsonl     set is dev, sealed, regression or adversarial
fixtures/build/       generated PDFs and gold files, git-ignored, rebuilt by `make fixtures`
```

Organisations and domains: `halden-rail/hr-policy`, `halden-rail/signal-maintenance`, `orrin-vale/filings`.

## Ledger

`documents`: `doc_id`, `title`, `family` (documents that share questions), `split` (`dev` or `sealed`), `versions` with `version`, `effective_from` and optional `effective_to`, and `access` (groups that may read it: `all-staff`, `managers`, `hr-team`, `engineers`, `signal-leads`).

`facts`: `fact_id`, `doc_id`, `version`, `statement`, `quote` (the exact words in the document), `key` (see `answer-key.schema.json`), `topic`, and `table` when it sits in a table: `table_id`, `row` and `column`, counted from 0 with row 0 as the header. The first cell's text and the header text are also accepted.

`conflicts` (optional): pairs of documents that disagree on purpose, and which one wins.

## Document source

Markdown with this front matter: `doc_id`, `title`, `version`, `effective_from`, `access`, `fictional: true`. Tables are pipe tables with a caption line `Table: <table_id> <caption>` just above them.

## Questions

One JSON object per line:

| Field | Meaning |
|---|---|
| `question_id` | `<domain>-<set>-0001` |
| `text` | As a real employee would type it |
| `type` | `lookup`, `multi_step`, `comparison`, `numeric`, `time_sensitive`, `conflicting_source`, `unanswerable` or `access_restricted` |
| `difficulty` | `easy`, `medium` or `hard` |
| `asker_groups` | Groups the asker belongs to |
| `as_of` | Date the question is asked |
| `key` | Typed answer key |
| `evidence` | List of `doc_id`, `version`, `quote`. Empty for `unanswerable` |
| `evidence_mode` | `all` or `any` |
| `cluster_id` | Shared by questions that are rephrasings of each other |
| `near_miss` | For `unanswerable` only: `{doc_id, reason}`: the document that looks relevant, and why it doesn't answer |
| `origin` | `generated` for anything an agent wrote |
| `accepted_by` | Always null until a person accepts it. No script or agent may fill it in |

`access_restricted` questions carry the evidence the asker may not see, and a `refusal` key with `no_access`.

## Checks (`make fixtures-check`)

1. Every file matches its format, and every key matches the schema.
2. Every fact's `quote` appears in its document version, and its key value appears in the quote.
3. Every question's evidence quote appears in the named document version.
4. No document family appears in both `dev` and `sealed`.
5. No two questions in a domain are near duplicates (shared words divided by all words of both, 0.8 or more, after removing common words), unless they share a `cluster_id`.
6. For `unanswerable`: no fact in the ledger answers it. Code can't fully decide this. The check fails when one fact covers 80% or more of the question's words, and `--closest` prints the five closest facts for a person to read.
7. Every `accepted_by` is null.
8. Every evidence version was in force on `as_of`, except where the question compares versions.
