# First full test of the answers: plan

Written on 26 December 2026, before the run. The results go in a separate file, and this one isn't edited after the run starts, except to link to them: [results](hr-dev-luna-results.md).

**In one line:** 240 HR tuning questions, asked once, of one release that answers with `gpt-6-luna`, to find out how often it is right, how often it declines when it should, and which step loses the rest.

## What this can and can't tell us

It can give a first honest estimate on this question set, and show which step to work on next.

It can't:

- **support a release claim.** These are tuning questions. The sealed set (900 questions) stays unopened.
- **speak for real employees.** A model wrote every question and no person has accepted one. The company and its documents are fictional.
- **show how much answers vary between runs.** Each question is asked once.
- **say anything about hostile documents.** That needs its own paid test.
- **count as a fresh test.** The prompt and the model were chosen after seeing answers to 47 of these questions. The results give A and B again without those 47.
- **show an improvement.** There is one release here, so nothing is compared.

## What runs

| Part | Setting |
|---|---|
| Release | Release 4, with every setting at its default. It differs from Release 3 in three ways: real models, only the best 30 passages go to the reranker (before: all), and a late reranker means answering without it (before: refusing) |
| Answers | `gpt-6-luna`, reasoning off, prompt `answer.v1`. OpenAI doesn't offer a fixed version, so the name it reports is recorded with each answer |
| Embeddings | `text-embedding-3-small`, 1,536 numbers |
| Reranker | MiniLM, 8-bit, on this Mac. 8 passages kept, 4,000 tokens at most. Any answer given without it is counted and reported |
| Refusal line | Not set. The model alone decides when to decline |
| Questions | All 240, once: 133 with an answer, 107 to decline (67 not in the documents, 40 the asker may not see) |
| Limit | $0.24, checked against the app's own highest estimate before starting. Expected: about $0.05 |

## Measures

**Two main measures, always reported together:**

- **A. Right on answerable questions** (133). Declining counts as not right, and so does an answer the marker can't read.
- **B. Declined when it should** (107).

No single headline. A system that declines everything gets 107 of 240, 44.6%, so one overall figure would flatter it. If one figure is needed, use the mean of A and B, where declining everything scores 50%.

**Secondary, for finding causes:** evidence found, evidence given to the model, right when given and when not, each kind of question, time, cost, and how well the best passage score separates the two groups. These are for looking, not for claims. There are eight kinds of question, so one or two will look odd by chance.

**Uncertainty.** 95% Wilson intervals. With these numbers, expect about 6 points either side for A and for B, and 15 to 20 for the small kinds. Many questions rest on the same passage, so I also resample by passage and report the wider of the two.

**Access.** For every passage in every record, a check written separately from the app works out from the fact ledger whether this person may read it and whether it was in force that day. One violation is a failure of the whole run, whatever the scores.

## What I expect

Written down so the results can prove me wrong. They come from the trial of 30 questions on 25 December (25 right), the first 20 answers from the running app on 26 December (18 right), and today's free run.

| | Expected | Would worry me |
|---|---|---|
| Evidence given to the model | 92 to 97% | below 90% |
| A. Right on answerable questions | 80 to 90% | below 75% |
| B. Declined when it should | 80 to 93% | below 75% |
| Not in the documents (67) | the weaker half of B: "No" where it should decline | |
| Weakest answerable kind | `multi_step` or `numeric` | |
| Access violations | 0 | any |
| Marker disagrees with hand marks | under 5% of answers | over 5% |

**What happens next, decided now:**

- **The lower end of A is 75% or more, and of B 80% or more:** the setup is good enough to go on to comparing releases.
- **Evidence given is below 90%:** work on search first.
- **Evidence is given but answers are wrong:** work on the prompt.
- **B falls short on questions the documents don't cover:** work on the refusal line.
- **Anything between:** the result is inconclusive, and is reported that way.

## Controls

| Control | Should give | Gave |
|---|---|---|
| The key's own answer, for all 240 | all right | all right |
| Each wrong option, and a wrong number | all wrong | all wrong |
| Declining an answerable question, answering one to decline | wrong | wrong |
| The stub model, which only repeats its prompt (run `01a2b37e…`, on Release 3) | near 0 | A 4 of 133, B 0 of 107 |
| Planted access and date violations | all caught | all caught |
| 73 answers written the way people write | agrees with a person | 67 of 73 |

The 6 disagreements: the marker called 4 right answers "unclear" and 1 "wrong" ("You should have been issued 9", with no word for what is counted). The sixth was a badly worded question, since fixed. **So every one of the 240 answers is also marked by hand**, in shuffled order, without seeing the marker's verdict. I'm a model too, so this checks the marker but doesn't replace a person.

## The question audit

I read all 240 questions against the documents, and searched the other 14 documents for answers to the 67 that should have none.

**Two questions were wrong.** They were marked "not in the documents", but another passage answered them. A good answer would have been counted as a mistake. Four were reworded or replaced in all.

**35 listed evidence the answer didn't need**, and two listed the wrong passage. That would have counted search as failing when it hadn't.

**Some accepted wordings were too narrow.** "Special leave" wasn't accepted for the special leave policy.

42 questions changed. I had already seen real answers to 47 of the 240, from the trial of 30 and from the first 20 answers of the running app, and 15 of those 47 are among the 42. I marked their earlier answers again with the new keys, and no verdict changed.

**Found and left alone:** the pay policy says a promotion brings at least 6%, the offer guide says 4%. No question here turns on it. The sealed set has 11 doubtful questions of its own (`docs/questions-to-review.md`).

## Rules for the run

1. The analysis script is `scripts/analyse_run.py`, committed with this file. If it has to change after the run, the results say what changed and why.
2. One run. It isn't repeated because the result is disappointing.
3. If it stops early, it may be continued, but no question is asked again. If it can't finish, what finished is reported as partial.
4. Paid calls are on for this run only, then off again, and the spending record is checked.
5. Every question counts. None is dropped after seeing its answer. If one proves to be faulty, both figures are given, with and without it.

## Questions changed

| Question | Change |
|---|---|
| 0027 | Was "i've been in my post 8 months, how many months before i can apply". "1 more month" was as right as the key, 9 months. Reworded. |
| 0036 | Evidence the answer doesn't need removed: "the same day" |
| 0037 | Evidence the answer doesn't need removed: "3 paid days" |
| 0038 | Evidence the answer doesn't need removed: "3 working days" |
| 0040 | Evidence the answer doesn't need removed: "2 paid volunteering days a year" |
| 0041 | Evidence the answer doesn't need removed: "2 paid volunteering days a year" |
| 0042 | Evidence the answer doesn't need removed: "PD-4" |
| 0043 | Evidence the answer doesn't need removed: "£300 a year" |
| 0044 | Evidence the answer doesn't need removed: "2 paid volunteering days a year" |
| 0046 | Evidence the answer doesn't need removed: "\| Winter coat \| 1 \| 0 \|" |
| 0047 | Evidence the answer doesn't need removed: "£70" |
| 0048 | Evidence the answer doesn't need removed: "9 months in their current role" |
| 0049 | Its evidence was about time in role and referral payments. Now the sentence that answers it. |
| 0050 | Evidence the answer doesn't need removed: "2 people" |
| 0051 | Evidence the answer doesn't need removed: "\| Standard role \| 600 \|" |
| 0052 | Evidence the answer doesn't need removed: "10 working days" |
| 0053 | Evidence the answer doesn't need removed: "12 weeks" |
| 0054 | Evidence the answer doesn't need removed: "\| Child or partner \| 10 \|" |
| 0060 | Evidence the answer doesn't need removed: "\| Magistrate \| 13 \| 5 \|" |
| 0062 | "Every replacement" left open whether the second had come round. Reworded. Evidence the answer doesn't need removed: "\| Shirt or blouse \| 5 \| 2 \|" |
| 0070 | Accepts "Magistrate: 13 days". |
| 0073 | Accepts "Boots, up to £85". |
| 0098 | Evidence the answer doesn't need removed: "\| Reserve forces training \| 10 \| 5 \|" Accepts "special leave" and "compassionate leave", and on the other side "public duties" and "volunteering". |
| 0099 | Evidence the answer doesn't need removed: "2 paid volunteering days a year" Accepts "special leave" and "compassionate leave", and on the other side "public duties" and "volunteering". |
| 0100 | Evidence the answer doesn't need removed: "\| School governor \| 4 \| 4 \|" Accepts "special leave" and "compassionate leave", and on the other side "public duties" and "volunteering". |
| 0101 | Evidence the answer doesn't need removed: "2 paid volunteering days a year" Accepts "special leave" and "compassionate leave", and on the other side "public duties" and "volunteering". |
| 0102 | Evidence the answer doesn't need removed: "\| Magistrate \| 13 \| 5 \|" |
| 0103 | Its evidence was the number of jury days. Now the sentence that says where jury service is dealt with. Accepts "special leave" and "compassionate leave", and on the other side "public duties" and "volunteering". |
| 0104 | Evidence the answer doesn't need removed: "\| Lifeboat, mountain rescue or retained firefighter \| 8 \| 0 \|" |
| 0105 | Evidence the answer doesn't need removed: "\| Magistrate \| 13 \| 5 \|" |
| 0106 | Evidence the answer doesn't need removed: "2 paid volunteering days a year" |
| 0107 | Evidence the answer doesn't need removed: "\| Reserve forces training \| 10 \| 5 \|" |
| 0108 | Evidence the answer doesn't need removed: "4 days in a rolling year" |
| 0109 | Evidence the answer doesn't need removed: "\| Local councillor \| 12 \| 12 \|" Accepts "special leave" and "compassionate leave", and on the other side "public duties" and "volunteering". |
| 0110 | Evidence the answer doesn't need removed: "3 months" Accepts "special leave" and "compassionate leave", and on the other side "public duties" and "volunteering". |
| 0111 | Evidence the answer doesn't need removed: "2 paid volunteering days a year" |
| 0122 | Evidence the answer doesn't need removed: "3 weeks' basic pay for each completed year of service" |
| 0123 | Evidence the answer doesn't need removed: "4 weeks" |
| 0128 | Evidence the answer doesn't need removed: "\| 2 years to under 10 years \| 12 \| 6 \|" |
| 0132 | Evidence the answer doesn't need removed: "\| Grade 6 \| 47000 \| 53000 \|" |
| 0160 | Was "if a daytime lifeboat shout leaves me shattered before a night turn what happens". The fitness policy answers it under "Fatigue reporting", so declining was wrong. Replaced. |
| 0163 | Was "can i get a whole new set in a smaller size". The uniform policy says to ask the depot store for another size. Replaced. |
