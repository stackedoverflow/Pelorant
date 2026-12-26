# First full test of the answers: results

Run on 26 December 2026, 18:01 to 18:08 UTC, following [the plan](hr-dev-luna.md), which was committed first. Run `01a2b384-1cfa-726e-99ae-eecc50bf8102`, Release 4. Everything behind these figures is in `evals/runs/hr-dev-luna/`.

**In one line:** it answers well when there is an answer (91%), but answers about 1 in 6 questions it should decline.

These are tuning questions, written by a model and accepted by no person, about a fictional company. This isn't a release claim.

## The two main measures

| | Result | 95% interval | Expected |
|---|---|---|---|
| **A. Right on answerable questions** | 121 of 133, **91.0%** | 84.9% to 96.0% | 80 to 90% |
| **B. Declined when it should** | 90 of 107, **84.1%** | 76.0% to 90.7% | 80 to 93% |

The plan said to give the wider of two intervals. They are nearly the same width, so each one here runs from the lowest to the highest end of both, which is wider still. The mean of A and B is 87.5%, where declining everything scores 50%.

Without the 47 questions whose answers I had seen before, A is 91.1% and B is 83.7%, so having seen them made little difference.

**By the rules set before the run, this is inconclusive.** A clears its bar (lower end 75% or more). B doesn't: its lower end is 76.0% and the bar was 80%. So the next step is to improve declining, not to compare releases.

## The other checks

| | Result | Expected |
|---|---|---|
| Passages the asker may not read, or not in force that day | **0 of 13,296** | 0 |
| Evidence given to the model | 124 of 133, 93.2% | 92 to 97% |
| Right when the evidence was given | 118 of 124, 95.2% | |
| Made-up source numbers | 0 | |
| Answers with a step missing | 0 | |
| Time to the full answer | 1.5 s for half, 1.8 s for 95% | |
| Cost | $0.0505, or $0.00021 an answer | about $0.05 |

Two questions about documents the asker can't see were answered anyway. I read both: each answer came from a policy the asker may read, and nothing restricted was used.

## Can the marker be trusted?

I marked all 240 answers by hand, in shuffled order, before looking at the marker's verdicts. I'm a model, not a person.

- **All 211 answers the marker called right are right.** It didn't flatter the result.
- It couldn't read 6 answers. Three were right and three were wrong.
- It called 4 answers wrong that said, in their own words, that the documents don't cover the question.

By hand, A is 124 of 133 (93.2%). B stays at 90. If those 4 count as declining, B is 94 of 107 (87.9%, interval 80.3% to 92.8%). That was thought of after the run, so it doesn't change the verdict.

## Where it goes wrong

By hand, 26 answers were wrong, counting the 17 it should have declined.

**Answering what it should decline: 17.** 15 of the 67 questions the documents don't cover, and 2 of the 40 about documents the asker can't see.

- 4 say the documents don't cover it, but in a sentence instead of the agreed signal.
- 7 open with Yes, No or a figure and then admit the documents don't say. An example is "3 paid working days", followed by "an aunt is not included".
- 6 stretch a nearby rule, such as treating bone marrow as organ donation. One of these is the faulty question below.

**Declining what it could answer: 5.** In all five, the evidence never reached the model, so declining was the honest thing to do.

- 3 were lost at reranking. For "My son died last week. How many days am I allowed off?", search ranked the right table 4th and the reranker put it 9th, one place too low.
- 2 compare an old version of a policy with the new one. The app searches only the version in force that day, so it can't answer these.

**Wrong with the evidence in hand: 4.** In three, the first line contradicts the working below it: "7 shirts", then 5 + 2 + 2. The prompt asks for the answer first, so the model commits before it has done the sum. The fourth picks the wrong side of a comparison, with both figures right.

## The reranker

| All evidence within the top | 1 | 3 | 5 | 8 | 12 |
|---|---|---|---|---|---|
| Search order | 94 | 118 | 125 | 127 | 129 |
| After reranking | 101 | 120 | 121 | 125 | 129 |

Of 133, looked at after the run. These counts match on the words alone, so they run a little higher than the 124 above. Reranking puts the best passage first more often, but sometimes pushes the right one just out of the 8 that are kept. The app's own measure of what reranking adds is +2.6 points, interval -0.7 to +5.9, so this test can't show a gain or a loss.

## A refusal line won't fix it

The app tried every possible line on these answers. None was clearly better than having none: on questions held back from the choice, a line changed right answers by between -2.9 and 0.0 points. The questions it wrongly answers have passages that score as well as real evidence. The fix has to come from the prompt.

## What to try next

In this order. Each is one change, compared with Release 4 through the gate.

1. **The prompt, for declining.** If the answer would have to say the documents don't cover it, reply with the signal alone. Aimed at 11 of the 17.
2. **The prompt, for sums.** Do the working before giving the figure. Aimed at 3.
3. **Reranking.** Always keep the top few from search beside the reranker's choices, or try a stronger reranker. Aimed at 3.
4. **Questions that compare versions.** Search both versions when the question asks what changed. Aimed at 2.

The first two are written for faults found in these questions, so they need new questions to prove themselves on.

## Departures from the plan

- **The analysis script changed once after the run.** It looked for the evidence's words in any passage, and "£50" also stands in another policy. It now matches document and version too. Evidence given went from 125 to 124. A and B weren't affected.
- **One more faulty question.** 0216 asks about paid time for interviews. I missed that the recruitment policy, which the asker may read, partly answers it. Without it, B is 90 of 106 (84.9%, interval 76.9% to 90.5%). The verdict is the same.
