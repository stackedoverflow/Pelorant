# How the release gate decides

Exact rules and formulas are in `contracts/gate.md`. This page says why they are right and where they stop.

**Method.** We use a betting confidence sequence for bounded values (Waudby-Smith and Ramdas, "Estimating means of bounded random variables by betting", 2024). Imagine betting that the candidate is better than some value m. If the true mean is m or less, no betting strategy expects to make money, however long it plays. By Ville's inequality, the chance that capital ever reaches 40 is then at most 1 in 40. So when it does, we rule m out. The values not ruled out form the interval. Because the bound covers every moment at once, we can look after every batch and stop whenever we like. An ordinary t-test, checked repeatedly, can't promise that.

**Assumptions.** Each session's difference lies between -1 and 1. Sessions arrive in an order that doesn't depend on their results, which is why we fix a shuffled order before the run and feed results in that order, not as they finish. A canary uses the order sessions began, for the same reason. If the true difference drifts during a canary, promoting means the candidate was better over part of the run, not that it was better all through. Bet sizes are fixed in advance. Units are chosen for human labels independently of each other, because choosing a fixed number would tie each choice to the ones before it.

**Unit.** One session, or in a test set one cluster of rephrased questions, gives one number: the candidate's mean score minus live's on the same questions. Messages in a session are related, and averaging first means that relation can't shrink the interval.

**Why promoting needs no correction.** A promotion needs every condition to hold. A bad release has at least one condition that is truly false, and must wrongly pass that one. Adding conditions can only make a false promotion rarer. So each is tested at 2.5%.

**Why rolling back does.** Any single alarm triggers a rollback, so each extra alarm is another chance of a false one. With K alarms, each gets 5% / K. This makes an alarm's bound a little stricter than the 95% interval on screen. The report shows both when they differ, so nobody sees an interval past the line with no decision and wonders why.

**Where the guarantee stops**

- **Drift.** The result describes the questions asked. If users change, it is out of date.
- **Reused test sets.** Each release tuned after seeing sealed results makes the set less sealed. We log every look and warn after 20 decisions. The 2.5% applies to one comparison, not to a year of them.
- **Biased judges.** A confidence sequence measures the judge's opinion precisely. If the judge favours one release's style, it becomes precisely wrong. Only human labels from the same run fix that.
- **Generated questions.** The interval covers sampling from this test set, not whether the set looks like real use.
- **Model changes.** If an unpinned model changes mid-run, sessions before and after aren't comparable. Running both releases side by side limits the harm; it doesn't remove it.
- **Slices.** Each critical group's promise holds by itself. "Worst group" picks the lowest of many estimates, so it looks worse than it is. We label it as a place to look, not as a finding.
