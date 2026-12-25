# Status

Updated by whoever changes it. "Tested" means a command showed it.

## Works and tested

- Local stack: Postgres 19.0, Qdrant 1.21.0 and SeaweedFS 4.59 start with generated passwords and refuse logins without them
- Row security holds on a reused database connection (small sqlx test against Postgres 19.0, not yet in the repo)

- Signal maintenance: 20 fictional documents (27 PDFs) and 400 draft questions pass their checks. No person has accepted any question
- HR policy: 20 fictional documents (29 PDFs) and 1,180 draft questions (900 sealed) pass their checks. I read 55 random sealed questions against the policies and found no wrong key. No person has accepted any question, and at least 10 "unanswerable" ones are borderline (listed in `docs/questions-to-review.md`)
- Reranker (ms-marco-MiniLM-L6-v2) answers in Docker. Its quality on our documents is not measured
- Web project builds. Colour tokens are generated from the spec and pass contrast in four themes. There are no screens yet

- Model layer: answers, streaming and embeddings work with OpenAI, and reranking works locally. 44 tests cover the spending limit, crashes and errors against an imitation provider. Paid calls are off by default
- Model trial: results in `docs/models.md`. $0.0094 spent

- Metrics: every code-scored metric, the answer-key marker and single-release intervals. Ranking metrics match `ir_measures` on 1,000 random rankings. The marker agrees with a hand marking on 30 real answers, though one of its rules was added after seeing them. Dashboard measurements, a time and cost breakdown per answer, and release comparison are built. Not yet run on real traces
- Second gate: an independent version of the release gate that can recheck any stored decision

- Secure data layer: organisations, members, roles, groups, temporary access, config with origins, audit log, sign-in, job queue and encrypted files. Every table is attacked across organisations as six kinds of user, with no leak found

## Works but untested

- Batch mode in the model layer: tested only against the imitation provider
- Swapping to a local answer model: the same tests pass on both kinds of connection, but no real local model has been run

- Contracts and test vectors. No product code uses them yet

## Not built

- Metrics: judge scoring, and recall without access filters
- The rest of `docs/build-plan.md` from phase 1 onwards: gate, data layer, gateway and all screens
- The public filings domain
