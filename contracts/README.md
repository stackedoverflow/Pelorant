# Contracts

Everything two parts of Pelorant must agree on lives here. Code follows contracts, never the reverse.

- Only the reviewer (Opus) changes a file here. If one looks wrong, stop and report it.
- Files in `golden/` are test vectors. Every language that implements a contract must reproduce them exactly.
- Money is a whole number of nano-dollars (1 dollar = 1,000,000,000). Time is whole milliseconds, or microseconds where a name ends in `_us`.
- Weights are whole basis points (10,000 = 1.0). Scores and thresholds stored in manifests are whole millionths.
- IDs are UUIDv7 unless stated. Times are UTC in RFC 3339 format.
