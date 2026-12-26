# Answer format and how code checks it

## Shape

Every answer from the `answer` job has two parts, in light Markdown:

1. **The lead:** the first line. The direct answer in at most 20 words, such as "18 weeks" or "No, contractors can't carry over leave". It has at least one `[n]` marker.
2. **The detail:** after one blank line, the reasons, conditions and exceptions, each with `[n]` markers. It may be empty.

When the passages don't answer the question, the model replies with exactly `NOT_IN_SOURCES`. The gateway never shows that text. It records `refused_by_model` and sends the refusal outcome.

The screen shows the lead larger than the detail. The lead is the first line if it has at most 20 words and is followed by a blank line or nothing. Otherwise it is the first sentence, and the trace's `answer.lead_missing` is true.

## Numbers in a claim

A claim's `numbers_match` check passes when every number in it has one of these origins:

1. A passage cited for that claim has it.
2. The question has it.
3. It is the sum or difference of two numbers that each have origin 1 or 2, and the answer shows both of them or the question does. The check's `detail` then holds the sum, such as "worked out: 39000 - 36000 = 3000".

Any other number fails the check, and `detail` names it. Nothing else is worked out: with more kinds of sums, almost any number could be explained by some pair. While the answer is still arriving, a number that could come from the cited passages is `not_checked` on the stream. The record holds the final result.

## Check result

`right`, `wrong` or `unclear`. Only `right` scores 1. `unclear` scores 0 for both releases, its share is reported, and a run where it passes 5% of answers shows a warning. A person reads a random 20 of the unclear ones.

| Key | `right` when | `unclear` when |
|---|---|---|
| `number` | The first number in the lead with a compatible unit equals the value, within `tolerance` | The value appears later in the lead or in the detail, but isn't first |
| `date` | The first date in the lead matches, to the key's precision | The date appears later |
| `id` | The code appears in the lead and no other code of the same shape does | Another code of that shape is there too |
| `choice` | Phrases of exactly one option match in the lead, and it is the key's | Phrases of two or more options match, or none |
| `list` | Every item matches in the whole answer, in order when `ordered` | At least one item matches, but not all |
| `refusal` | The outcome is `refused` | Never |
| `text` | Never checked by code | Always |

An answered question whose key is `refusal` is `wrong`. A refusal when the key isn't `refusal` is `wrong`, and also counts as a wrong refusal.

## Reading rules

- Compare after NFKC, lower case, and turning curly quotes, dashes and repeated spaces into plain ones. Remove `[n]` markers and bold marks first.
- Match phrases on word boundaries. "no" doesn't match "not", "now" or "note". A plain plural of the last word matches too, both ways: "volunteering rule" and "volunteering rules", "signaller" and "signallers". For yes/no keys, only the lead's first word counts; if it is neither, the result is `unclear`.
- A longer match beats a shorter one inside it: "not permanent" isn't a match for "permanent". A phrase directly after "not", "never", "no longer" or "isn't" doesn't match.
- Numbers may be digits ("1,200", "1.5"), words ("twelve", "twenty-one", "half") or have a scale ("£1.2 million", "1.2m"). A range such as "3 to 5 weeks" is one item and equals no single number.
- "From A to B" straight after a word of change (raised, increased, went up, reduced, cut, lowered, dropped, changed, moved) isn't a range. The current value is B.
- "A" or "an" directly before a day, week, month, year or hour means 1, but only when the lead has no other number with a compatible unit. In "3 days a year" it is a rate.
- Units match by a fixed table of names and symbols: "wk", "weeks", "N·m", "Nm", "£", "GBP", "per cent", "%". Units convert only where the factor is exact and unambiguous: 1 week = 7 days, 1 year = 12 months, 1 hour = 60 minutes, metric prefixes. Never months to days or weeks. Never calendar days to working days.
- A number with no unit matches only if the key has no unit or the question already names the unit.

Tests must include every row of the table, every rule above, and 60 hand-written hard cases.
