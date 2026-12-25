# Fixture tools

Run from the repository root. Each command takes domain folders, or does every domain.

```sh
uv run --project fixtures/tools check [--closest] [fixtures/<org>/<domain>]
uv run --project fixtures/tools render [fixtures/<org>/<domain>]
uv run --project fixtures/tools stats [fixtures/<org>/<domain>]
uv run --directory fixtures/tools pytest
```

Choices the contract leaves open:

- A table `row` and `column` are zero-based, with row 0 as the header. The first cell of a row or the column header may be used instead.
- Check 5 measures overlap as shared words over all words of the two questions.
- Check 6 fails only when one fact statement holds 80% or more of the question's words. It cannot prove that no fact answers, so read `--closest`.
- `near_miss` is `{doc_id, reason}`.

PDFs use ReportLab (BSD-3-Clause) and the Bitstream Vera fonts that ship with it (Bitstream Vera licence, embedding allowed).

Document Markdown is a small subset: `#` to `###`, paragraphs, `-` and `1.` lists with one level of indent, `>` warnings, `**bold**` and captioned pipe tables.
