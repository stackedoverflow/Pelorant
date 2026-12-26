# What Pelorant uses

Every direct component we plan to use, checked live on 25 December 2026 against its registry and GitHub. The work order is in [build-plan.md](build-plan.md). Nothing is installed in this repo yet: phase 0 turns these into lockfiles.

## Short answer

- **Archived:** none. No package below is withdrawn or marked deprecated.
- **Latest:** all libraries and all 6 services are at their newest stable release. The exceptions are the language choices below.
- **Not covered:** packages that these packages pull in. `make stack-check` and `cargo-deny` will cover those in phase 0.

## Where we don't use the newest, or need care

- **Python 3.14.11, not 3.15.3.** Docling needs a package (tree-sitter) that has no 3.15 build yet.
- **TypeScript 7.1.2 for the app, 5.9.3 for one tool.** `openapi-typescript` only accepts version 5, so it runs from its own folder. It writes plain type files that version 7 reads.
- **Biome instead of ESLint.** ESLint's TypeScript plugin rejects version 7.
- **Postgres 19.0 is a first release, five weeks old.** asyncpg lists support for 19. sqlx's own tests stop at 17, so phase 0 tests it first and falls back to 18.7.
- **typer is one step behind (0.29.5 is newest).** Docling 2.159.2 needs a version below 0.28, and both live in one Python workspace.
- **Node 24, not 26.** It is already installed, supported until April 2028, and the web build passed on it.
- **`gpt-6-luna` has no dated version.** OpenAI could change it under the same name. The build plan explains how we catch that.
- **pytrec-eval-terrier has no Linux ARM build.** It is used in tests only, so they run on the Mac or on Intel.

## Languages and tools

| Component | Version | Newest | Support ends | Note |
|---|---|---|---|---|
| Rust | 1.101.0 | 1.101.0 | Replaced by each new release | Gateway only |
| Python | 3.14.11 | 3.15.3 | 2030-10-31 | Platform and evals |
| Node | 24.22.2 (LTS) | 26.15.1 | 2028-04-30 | Already on this Mac |
| uv | 0.14.0 | 0.14.0 | | Python packages |
| oha | 1.17.0 | 1.17.0 | | Load tests |
| make | 3.81 or later | | | Already on macOS |

Containers need Docker with Compose. This Mac uses OrbStack, which is not open source, but any Docker engine works.

## Services

| Component | Version | Released | Licence | Last repo activity | Used for | Image or tag |
|---|---|---|---|---|---|---|
| [Postgres](https://github.com/postgres/postgres) | 19.0 | 2026-11-19 | PostgreSQL | 2026-12-25 | Metadata, labels, audit log, job queue | `postgres:19.0` |
| [Qdrant](https://github.com/qdrant/qdrant) | 1.21.0 | 2026-12-21 | Apache-2.0 | 2026-12-25 | Dense and keyword search | `qdrant/qdrant:v1.21.0` |
| [SeaweedFS](https://github.com/seaweedfs/seaweedfs) | 4.59 | 2026-12-21 | Apache-2.0 | 2026-12-25 | S3-compatible file storage | `chrislusf/seaweedfs:4.59` |
| [caddy](https://github.com/caddyserver/caddy) | 2.11.9 | 2026-11-05 | Apache-2.0 | 2026-12-24 | Serves the web app, and puts both APIs behind one address | `caddy:2.11.9-alpine` |
| [text-embeddings-inference](https://github.com/huggingface/text-embeddings-inference) | 1.10.1 | 2026-12-02 | Apache-2.0 | 2026-12-08 | Reranking | `cpu-arm64-1.10.1` or `cpu-1.10.1` |
| [llama.cpp](https://github.com/ggml-org/llama.cpp) | 1.2.0 | 2026-12-16 | MIT | 2026-12-25 | Optional local models | `server-v1.2.0` |
| [vLLM](https://github.com/vllm-project/vllm) | 0.35.0 | 2026-12-08 | Apache-2.0 | 2026-12-25 | Optional, NVIDIA GPU only, untested here | `vllm/vllm-openai:v0.35.0` |

## Rust libraries (gateway)

| Component | Version | Released | Licence | Last repo activity | Used for |
|---|---|---|---|---|---|
| [axum](https://github.com/tokio-rs/axum) | 0.8.9 | 2026-04-14 | MIT | 2026-12-23 | Web server |
| [tokio](https://github.com/tokio-rs/tokio) | 1.55.0 | 2026-12-20 | MIT | 2026-12-24 | Async runtime |
| [tower-http](https://github.com/tower-rs/tower-http) | 0.7.1 | 2026-08-31 | MIT | 2026-12-19 | HTTP middleware |
| [reqwest](https://github.com/seanmonstar/reqwest) | 0.13.5 | 2026-09-08 | MIT OR Apache-2.0 | 2026-12-21 | Calls to model servers |
| [sqlx](https://github.com/launchbadge/sqlx) | 0.9.1 | 2026-11-18 | MIT OR Apache-2.0 | 2026-12-20 | Postgres access |
| [qdrant-client](https://github.com/qdrant/rust-client) | 1.21.0 | 2026-12-21 | Apache-2.0 | 2026-12-24 | Vector search |
| [jsonwebtoken](https://github.com/Keats/jsonwebtoken) | 12.0.0 | 2026-11-13 | MIT | 2026-12-05 | Token checks |
| [serde](https://github.com/serde-rs/serde) | 1.0.230 | 2026-12-08 | MIT OR Apache-2.0 | 2026-12-24 | Serialisation |
| [serde_json](https://github.com/serde-rs/json) | 1.0.157 | 2026-12-07 | MIT OR Apache-2.0 | 2026-12-07 | JSON |
| [serde_jcs](https://github.com/l1h3r/serde_jcs) | 1.0.0 | 2026-12-17 | MIT OR Apache-2.0 | 2026-12-17 | Canonical JSON for release IDs |
| [tiktoken-rs](https://github.com/zurawiki/tiktoken-rs) | 0.12.1 | 2026-09-24 | MIT | 2026-09-24 | Token estimates |
| [moka](https://github.com/moka-rs/moka) | 0.12.16 | 2026-08-09 | (MIT OR Apache-2.0) AND Apache-2.0 | 2026-12-12 | Answer cache |
| [arc-swap](https://github.com/vorner/arc-swap) | 1.9.5 | 2026-11-09 | MIT OR Apache-2.0 | 2026-11-09 | Atomic release swap |
| [tracing](https://github.com/tokio-rs/tracing) | 0.1.45 | 2026-12-14 | MIT | 2026-12-23 | Structured logs |
| [opentelemetry](https://github.com/open-telemetry/opentelemetry-rust) | 0.33.1 | 2026-10-09 | Apache-2.0 | 2026-12-25 | Traces |
| [opentelemetry-otlp](https://github.com/open-telemetry/opentelemetry-rust) | 0.33.1 | 2026-10-09 | Apache-2.0 | 2026-12-25 | Trace export |
| [opentelemetry_sdk](https://github.com/open-telemetry/opentelemetry-rust) | 0.33.1 | 2026-10-09 | Apache-2.0 | 2026-12-25 | Trace export |
| [tracing-opentelemetry](https://github.com/tokio-rs/tracing-opentelemetry) | 0.34.0 | 2026-09-23 | MIT | 2026-12-03 | Joins logs and traces |
| [utoipa](https://github.com/juhaku/utoipa) | 6.0.0 | 2026-09-22 | MIT OR Apache-2.0 | 2026-12-24 | OpenAPI file |
| [trybuild](https://github.com/dtolnay/trybuild) | 1.0.128 | 2026-12-16 | MIT OR Apache-2.0 | 2026-12-16 | Compile-fail tests |
| [testcontainers](https://github.com/testcontainers/testcontainers-rs) | 0.29.2 | 2026-12-12 | MIT OR Apache-2.0 | 2026-12-22 | Tests on real services |
| [cargo-deny](https://github.com/EmbarkStudios/cargo-deny) | 0.22.3 | 2026-12-03 | MIT OR Apache-2.0 | 2026-12-08 | Licence and advisory checks |
| [aws-lc-rs](https://github.com/aws/aws-lc-rs) | 1.20.0 | 2026-12-12 | ISC AND (Apache-2.0 OR ISC) | 2026-12-23 | File encryption |
| [futures-util](https://github.com/rust-lang/futures-rs) | 0.3.34 | 2026-08-11 | MIT OR Apache-2.0 | 2026-12-21 | Reading streams |
| [sha2](https://github.com/RustCrypto/hashes) | 0.11.3 | 2026-11-30 | MIT OR Apache-2.0 | 2026-12-25 | Content hashes |
| [time](https://github.com/time-rs/time) | 0.3.55 | 2026-08-01 | MIT OR Apache-2.0 | 2026-10-16 | Dates and times |
| [tracing-subscriber](https://github.com/tokio-rs/tracing) | 0.3.24 | 2026-12-14 | MIT | 2026-12-23 | Log output |
| [uuid](https://github.com/uuid-rs/uuid) | 1.30.0 | 2026-12-22 | Apache-2.0 OR MIT | 2026-12-22 | IDs |
| [rusty-s3](https://github.com/paolobarbolini/rusty-s3) | 0.12.0 | 2026-11-18 | BSD-2-Clause | 2026-12-07 | Signed requests to file storage |
| [unicode-normalization](https://github.com/unicode-rs/unicode-normalization) | 0.1.26 | 2026-10-16 | (MIT OR Apache-2.0) AND Unicode-3.0 | 2026-10-29 | Same text, same positions |
| [jsonschema](https://github.com/Stranger6667/jsonschema) | 0.67.0 | 2026-12-20 | MIT | 2026-12-25 | Checking traces against the contract (tests only) |
| [tempfile](https://github.com/Stebalien/tempfile) | 3.27.0 | 2026-03-11 | MIT OR Apache-2.0 | 2026-12-11 | Temporary folders (tests only) |

## Python libraries (platform and evals)

| Component | Version | Released | Licence | Last repo activity | Used for |
|---|---|---|---|---|---|
| [fastapi](https://github.com/fastapi/fastapi) | 0.168.4 | 2026-12-21 | MIT | 2026-12-25 | Admin API |
| [uvicorn](https://github.com/Kludex/uvicorn) | 0.58.0 | 2026-12-16 | BSD-3-Clause | 2026-12-23 | API server |
| [pydantic](https://github.com/pydantic/pydantic) | 2.14.4 | 2026-11-19 | MIT | 2026-12-24 | Typed records |
| [sqlalchemy](https://github.com/sqlalchemy/sqlalchemy) | 2.1.10 | 2026-12-04 | MIT | 2026-12-24 | Database access |
| [asyncpg](https://github.com/MagicStack/asyncpg) | 0.32.0 | 2026-10-06 | Apache-2.0 | 2026-10-08 | Postgres driver |
| [alembic](https://github.com/sqlalchemy/alembic) | 1.20.1 | 2026-10-22 | MIT | 2026-12-24 | Migrations |
| [qdrant-client](https://github.com/qdrant/qdrant-client) | 1.21.0 | 2026-12-21 | Apache-2.0 | 2026-12-24 | Indexing |
| [docling](https://github.com/docling-project/docling) | 2.159.2 | 2026-12-23 | MIT | 2026-12-24 | Document parsing |
| [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) | 5.16.0 | 2026-12-21 | BSD-3-Clause or Apache-2.0 | 2026-12-25 | Plain-text parser and page images |
| [boto3](https://github.com/boto/boto3) | 1.45.8 | 2026-12-23 | Apache-2.0 | 2026-12-23 | S3 client |
| [cryptography](https://github.com/pyca/cryptography) | 51.0.1 | 2026-12-04 | Apache-2.0 OR BSD-3-Clause | 2026-12-24 | Per-organisation encryption |
| [joserfc](https://github.com/authlib/joserfc) | 1.8.0 | 2026-11-03 | BSD | 2026-12-15 | Token signing |
| [argon2-cffi](https://github.com/hynek/argon2-cffi) | 25.1.0 | 2025-06-03 | MIT | 2026-12-22 | Password hashing |
| [httpx](https://github.com/encode/httpx) | 0.29.0 | 2026-11-26 | BSD-3-Clause | 2026-11-26 | HTTP client |
| [opentelemetry-sdk](https://github.com/open-telemetry/opentelemetry-python) | 1.46.2 | 2026-12-17 | Apache-2.0 | 2026-12-25 | Traces |
| [opentelemetry-exporter-otlp-proto-http](https://github.com/open-telemetry/opentelemetry-python) | 1.46.2 | 2026-12-17 | Apache-2.0 | 2026-12-25 | Trace export |
| [openinference-semantic-conventions](https://github.com/Arize-ai/openinference) | 0.1.48 | 2026-12-03 | Apache-2.0 | 2026-12-25 | Trace field names |
| [rfc8785](https://github.com/trailofbits/rfc8785.py) | 0.1.4 | 2024-09-27 | Apache-2.0 | 2026-12-23 | Canonical JSON for release IDs |
| [numpy](https://github.com/numpy/numpy) | 2.5.5 | 2026-11-15 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | 2026-12-25 | Statistics |
| [scipy](https://github.com/scipy/scipy) | 1.18.1 | 2026-08-21 | BSD | 2026-12-24 | Statistics |
| [typer](https://github.com/fastapi/typer) | 0.27.3 | 2026-10-06 | MIT | 2026-12-19 | The `pelorant` command |
| [ir-measures](https://github.com/terrierteam/ir_measures) | 0.4.3 | 2025-11-25 | Apache-2.0 | 2026-10-27 | Reference metrics (tests only) |
| [pytrec-eval-terrier](https://github.com/terrierteam/pytrec_eval) | 0.5.11 | 2026-10-16 | MIT | 2026-10-16 | Needed by ir-measures (tests only) |
| [hypothesis](https://github.com/HypothesisWorks/hypothesis) | 6.179.0 | 2026-12-25 | MPL-2.0 | 2026-12-25 | Property tests |
| [pytest](https://github.com/pytest-dev/pytest) | 9.2.0 | 2026-10-27 | MIT | 2026-12-24 | Test runner |
| [ruff](https://github.com/astral-sh/ruff) | 0.17.8 | 2026-12-17 | MIT | 2026-12-24 | Lint and format |
| [mypy](https://github.com/python/mypy) | 2.5.0 | 2026-12-16 | MIT | 2026-12-25 | Type checks |
| [import-linter](https://github.com/import-linter/import-linter) | 2.18 | 2026-12-17 | BSD | 2026-12-22 | Bans unscoped imports |
| [schemathesis](https://github.com/schemathesis/schemathesis) | 4.36.5 | 2026-12-22 | MIT | 2026-12-25 | API contract tests |

## Web libraries

| Component | Version | Released | Licence | Last repo activity | Used for |
|---|---|---|---|---|---|
| [react](https://github.com/react/react) | 19.3.1 | 2026-10-14 | MIT | 2026-12-25 | Interface |
| [react-dom](https://github.com/react/react) | 19.3.1 | 2026-10-14 | MIT | 2026-12-25 | Interface |
| [vite](https://github.com/vitejs/vite) | 8.4.6 | 2026-12-24 | MIT | 2026-12-25 | Build |
| [@vitejs/plugin-react](https://github.com/vitejs/vite-plugin-react) | 6.4.0 | 2026-12-22 | MIT | 2026-12-24 | React support in Vite |
| [typescript](https://github.com/microsoft/TypeScript) | 7.1.2 | 2026-12-17 | Apache-2.0 | 2026-12-23 | Type checks |
| [react-aria-components](https://github.com/adobe/react-spectrum) | 1.23.0 | 2026-12-02 | Apache-2.0 | 2026-12-23 | Accessible behaviour, unstyled |
| [@tanstack/react-query](https://github.com/TanStack/query) | 5.108.9 | 2026-12-18 | MIT | 2026-12-25 | Server data |
| [@tanstack/react-router](https://github.com/TanStack/router) | 1.172.1 | 2026-12-23 | MIT | 2026-12-25 | Routes and URL state |
| [@tanstack/react-virtual](https://github.com/TanStack/virtual) | 3.15.4 | 2026-12-18 | MIT | 2026-12-23 | Long tables |
| [openapi-typescript](https://github.com/openapi-ts/openapi-typescript) | 7.13.0 | 2026-02-11 | MIT | 2026-11-29 | API types, in its own folder |
| [dompurify](https://github.com/cure53/DOMPurify) | 3.5.2 | 2026-12-20 | MPL-2.0 OR Apache-2.0 | 2026-12-24 | Sanitises rendered output |
| [vitest](https://github.com/vitest-dev/vitest) | 5.1.2 | 2026-11-25 | MIT | 2026-12-24 | Unit tests |
| [@playwright/test](https://github.com/microsoft/playwright) | 1.66.1 | 2026-12-17 | Apache-2.0 | 2026-12-25 | Browser tests and screenshots |
| [@axe-core/playwright](https://github.com/dequelabs/axe-core-npm) | 4.14.1 | 2026-11-24 | MPL-2.0 | 2026-12-23 | Accessibility checks |
| [stylelint](https://github.com/stylelint/stylelint) | 18.3.0 | 2026-12-23 | MIT | 2026-12-23 | Bans raw hex colours |
| [@biomejs/biome](https://github.com/biomejs/biome) | 2.6.12 | 2026-12-22 | MIT OR Apache-2.0 | 2026-12-24 | Lint and format |

## Models

Set in config and reached only through our model layer, so each can be swapped.

| Model | Job | Runs | Price per million tokens | Note |
|---|---|---|---|---|
| [gpt-6-luna](https://developers.openai.com/api/docs/models/gpt-6-luna) | Answers, draft test questions | OpenAI | $0.10 in, $0.50 out | No shutdown date found |
| [text-embedding-3-small](https://developers.openai.com/api/docs/guides/embeddings) | Embedding | OpenAI | $0.02 | 1,536 numbers per vector. OpenAI's newest embedding generation |
| [text-embedding-3-large](https://developers.openai.com/api/docs/guides/embeddings) | Compared in phase 0 | OpenAI | $0.13 | 3,072 numbers per vector |
| [ms-marco-MiniLM-L6-v2](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2) | Reranking, default for now | Docker, local | Free | Apache-2.0, commit `233902d25c44`. Reads at most 512 tokens |
| [gte-reranker-modernbert-base](https://huggingface.co/Alibaba-NLP/gte-reranker-modernbert-base) | Reranking, being compared | Docker, local | Free | Apache-2.0, commit `f7481e605550`. Slower on this Mac, and needs its memory limit lowered to start |
| Not chosen yet | Judge | | | Must be from a different family than the answer model |
| [Granite 4.2 3B](https://huggingface.co/ibm-granite/granite-4.2-3b-GGUF) | Proves a local swap works | Docker, local | Free | Apache-2.0, commit `c40945d71cd9` |
| [docling-layout-heron](https://huggingface.co/docling-project/docling-layout-heron), [docling-models](https://huggingface.co/docling-project/docling-models) | Reading pages and tables | Local | Free | Apache-2.0 and CDLA-Permissive-2.0 |

## Data and font

| Item | Version | Licence | Note |
|---|---|---|---|
| [Archivo](https://github.com/Omnibus-Type/Archivo) | 2.001 | OFL-1.1 | Font, served by us |
| [SciFact](https://github.com/allenai/scifact) | BEIR copy | CC BY-NC 2.0 | Non-commercial, so never committed. Repo quiet since 2023, not archived |
| [NFCorpus](https://github.com/beir-cellar/beir/wiki/Datasets-available) | BEIR copy | Unclear | One copy says CC BY-SA 4.0, another states none. Never committed |

## Left out on purpose

- **MinIO:** archived in April 2026. SeaweedFS replaces it.
- **ESLint and typescript-eslint:** current, but the plugin rejects TypeScript 7.
- **confseq:** the reference statistics package. Last release was January 2023, with no ready-built packages.
- **Phoenix:** current, but its licence is not a standard open-source one. It stays an optional place to send traces, not something we ship.
- **pgvector and pg_textsearch:** current, but pg_textsearch's keyword statistics include rows hidden by row security.
- **EnterpriseRAG-Bench:** current and MIT. It has over 500,000 documents, which doesn't fit the $1 budget.

## What was tested together

- **Python:** the exact versions above resolve together on 3.14 for this Mac and for Linux on ARM and Intel, except the test-only package noted above.
- **Web:** the exact versions above install, type-check and build together on Node 24.22.2.
- **Rust:** not tested, because Rust isn't installed on this Mac yet. The trace libraries' declared version ranges match.
- **Services:** only Qdrant was run. The other image tags exist but haven't been started. No OpenAI call has been made.
