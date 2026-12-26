# Scope, storage and isolation

## Token

Ed25519-signed JWT, at most 15 minutes. Claims: `sub` (user), `org`, `sid` (session), `iat`, `exp`, `iss` = `pelorant`, `aud` = `gateway` or `platform`. Nothing else: no role, group or domain. A platform admin's token has no `org`, and none is issued for the gateway. `alg` other than `EdDSA` is refused.

The server loads roles, groups and grants from Postgres on every request, so a removal applies to the next request. They also refuse a token whose `sid` no longer has a row in `auth_sessions`, so signing out works at once. During a streamed answer, check again before the first token and at the end.

A request may name a domain, release or document. The server resolves the name inside the token's organisation. **If the object belongs to someone else or doesn't exist, the reply is the same 404**, with the same body and no difference a caller can use.

`token_signing` holds the Ed25519 seed as 64 hex characters, and only the platform reads it. `token_public` holds the public key the same way, for the gateway: a service that only checks tokens must not be able to make them. Clocks may differ by 30 seconds.

**Refresh tokens** rotate on every use and only their SHA-256 is stored. A family is one sign-in and everything rotated from it. Using a rotated token again ends the whole family. A token lasts 14 days, and a family 90 days at most. A client must send only one refresh at a time.

**Known limit:** email addresses are unique across the installation, so an organisation admin who adds a member can learn that an address is already in use, but not where.

## Postgres

- `pelorant_owner` runs migrations. Services connect as `pelorant_app`: no superuser, no `BYPASSRLS`, owns nothing.
- Each tenant table has `org_id uuid NOT NULL`, row security enabled **and forced**, and a policy on `org_id = nullif(current_setting('pelorant.org', true), '')::uuid` for reading and writing.
- `schema.sql` holds the tables and policies. `pelorant_owner` needs `BYPASSRLS`, because the access functions read the access tables as their owner. **Never test isolation as `pelorant_owner`:** it sees everything.
- Set `pelorant.org` and `pelorant.user` (and in jobs `pelorant.system` and `pelorant.groups`) with `set_config(name, value, true)` inside the transaction. Never for the whole connection.
- Primary, unique and foreign keys on tenant tables include `org_id`, so an error can't reveal another tenant's row. The exceptions are single server-made UUID keys, the refresh token hash, and email.
- Content tables (documents, questions, answers, traces, labels) also refuse a platform admin unless a grant for that organisation exists, is not expired and is not revoked. The policy itself checks this against the database clock.
- Services check `permissions.json` first. The database refuses the dangerous writes again: only an organisation admin changes people, roles, groups and grants, and only a domain's owner or an organisation admin changes its documents, releases and traffic.
- `pelorant.system` is set only by job workers and eval runs. The gateway never sets it.
- Tables without `org_id` are listed with a reason in `platform/migrations/global_tables.txt`. Any other table without a policy fails the tests.

## Qdrant

- Collection name: `chunks_<first 12 of SHA-256 of provider/model/dimensions>`. Named vectors: `dense` (cosine) and `keyword` (built-in BM25, IDF modifier).
- Point ID: UUIDv5 of `<index_id>:<chunk_id>` in namespace `6f1d6f3e-6a55-5c38-9a35-1f0f3a1c7d21`.
- Payload, all indexed: `tenant` = `<org_id>:<domain_id>` (`is_tenant: true`), `org_id`, `domain_id`, `index_id`, `document_id`, `version`, `chunk_id`, `access` (list of group IDs), `effective_from` and `effective_to` (whole days since 1970-01-01). Never text, titles or names.
- Every search sends `must`: exact `tenant`, exact `index_id`, `access` any of the caller's groups, dates covering `as_of`; and `must_not`: tombstoned documents. An empty group list means no search, and no results.
- Keyword statistics (`idf.corpus`) use `tenant` and `index_id`, never the caller's groups.
- `tenant` is always matched exactly. Matching any of several tenants is not expressible in our client. Neither is fetching by ID.
- After a search, text is loaded from Postgres under row security, which checks access a second time. A passage found but refused there is dropped, recorded as `access_blocked`, and raises an alert, because the two should always agree.

## Files

- Bucket `pelorant`. Key: `org/<org_id>/<kind>/<sha256 of plain bytes>`. Kinds: `original`, `parsed`, `prompt`, `artifact`.
- Encrypted before upload with AES-256-GCM: a 32-byte data key per organisation, a fresh 12-byte nonce per object, and the object key as associated data. File layout: `ASY1`, nonce, ciphertext with tag.
- Each organisation's data key is stored in Postgres, wrapped with AES-256-GCM by the key in `object_master_key`, with the organisation ID (lowercase, hyphenated) as associated data. A wrapped key is a 12-byte nonce, then the ciphertext with its tag. Deleting an organisation deletes its key.

## Tombstones

See `tombstones` in `schema.sql`. Each organisation has a `tombstone_version`, raised in the same transaction. Read it at the start of a request, and again before the first token and at the end. If a cited or packed document was removed in between, stop with `access_removed`.
