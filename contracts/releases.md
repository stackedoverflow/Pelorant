# Documents, releases and deletion

`schema.sql` holds the tables, `api.d.ts` the endpoints, `canonical-json.md` the IDs.

## Jobs

| Kind | Payload (IDs only) | Dedupe key |
|---|---|---|
| `document.parse` | `domain_id`, `document_id` | `parse:<document_id>:<sha256 of the version name>` |
| `index.build` | `domain_id`, `index_id` | `index:<domain_id>:<index_id>` |
| `document.purge` | `domain_id`, `document_id`, `tombstone_id` | `purge:<tombstone_id>` |
| `eval.run` | `domain_id`, `run_id` | `run:<run_id>` |

- Any job may be killed at any moment and run again. Each step first checks what is already done, so a second run adds nothing and pays for nothing twice.
- A parse job handles every version of its document that has no parsed text yet.
- Progress names a stage by a short code. Errors are codes, never messages that could quote a document.

## Documents

- A version is `ready` when its parsed text and chunks are stored, `failed` when its job failed, `parsing` while its job runs, otherwise `waiting`. A document shows the state of its newest version.
- **The current version** is the one in force today with the latest `effective_from`; on a tie, the one uploaded last. A release includes every version that isn't deleted, so questions about an earlier date still work.
- The first parser listed in the release's manifest is the one used. The plain-text parser's result is stored beside it only for comparison.
- `chunks.chunker` is `<name>:<version>:<max_tokens>:<overlap_tokens>`, so changing a setting makes new chunks and leaves the old ones for older releases.
- Joining every chunk's spans must cover all text except whitespace. If it doesn't, the version gets the problem `text_lost_in_chunks`, and the release can't be built until someone fixes it.
- `chunks.content_sha256` is the SHA-256 of the text sent for embedding: `context`, a line feed, then `text`; or only `text` when there is no context. The reranker and the prompt see the same string.
- Changing a document's groups updates the search index before the change is saved when groups are removed, and after it when groups are added. So search is never wider than the database.

## Stored embeddings

- Key: `model` = `<provider>/<model>/<revision>/<dimensions>`, and `input_sha256` = `content_sha256`. Look here before every embedding call, and save each batch before asking for the next one.
- They belong to one domain and are never shared between domains or organisations. Sharing would reveal that someone else holds the same text.

## Releases

- A release and its index are created together, in one transaction, with the build job. If an index with that `index_id` is already `ready`, no job is needed. The same manifest gives the same `release_id`, so asking again returns the release that exists.
- The state shown: `building` or `failed` from its index; `live` if traffic points at it; `retired` if it was live before; otherwise `ready`.
- An index becomes `ready` only after counting: the points in Qdrant must equal the chunks expected.
- `embedding.revision`, `reranker.revision` and `generation.revision` come from the model layer's own answer, never from the caller.
- A domain without a tuned refusal threshold uses -100000000, which never refuses on score, and every screen that shows the release says "Refusal threshold not tuned".
- `traffic_history.before` and `after` hold `live_release`, `candidate_release`, `share_bp` and `shadow_bp`, named as in `domain_traffic`.
- **Promotion** writes `domain_traffic` and `traffic_history` in one transaction and locks the domain's traffic row, so two people can't both win. It is allowed in three cases:
  - it is the domain's first live release
  - `decision_id` names the newest decision of a run comparing exactly the release live now with this one, and it says `promote`
  - a `reason` is given. It is stored, and shown as "Promoted without the gate" wherever the release appears
- A release can't be promoted or rolled back to when the embedding, reranker or answer model it names isn't the one the model layer runs now: it would refuse every question. The error is `models_changed` and names the model. If the model layer can't be reached within 3 seconds the change goes ahead, because rolling back must work in an outage, and the audit record says `models_checked: false`.
- **Documents the reader can't open** are never named in a release. Its detail, its changes and the jobs list leave out their IDs, titles, versions and dates. The manifest shown has them removed, with `documents_hidden` for how many. Changes to them become one change with the path `documents_hidden`, whose `after` is how many changed. A job about one has a null `subject_id`. So the manifest shown may not hash to the `release_id`, and the screen says so when `documents_hidden` is above 0.
- A request being answered keeps the release it started with. The next question uses the new one.

## Deletion

1. In one transaction: write the tombstone, set `deleted_at` when the whole document goes, raise the organisation's `tombstone_version`, and queue the purge. From that moment no answer can use it.
2. The purge removes, in this order: Qdrant points, chunks and parsed text, stored embeddings that no remaining chunk uses, files that nothing else refers to, and the question, prompt and answer texts of every trace that had the document in its prompt. In those traces it blanks `matched_words` and `claims[].checks[].detail`, replaces the document's title wherever it appears in `why`, and adds `text_purged` to `amended`.
   Before it looks for traces it takes the lock `traces:<org_id>` alone and lets it go. The gateway holds the same lock, shared, from its last check of what a record may keep until the record is stored. So a record is either there to be cleaned, or was checked after the deletion.
3. Then it checks: it looks for the document in each of those places again and stores the counts in `tombstones.removed`. If anything is left, the job fails and says where by code.
- **Test questions** whose evidence is in the document are deleted, because they quote it. So is the stored copy of every test set that quotes it, which each run keeps. A run that needs that copy can't be continued (409), and its report stays, without those questions' texts, expected answers and notes. The final check looks in these places too, and `removed` counts them as `test_questions` and `test_set_copies`.
- The document row stays, with its title replaced by an empty string, so old records still resolve.
- Existing releases that listed the document get `amended_at`. Their scores no longer describe what they serve, and every screen says so.
- What this can't reach: backups, and whatever a hosted model provider keeps. `SECURITY.md` and the delete dialog both say so.
