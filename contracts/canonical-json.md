# Canonical JSON and release IDs

- Canonical form is RFC 8785. The ID is the lowercase hex SHA-256 of the UTF-8 bytes. Rust uses `serde_jcs`, Python uses `rfc8785`.
- Manifests may hold only objects, arrays, strings, booleans, null and whole numbers from -(2^53-1) to 2^53-1. A decimal number is an error, not something to round.
- Strings are normalised to Unicode NFC before hashing. Object keys are plain ASCII in our schemas, but hashing must still sort any key by UTF-16 code units.
- A missing optional field and a null field are different. Leave optional fields out; never write null for "not set".
- Three IDs come from one manifest:
  - `index_id` covers `documents`, `parser`, `chunker`, `embedding` and `sparse`
  - `config_id` covers everything except `documents`
  - `release_id` covers everything
- Display numbers ("Release 13"), names, notes, authors, times, connection names and keys are never in a manifest.

Test vectors: `golden/canonical.json`.
