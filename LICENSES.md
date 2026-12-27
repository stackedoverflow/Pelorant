# Licences

Pelorant itself is under the [Apache License 2.0](LICENSE). This page lists the parts made by others.

Direct components we ship or run. Versions, dates and links are in `docs/stack.md`. Indirect dependencies are checked by `cargo deny` for Rust; the same check for Python and web packages isn't built yet.

## Shipped in this repo

| Item | Licence | Where |
|---|---|---|
| Archivo font, cut into two smaller files | SIL Open Font License 1.1 | `web/public/fonts/`, licence text beside it |
| Fictional documents and questions | Same as this repo: Apache-2.0 | `fixtures/` |

## Used to build the fictional PDFs

| Item | Licence |
|---|---|
| ReportLab 5.2.0 | BSD-3-Clause |
| Pillow 13.0.0 | MIT-CMU |
| Bitstream Vera fonts, embedded in the PDFs | Bitstream Vera licence, allows embedding and copying |
| jsonschema, PyYAML | MIT |

## Models downloaded when it runs

| Model | Licence |
|---|---|
| cross-encoder/ms-marco-MiniLM-L6-v2 | Apache-2.0 |
| gte-reranker-modernbert-base, being compared | Apache-2.0 |

## Services and libraries

See the licence column in `docs/stack.md`.
