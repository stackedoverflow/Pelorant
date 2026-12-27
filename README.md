<p>
  <picture>
    <source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="docs/readme/hero-narrow-dark.svg">
    <source media="(max-width: 640px)" srcset="docs/readme/hero-narrow-light.svg">
    <source media="(prefers-color-scheme: dark)" srcset="docs/readme/hero-dark.svg">
    <img src="docs/readme/hero-light.svg" width="100%" alt="Pelorant. Know whether your answers are right. A ring of 240 marks, one for each test question: 211 were handled right.">
  </picture>
</p>

Pelorant answers questions from an organisation's own documents, and shows whether those answers can be trusted. One installation serves many organisations and keeps each one's documents apart. You run it yourself.

The ring above is real. Each mark is one question from a recorded test. The blue ones were handled right, and the red ones outside the ring were not. The two long sights separate the 133 questions the documents answer from the 107 it should have declined.

**This is early software.** It has run on one Mac, with documents about a made-up railway company. [`STATUS.md`](STATUS.md) lists what works, what is untested and what isn't built.

[What the test found](#what-the-first-full-test-found) · [The release gate](#a-better-score-isnt-proof) · [Inside an answer](#inside-one-answer) · [Run it](#run-it) · [What isn't done](#what-isnt-done)

<br>

## What the first full test found

<p>
<picture>
  <source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="docs/readme/intervals-narrow-dark.svg">
  <source media="(max-width: 640px)" srcset="docs/readme/intervals-narrow-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/intervals-dark.svg">
  <img src="docs/readme/intervals-light.svg" width="100%" alt="Answers right when the documents have the answer: 91.0%, 121 of 133, interval 84.9% to 96.0%, above the 75% bar. Declines when they don't: 84.1%, 90 of 107, interval 76.0% to 90.7%, which crosses the 80% bar.">
</picture>
</p>

**Inconclusive.** The bars were written down before the run, and one of the two wasn't cleared. It answers well when there is an answer, but answers about one in six questions it should decline.

The 240 questions went through `gpt-6-luna` once, for $0.0505. A model wrote them and no person has accepted them yet, so this guides tuning. It isn't a claim about quality.

Read [the plan](docs/evaluations/hr-dev-luna.md), [the results](docs/evaluations/hr-dev-luna-results.md) or [every answer it gave](evals/runs/hr-dev-luna/answers.jsonl).

<br>

## A better score isn't proof

Change a prompt, test it, and the score moves. Some of that is luck. If you keep checking and stop when the result looks good, luck wins far more often than people expect.

We simulated 10,000 comparisons between two *identical* releases, checking after every 100 questions. This is how often each test approved the "new" one:

<p>
<picture>
  <source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="docs/readme/looks-narrow-dark.svg">
  <source media="(max-width: 640px)" srcset="docs/readme/looks-narrow-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/looks-dark.svg">
  <img src="docs/readme/looks-light.svg" width="100%" alt="Wrong approvals of an identical release. An ordinary test checked as it runs rises from 5.5% at 300 questions to 22.1% at 20,000. Pelorant's gate, checked just as often, rises from 0.15% to 0.8%.">
</picture>
</p>

Pelorant's gate stays valid however often you look. A release is promoted, rolled back, or left **inconclusive**, and inconclusive is never rounded up to a pass.

The price is patience. A real gain of 5 points was approved in 95% of simulated runs within 2,000 questions. A gain of 2 points took 10,000 questions to reach 87%.

No real release has passed the gate yet. The one now live was put there by hand, with the reason on record. [How the gate decides](docs/statistics.md) · [All the simulations](evals/runs/gate-validation/full.json)

<br>

## Inside one answer

<p>
<picture>
  <source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="docs/readme/path-narrow-dark.svg">
  <source media="(max-width: 640px)" srcset="docs/readme/path-narrow-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/path-dark.svg">
  <img src="docs/readme/path-light.svg" width="100%" alt="One question's path: question, search, rerank, enough evidence, answer, record. What this person may read is checked before search, after search, before the first word and at the end.">
</picture>
</p>

Every step leaves a record: what was found, what was dropped and why, how long it took and what it cost. When an answer is wrong, you can see where it went wrong.

<p>
<picture>
  <source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="docs/readme/trace-narrow-dark.png">
  <source media="(max-width: 640px)" srcset="docs/readme/trace-narrow-light.png">
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/trace-dark.png">
  <img src="docs/readme/trace-light.png" width="100%" alt="The trace of one recorded answer. The question: my boots cost £110, how much am I out of pocket after claiming. The answer: £25, worked out as 110 minus 85, from one of eight passages. Below it, a chart follows each passage from search through reranking to the prompt.">
</picture>
</p>

A real answer from the recorded test. It found the £85 limit, did the sum, and marked the result as worked out and not quoted. The chart follows each passage from search, through reranking, to the model. Thick lines are passages reranking brought into the eight it keeps. Dashed ones are those it pushed out.

<br>

## Keeping organisations apart

- **You can't ask for someone else's data.** The organisation comes from the signed token, on the server. No request can name it.
- **The database enforces it too.** Every table that holds an organisation's data has row-level security, and the services can't switch it off.
- **Files have separate keys.** Each organisation's files are encrypted with a key of its own.
- **People see what they may see.** Access lists apply to every passage, so two colleagues can get different answers to the same question.

A suite of attacks tries to break this through the public address. The latest run made 10,601 attempts and [none got through](evals/runs/isolation/2026-12-26-0fdf6ed.json). That is a result, not a guarantee: six tests need a real model and haven't been tried.

<br>

## Run it

You need [Docker](https://docs.docker.com/get-docker/) with Compose and about 8 GB of memory for it, [uv](https://docs.astral.sh/uv/), and `make`. This starts everything with a stand-in model, so it needs no key and costs nothing:

```sh
export PELORANT_MODELS_FILE=models-stub.toml

# Build and start everything
make dev

# Draw the made-up company's PDFs
make fixtures

# Upload them, publish a release and ask five questions
uv run python scripts/seed_demo.py
```

The last step takes about five minutes on an M4 Mac, most of it reading the 29 PDFs. Then open **http://127.0.0.1:58030**. The sign-in details are in `.data/demo-accounts.json`; `owner` sees the most. The stand-in's answers are nonsense by design. Everything around them is real.

<details>
<summary><b>Use a real model</b></summary>

<br>

Models are chosen in [`config/models.toml`](config/models.toml), and `models/` is the only code that knows a provider or holds a key. The default is OpenAI for answers and embeddings, with reranking on your own machine.

Paid calls are off until you turn them on. Every call reserves its highest possible cost first, and stops at a limit you set. [`models/README.md`](models/README.md) explains the settings and the spending record.

</details>

<details>
<summary><b>Everyday commands</b></summary>

<br>

| Command | What it does |
|---|---|
| `make help` | List every command |
| `make test` | Run every test. Needs Rust and Node as well |
| `make lint` | Run every lint and type check |
| `make down` | Stop everything and keep all data |
| `make reset` | Delete local data. Asks first, and keeps the spending record |

</details>

<br>

## How it's built

| Folder | Written in | What it does |
|---|---|---|
| [`gateway/`](gateway) | Rust | Answers questions: access, search, reranking, streaming, records |
| [`platform/`](platform) | Python | Organisations, documents, releases and test runs |
| [`evals/`](evals) | Python | Metrics, statistics and the gate, usable on their own as `pelorant` |
| [`models/`](models) | Rust | The one door to any model, and the spending limit |
| [`web/`](web) | TypeScript | The app |
| [`contracts/`](contracts) | | What the parts agree on. Code follows it |

It stores data in Postgres, Qdrant and SeaweedFS, and reranks with a small open model. [`docs/stack.md`](docs/stack.md) lists every component, its version and its licence.

**Where to read next:** [`SPEC.md`](SPEC.md) for what it must do, [`docs/design.md`](docs/design.md) for why it looks this way, and [`docs/evidence/`](docs/evidence) for the output behind each claim.

<br>

## What isn't done

- **Declining isn't good enough yet.** That is the next thing to fix.
- **It can't compare an old version of a document with a new one.** Search covers the version in force that day.
- **No person has accepted the test questions,** so no release can pass the gate.
- **Hostile documents haven't been tried on a real model.**
- **It hasn't been tried in Firefox or Safari, or with a screen reader.** Automatic accessibility checks pass in Chromium.

<br>

## Licence

Pelorant is free to use, change and share under the [Apache License 2.0](LICENSE). Parts made by others keep their own licences, listed in [`LICENSES.md`](LICENSES.md).

<br>

<sub>A <i>pelorus</i> is a ship's instrument for taking bearings. Sight two known landmarks, and you know where you are.</sub>
