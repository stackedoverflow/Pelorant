# Status

Updated by whoever changes it. "Tested" means a command showed it.

## Works and tested

- Local stack: Postgres 19.0, Qdrant 1.21.0 and SeaweedFS 4.59 start with generated passwords and refuse logins without them
- Row security holds on a reused database connection (small sqlx test against Postgres 19.0, not yet in the repo)

## Works but untested

- Contracts and test vectors. No product code uses them yet

## Not built

- Everything else in `docs/build-plan.md` from phase 0.2 onwards
- Nothing has been measured with a real model. No money has been spent
