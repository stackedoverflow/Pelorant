# Brief: the release report

Three designers build this screen separately from the same brief and the same data. One wins, and the best ideas of the others are folded in. It is the first screen anyone sees and the picture in the README, and it sets the visual language for every later screen.

**The bar:** a person who designs instruments, annual reports or editorial charts for a living should stop and look twice. Beautiful here means exact: perfect alignment, confident type, generous and deliberate space, and evidence so clear that the decision feels obvious. Quiet, not plain. If it could be a template with the logo changed, it has failed.

## Read first

`SPEC.md` section 5 in full plus 4.7 and 4.10, `docs/design.md`, `PROMPTS.md` prompt 4, `contracts/gate.md`, and `report`, `report_question`, `gate_decision` and `gate_look` in `contracts/records.schema.json`. The data is in `web/fixtures/report/`: seven states, each with a questions file. `web/fixtures/make_reports.py` says how they were made. Never edit those files or invent other numbers.

## The question the screen answers

"Can I ship this release, and why?" A domain owner should know within three seconds, and be able to check every part of the reason within three minutes.

## What it must do

1. **Verdict.** A sentence built by code from the decision record, never by a model, with the reason and what would change it. Write one for each state. "Inconclusive", "Rejected" and "Stopped early" get the same care as "Ready to promote".
2. **Evidence plot.** One shared scale, zero line, dashed margin lines, intervals, estimates, critical groups pinned and labelled, worst first. Exact values on hover and focus. Opens the questions behind a row. A table view one key away. A group with too few questions says so in place of an interval. When an alarm's stricter bound decided the result, show it, so nobody sees a line that seems to contradict the decision.
3. **How the evidence built up.** `decision.looks` holds the interval at every look. Show it settling over time for any row, with the moment the decision became possible. This is what makes this gate different from others, so make it worth looking at, without letting it compete with the main plot.
4. **Why, condition by condition.** Every reason in the record in plain words, with its value and its line, met or not.
5. **From macro to micro.** Row, then its questions (newly broken first), then one question with both answers, what was expected, and where the evidence was lost. Keep the person's place, show the path back, and put every selection in the URL. The step to the trace screen doesn't exist yet, so show the trace ID as text, not as a dead link.
6. **What changed, hard checks, cost and speed, what was fixed and broken, how this was measured.** "Not measured" where a value is null.
7. **Fixture data** is visibly marked, on screen and in print, without spoiling the page.
8. The rail with organisation and domain. Only screens that exist may be links: show no dead navigation. A theme switch (light, dark, system, high contrast). A command menu that really works for what exists.
9. No fake buttons. Promote and Export need a server that doesn't exist yet: Export may print or save the report's JSON for real, and Promote must be left out or shown as unavailable with the plain reason.

## Craft

- Check in the browser constantly. Look at every screenshot yourself at 1440, 1920, 1024 and 390, in light, dark and high contrast, and be hard on it: alignment to the pixel, optical spacing, rag, widows, tick lengths, label collisions, number alignment, empty space that means something.
- Real content varies: test a 60-character group name, one row, 30 rows, no rows, an interval as wide as the scale, and a change of exactly zero.
- Behaviour comes from React Aria Components. All styling is ours, using only the tokens. Lint bans raw colours and gradients.
- Verify any colour used on `sunken`, and gold marks only on `surface`.
- Numbers: tabular, right-aligned, a real minus sign, "pt" for changes in points.
- Motion only answers an action. The one planned moment is the verdict landing.
- Everything works by keyboard. The plot has a text summary for screen readers. Reduced motion is respected.
- Prints cleanly on A4 and Letter, in black and white too.
- Not allowed: anything in SPEC 5.9. Also avoid the current signs of generated design: a coloured strip down the side of a box, rows of tiles, everything in a rounded card, a pill for every status, centred hero text, tiny grey captions everywhere, icons that decorate.

## Structure

`web/src/`: `ui/` for primitives, `evidence/` for the plot, `report/` for the screen, `lib/` for formatting and the verdict sentences. In development, `/reports/:state` opens each fixture through one data function that a real API can replace later. Type the data from the contract. Plain CSS modules or plain CSS with the tokens. No new dependency without a strong reason.
