# Evidence: report-screens

Commit `34a728a`, 2026-12-26T13:29:12Z

## `cd web && npm run lint`

Exit code 0, 1 s

```

> pelorant-web@0.1.0 lint
> biome ci --error-on-warnings . && stylelint "src/**/*.css" && npm run types && node codegen/tokens.mjs --check

[0m[34mChecked 149 files in 29[0m[0m[2m[34mms[0m[0m[34m.[0m[0m[34m No fixes applied.[0m

> pelorant-web@0.1.0 types
> tsc && tsc -p tsconfig.node.json

Tokens match SPEC.md and pass contrast in four themes.
```

## `cd web && npm test`

Exit code 0, 1 s

```

> pelorant-web@0.1.0 test
> vitest run --passWithNoTests


 RUN  v5.1.2 /Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/report-screens/web


 Test Files  14 passed (14)
      Tests  132 passed (132)
   Start at  18:59:13
   Duration  312ms (import 40%, transform 36%, tests 19%, worker 5%)
```

## `cd web && npm run build && ls -l dist/assets/*.js | awk '{printf "%.2f kB %s\n", $5/1000, $9}' | sort -rn`

Exit code 0, 0 s

```
dist/assets/Document-DpXzj4OH.js                     9.65 kB │ gzip:   3.93 kB
dist/assets/Compare-q6ygfoKe.js                      9.70 kB │ gzip:   3.57 kB
dist/assets/verdict-CLvyWIUI.js                     10.40 kB │ gzip:   4.29 kB
dist/assets/TestSets-Dc0J0wHx.js                    11.38 kB │ gzip:   3.96 kB
dist/assets/Ask-BQvFEWoU.js                         11.63 kB │ gzip:   4.61 kB
dist/assets/CommandMenu-g5OANnnB.js                 12.39 kB │ gzip:   5.02 kB
dist/assets/Dialog-C017XPH3.js                      13.75 kB │ gzip:   5.65 kB
dist/assets/Analytics-D7PJvSRh.js                   14.61 kB │ gzip:   5.30 kB
dist/assets/Overview-GFmqeY6_.js                    15.07 kB │ gzip:   5.21 kB
dist/assets/Text-DLtD3o5g.js                        20.91 kB │ gzip:   6.97 kB
dist/assets/History-Da2B2G5t.js                     22.39 kB │ gzip:   8.00 kB
dist/assets/Trace-Bud3rmRh.js                       26.70 kB │ gzip:   9.03 kB
dist/assets/Menu-uQxEoW7_.js                        31.69 kB │ gzip:  12.41 kB
dist/assets/Page-Dmbm53ev.js                        47.89 kB │ gzip:  16.63 kB
dist/assets/useMultipleSelectionState-BJv8cNBR.js   57.88 kB │ gzip:  17.24 kB
dist/assets/TableView-HM6ixgLP.js                   67.35 kB │ gzip:  20.22 kB
dist/assets/routes-B3zz1G9Y.js                      87.41 kB │ gzip:  26.58 kB
dist/assets/index-BGOytZUv.js                      328.60 kB │ gzip: 107.77 kB

✓ built in 136ms
328.61 kB dist/assets/index-BGOytZUv.js
87.42 kB dist/assets/routes-B3zz1G9Y.js
67.35 kB dist/assets/TableView-HM6ixgLP.js
57.88 kB dist/assets/useMultipleSelectionState-BJv8cNBR.js
47.89 kB dist/assets/Page-Dmbm53ev.js
31.69 kB dist/assets/Menu-uQxEoW7_.js
26.70 kB dist/assets/Trace-Bud3rmRh.js
22.39 kB dist/assets/History-Da2B2G5t.js
20.91 kB dist/assets/Text-DLtD3o5g.js
15.08 kB dist/assets/Overview-GFmqeY6_.js
14.62 kB dist/assets/Analytics-D7PJvSRh.js
13.76 kB dist/assets/Dialog-C017XPH3.js
12.39 kB dist/assets/CommandMenu-g5OANnnB.js
11.63 kB dist/assets/Ask-BQvFEWoU.js
11.39 kB dist/assets/TestSets-Dc0J0wHx.js
10.41 kB dist/assets/verdict-CLvyWIUI.js
9.70 kB dist/assets/Compare-q6ygfoKe.js
9.65 kB dist/assets/Document-DpXzj4OH.js
8.99 kB dist/assets/Releases-ltWn1IlF.js
8.44 kB dist/assets/Review-bameoS48.js
7.84 kB dist/assets/Refusal-9U5WH2Ob.js
7.21 kB dist/assets/Questions-F7_NZxhF.js
6.14 kB dist/assets/List-BNg0p1cF.js
5.79 kB dist/assets/model-E36B3B2P.js
5.44 kB dist/assets/Answers-DLJSbJRm.js
4.76 kB dist/assets/List-DpBd00Dr.js
4.36 kB dist/assets/Modal-VaYP00Lo.js
2.22 kB dist/assets/gate-CLwJKERP.js
2.02 kB dist/assets/Release-Bl-7ZURl.js
1.69 kB dist/assets/parts-BIhNq4BP.js
1.55 kB dist/assets/model-CXGBPxtV.js
1.08 kB dist/assets/SignIn-DPsIylIB.js
0.94 kB dist/assets/marks-CSVrJU_Q.js
0.72 kB dist/assets/NoReport-CHB0vphe.js
0.67 kB dist/assets/PickMenuList-CplLmbf9.js
0.56 kB dist/assets/number-D6UvPg9C.js
0.54 kB dist/assets/useFormReset-C4Znbu4k.js
0.41 kB dist/assets/Section-CMhsCecg.js
0.36 kB dist/assets/useLabel-iKxg5N2X.js
0.23 kB dist/assets/refresh-B884VYAr.js
```

## `! grep -rlE "Halden|fixture-access|fixture-0137|Bereavement|Expense policy|hr-policy-dev" web/dist`

Exit code 0, 0 s

```

```

## `cd web && ../scripts/heavy npx playwright test alone.spec.ts refusal.spec.ts review.spec.ts gate.spec.ts contract.spec.ts narrow.spec.ts`

Exit code 0, 9 s

```

Running 49 tests using 1 worker

  ✓   1 tests/alone.spec.ts:5:1 › gives each run of one release a row of its own kind, with its share and interval (345ms)
  ✓   2 tests/alone.spec.ts:22:1 › answers first: how many are right, and how sure that is (113ms)
  ✓   3 tests/alone.spec.ts:34:1 › counts where the wrong answers went wrong, and lists the ones chosen (256ms)
  ✓   4 tests/alone.spec.ts:56:1 › shows the rest of the failed questions on request, each told apart by its ID (162ms)
  ✓   5 tests/alone.spec.ts:64:1 › keeps a filter it was opened with, including failures with no recorded step (94ms)
  ✓   6 tests/alone.spec.ts:70:1 › claims no score for the stand-in model (104ms)
  ✓   7 tests/alone.spec.ts:80:1 › says a stopped run stopped, and why (100ms)
  ✓   8 tests/alone.spec.ts:86:1 › tells the two refusal mistakes apart without reading the expected words (137ms)
  ✓   9 tests/alone.spec.ts:95:1 › shows a difference in signed points, off the line from none to all (103ms)
  ✓  10 tests/alone.spec.ts:104:1 › ends every value at the same place, measured or not (115ms)
  ✓  11 tests/contract.spec.ts:15:1 › counts a release's hidden documents and never names them (94ms)
  ✓  12 tests/contract.spec.ts:48:1 › after a later failed check, promotes only without the gate and with a reason (262ms)
  ✓  13 tests/contract.spec.ts:58:1 › shows which model a release needs when it is no longer running (178ms)
  ✓  14 tests/contract.spec.ts:69:3 › says who had read a sealed set before the run: 4 (98ms)
  ✓  15 tests/contract.spec.ts:69:3 › says who had read a sealed set before the run: Not recorded (96ms)
  ✓  16 tests/contract.spec.ts:85:3 › names a refusal mistake on the answer as the report does: answered what it should have declined (101ms)
  ✓  17 tests/contract.spec.ts:85:3 › names a refusal mistake on the answer as the report does: declined with the evidence in hand (100ms)
  ✓  18 tests/contract.spec.ts:103:1 › links a comparison to the two releases the run names (145ms)
  ✓  19 tests/gate.spec.ts:19:1 › says what each setting means and sends none that were left alone (231ms)
  ✓  20 tests/gate.spec.ts:38:1 › marks what was changed and starts the run with exactly that (349ms)
  ✓  21 tests/gate.spec.ts:74:1 › asks a run of one release only for what it is measured against (270ms)
  ✓  22 tests/gate.spec.ts:82:1 › asks for the size again once a setting changes (208ms)
  ✓  23 tests/gate.spec.ts:92:1 › shows the server's refusal of a setting (207ms)
  ✓  24 tests/gate.spec.ts:99:1 › says what each hard check tried, how often, when, and what a check not run needs (102ms)
  ✓  25 tests/narrow.spec.ts:6:1 › keeps what tells rows apart and what to do next (98ms)
  ✓  26 tests/narrow.spec.ts:14:1 › shows the start of a very long question in the recent list (93ms)
  ✓  27 tests/narrow.spec.ts:24:3 › as a member › keeps the two lines of a long error heading apart (82ms)
  ✓  28 tests/refusal.spec.ts:22:1 › is reached from the report and opens on the suggested line (190ms)
  ✓  29 tests/refusal.spec.ts:34:1 › moves one counted line at a time from the keyboard (168ms)
  ✓  30 tests/refusal.spec.ts:50:1 › follows a drag to the line that place on the axis stands for (151ms)
  ✓  31 tests/refusal.spec.ts:62:1 › opens the trace of a point, and of a question a line would change (128ms)
  ✓  32 tests/refusal.spec.ts:70:1 › starts a new release from the chosen line (262ms)
  ✓  33 tests/refusal.spec.ts:91:1 › takes a typed refusal line as a score, and an empty box as no change (314ms)
  ✓  34 tests/refusal.spec.ts:120:1 › says no line is clearly better when the interval includes no gain (102ms)
  ✓  35 tests/refusal.spec.ts:136:1 › tells the held-out gain apart from the counts, which are over every question (91ms)
  ✓  36 tests/refusal.spec.ts:143:1 › says how many questions it leaves out for this reader (87ms)
  ✓  37 tests/refusal.spec.ts:151:1 › says why a run can't be used, with nothing to try again (85ms)
  ✓  38 tests/refusal.spec.ts:163:3 › with the stand-in model › offers no line to use (96ms)
  ✓  39 tests/refusal.spec.ts:175:3 › as a reviewer › can see the lines and not start a release (93ms)
  ✓  40 tests/review.spec.ts:22:1 › shows the question, the expected answer and the evidence marked in its document (174ms)
  ✓  41 tests/review.spec.ts:36:1 › accepts, skips and goes back from the keyboard, sending what was read (104ms)
  ✓  42 tests/review.spec.ts:60:1 › retires only with a reason, typed without the keys deciding anything (154ms)
  ✓  43 tests/review.spec.ts:92:1 › keeps the reason box when R follows a decision at once (185ms)
  ✓  44 tests/review.spec.ts:114:1 › asks to read again a question that changed, and doesn't count it (141ms)
  ✓  45 tests/review.spec.ts:125:1 › says a failed save failed and stays on the question (118ms)
  ✓  46 tests/review.spec.ts:137:1 › reads on past the first page without a pause (174ms)
  ✓  47 tests/review.spec.ts:146:1 › shows every word of a long question before it can be accepted (91ms)
  ✓  48 tests/review.spec.ts:181:1 › says a quote that isn't in its document isn't there (92ms)
  ✓  49 tests/review.spec.ts:220:3 › as a member › may not read the questions (83ms)

  49 passed (8.2s)
```

## `cd web && ../scripts/heavy npx playwright test work.spec.ts`

Exit code 0, 32 s

```

Running 26 tests using 1 worker

  ✓   1 tests/work.spec.ts:18:1 › opens on what needs doing, most urgent first, and a quiet domain stays quiet (263ms)
  ✓   2 tests/work.spec.ts:34:1 › sends a file only after somebody is named who may read it (223ms)
  ✓   3 tests/work.spec.ts:54:1 › says which file wasn't taken, and why (200ms)
  ✓   4 tests/work.spec.ts:75:1 › rolls back with the reason it was given (173ms)
  ✓   5 tests/work.spec.ts:88:1 › marks the box for a paragraph and the paragraph for a box, and shows what was read wrongly (227ms)
  ✓   6 tests/work.spec.ts:110:1 › says what deleting can't reach, then shows what was removed (2.0s)
  ✓   7 tests/work.spec.ts:125:1 › shows what was live when, and promotes on the gate's word by sending its decision (176ms)
  ✓   8 tests/work.spec.ts:141:1 › promoting without the gate needs a reason, and sends it (219ms)
  ✓   9 tests/work.spec.ts:160:1 › publishes with only the settings that were changed (160ms)
  ✓  10 tests/work.spec.ts:170:1 › keeps the filters in the address and compares two chosen answers (317ms)
  ✓  11 tests/work.spec.ts:188:1 › draws the cut and names the live release's colour when comparing (89ms)
  ✓  12 tests/work.spec.ts:195:1 › shows what two answers read, and how two versions of a document differ (162ms)
  ✓  13 tests/work.spec.ts:211:1 › answers one question with its sample size, and each point leads to the answers (261ms)
  ✓  14 tests/work.spec.ts:226:1 › lists an import's problems and shows a run's cost before it starts (271ms)
  ✓  15 tests/work.spec.ts:247:3 › as a member › offers no action the role doesn't allow (87ms)
  ✓  16 tests/work.spec.ts:258:1 › somebody who only asks starts at the question, with no overview to open (90ms)
  ✓  17 tests/work.spec.ts:282:1 › has no accessibility violations in light, dark or high contrast (9.5s)
  ✓  18 tests/work.spec.ts:310:3 › fits 1920 px without scrolling sideways (5.1s)
  ✓  19 tests/work.spec.ts:310:3 › fits 1024 px without scrolling sideways (5.0s)
  ✓  20 tests/work.spec.ts:310:3 › fits 390 px without scrolling sideways (5.0s)
  ✓  21 tests/work.spec.ts:320:1 › draws a recent period by the hour, and keeps a period that was chosen (166ms)
  ✓  22 tests/work.spec.ts:337:1 › says where the money went by call, and from how many answers (102ms)
  ✓  23 tests/work.spec.ts:344:1 › sets two releases side by side with their samples, and judges neither (100ms)
  ✓  24 tests/work.spec.ts:355:1 › continues a stopped run only after the cost of what is left has been seen (221ms)
  ✓  25 tests/work.spec.ts:369:1 › says why a run can't be continued and offers no way to (179ms)
  ✓  26 tests/work.spec.ts:383:1 › a run the budget no longer covers says why and can't be continued (185ms)

  26 passed (31.3s)
```

## `cd web && ../scripts/heavy npx playwright test app.spec.ts`

Exit code 0, 122 s

```

Running 44 tests using 1 worker

  ✓   1 tests/app.spec.ts:22:3 › signed out › asks to sign in, says why it failed, and returns to the address asked for (290ms)
  ✓   2 tests/app.spec.ts:34:3 › signed out › does not follow a next address to another site (180ms)
  ✓   3 tests/app.spec.ts:44:1 › goes from the reports list to a report, to a question's trace, and back (435ms)
  ✓   4 tests/app.spec.ts:60:1 › answers with sources beside it and leads to the trace (176ms)
  ✓   5 tests/app.spec.ts:70:1 › says when a claim failed a check, under the answer and in the trace (207ms)
  ✓   6 tests/app.spec.ts:85:3 › has its own form for: refuse this (134ms)
  ✓   7 tests/app.spec.ts:85:3 › has its own form for: cut it off (140ms)
  ✓   8 tests/app.spec.ts:85:3 › has its own form for: drop the line (146ms)
  ✓   9 tests/app.spec.ts:85:3 › has its own form for: make it fail (140ms)
  ✓  10 tests/app.spec.ts:85:3 › has its own form for: over the limit (105ms)
  ✓  11 tests/app.spec.ts:92:1 › takes a withdrawn answer and its sources off the page (102ms)
  ✓  12 tests/app.spec.ts:99:1 › refuses a question over the limit before sending it (100ms)
  ✓  13 tests/app.spec.ts:107:1 › says why in a sentence and shows what reranking moved (164ms)
  ✓  14 tests/app.spec.ts:121:1 › marks a chosen passage everywhere and keeps it in the address (203ms)
  ✓  15 tests/app.spec.ts:134:1 › walks the passages with the keyboard, the panel following (152ms)
  ✓  16 tests/app.spec.ts:153:1 › has an address for each part of a trace, and says where the reader is (334ms)
  ✓  17 tests/app.spec.ts:171:1 › draws waiting hollow, and says so when it wasn't recorded (168ms)
  ✓  18 tests/app.spec.ts:182:1 › gives each run the gate's own reason (95ms)
  ✓  19 tests/app.spec.ts:193:3 › with the stand-in model › calls its runs real runs whose answers mean nothing (143ms)
  ✓  20 tests/app.spec.ts:202:3 › with the stand-in model › shows no score from it on the overview (130ms)
  ✓  21 tests/app.spec.ts:215:1 › counts only people's own questions until test questions are asked for (372ms)
  ✓  22 tests/app.spec.ts:241:3 › as a member › says who may see Analytics and leads back, with nothing to try again (122ms)
  ✓  23 tests/app.spec.ts:251:1 › shows on a phone the claim and its passage together (232ms)
  ✓  24 tests/app.spec.ts:266:1 › links a source to its line in the trace (216ms)
  ✓  25 tests/app.spec.ts:275:1 › can be stopped while it waits (146ms)
  ✓  26 tests/app.spec.ts:285:1 › says what a trace is missing and what was removed (170ms)
  ✓  27 tests/app.spec.ts:296:1 › gives a run without a report its own state and a way back (884ms)
  ✓  28 tests/app.spec.ts:303:1 › shows why two releases answered differently on one rank axis (167ms)
  ✓  29 tests/app.spec.ts:313:1 › shows nothing of one domain in another, and forgets it on the way (297ms)
  ✓  30 tests/app.spec.ts:329:1 › finds a real answer from the command menu by keyboard (152ms)
  ✓  31 tests/app.spec.ts:371:3 › app screens have no axe violations in light (18.6s)
  ✓  32 tests/app.spec.ts:371:3 › app screens have no axe violations in dark (18.3s)
  ✓  33 tests/app.spec.ts:371:3 › app screens have no axe violations in high contrast (18.4s)
  ✓  34 tests/app.spec.ts:371:3 › app screens have no axe violations in dark high contrast (18.3s)
  ✓  35 tests/app.spec.ts:404:5 › light › Ask with an answer, and its passage sheet, have no axe violations (500ms)
  ✓  36 tests/app.spec.ts:417:7 › light › signed out › sign-in has no axe violations, before and after a wrong password (386ms)
  ✓  37 tests/app.spec.ts:404:5 › dark high contrast › Ask with an answer, and its passage sheet, have no axe violations (471ms)
  ✓  38 tests/app.spec.ts:417:7 › dark high contrast › signed out › sign-in has no axe violations, before and after a wrong password (376ms)
  ✓  39 tests/app.spec.ts:431:1 › app screens never scroll sideways at any width (37.9s)
  ✓  40 tests/app.spec.ts:443:1 › signs out and forgets (225ms)
  ✓  41 tests/app.spec.ts:451:1 › a number the answer worked out is shown beside its claim, and not as a warning (109ms)
  ✓  42 tests/app.spec.ts:459:1 › an earlier answer opens with its passages beside it, and closes again (236ms)
  ✓  43 tests/app.spec.ts:477:1 › an earlier answer that can't be read says so and leaves the question box (97ms)
  ✓  44 tests/app.spec.ts:483:1 › tells apart passages that carry one document's title (116ms)

  44 passed (2.0m)
```

## `cd web && ../scripts/heavy npx playwright test report.spec.ts`

Exit code 0, 7 s

```

Running 21 tests using 1 worker

  ✓   1 tests/report.spec.ts:23:1 › shows all seven states, each marked as fixture data (578ms)
  ✓   2 tests/report.spec.ts:34:1 › works from the keyboard: move, open, go deeper, come back (292ms)
  ✓   3 tests/report.spec.ts:56:1 › drills from a row to one question and keeps the path back (379ms)
  ✓   4 tests/report.spec.ts:85:1 › restores every selection from the address (720ms)
  ✓   5 tests/report.spec.ts:98:1 › replays earlier looks from the slider (178ms)
  ✓   6 tests/report.spec.ts:112:1 › turns the plot into a table with one key (934ms)
  ✓   7 tests/report.spec.ts:123:1 › runs commands and switches appearance (393ms)
  ✓   8 tests/report.spec.ts:138:1 › offers no dead links, and says why promotion is unavailable (250ms)
  ✓   9 tests/report.spec.ts:152:1 › explains an unknown report and leads somewhere real (161ms)
  ✓  10 tests/report.spec.ts:159:1 › says what to do when the report can't be read (77ms)
  ✓  11 tests/report.spec.ts:166:1 › prints with the fixture mark and without the frame (151ms)
  ✓  12 tests/report.spec.ts:174:1 › opens each part of the changed-answers bar (289ms)
  ✓  13 tests/report.spec.ts:184:1 › shows one history chart, chosen by series (198ms)
  ✓  14 tests/report.spec.ts:195:1 › opens a group named in the verdict, and calls releases by number (231ms)
  ✓  15 tests/report.spec.ts:203:1 › keeps both releases' shares when the panel is docked and in print (204ms)
  ✓  16 tests/report.spec.ts:212:1 › does not call an uncalibrated judge's marks fixed, broken or right (280ms)
  ✓  17 tests/report.spec.ts:223:1 › shows both releases at each stage (128ms)
  ✓  18 tests/report.spec.ts:232:1 › opens Export on a press made before its menu has loaded (226ms)
  ✓  19 tests/report.spec.ts:249:1 › leaves interaction hints out of print (116ms)
  ✓  20 tests/report.spec.ts:256:1 › keeps the wordmark's weight and width in the built styles (155ms)
  ✓  21 tests/report.spec.ts:263:1 › calls every measure by its name in the contract, with its cut-off and which way is better (135ms)

  21 passed (6.8s)
```

## `cd web && ../scripts/heavy npx playwright test edge.spec.ts`

Exit code 0, 2 s

```

Running 4 tests using 1 worker

  ✓  1 tests/edge.spec.ts:24:3 › holds a 60-character group name at 1440 (131ms)
  ✓  2 tests/edge.spec.ts:24:3 › holds a 60-character group name at 390 (115ms)
  ✓  3 tests/edge.spec.ts:34:1 › copes with one row, thirty rows and none (239ms)
  ✓  4 tests/edge.spec.ts:60:1 › draws an interval as wide as the scale and a change of exactly zero (118ms)

  4 passed (1.3s)
```

## `cd web && ../scripts/heavy npx playwright test axe.spec.ts`

Exit code 0, 20 s

```

Running 5 tests using 1 worker

  ✓  1 tests/axe.spec.ts:36:3 › has no axe violations in light (4.4s)
  ✓  2 tests/axe.spec.ts:36:3 › has no axe violations in dark (4.5s)
  ✓  3 tests/axe.spec.ts:36:3 › has no axe violations in high contrast (4.4s)
  ✓  4 tests/axe.spec.ts:36:3 › has no axe violations in dark high contrast (4.7s)
  ✓  5 tests/axe.spec.ts:45:1 › has no axe violations on a phone, with the sheet and command menu (1.3s)

  5 passed (19.9s)
```

## `cd web && ../scripts/heavy npx playwright test overview.spec.ts`

Exit code 0, 3 s

```

Running 7 tests using 1 worker

  ✓  1 tests/overview.spec.ts:29:1 › sets each figure against the week before and links it to what it counts (187ms)
  ✓  2 tests/overview.spec.ts:55:1 › says how right the release is from the newest finished run, and opens it (153ms)
  ✓  3 tests/overview.spec.ts:63:1 › reads Not measured when no run has finished, and says how to measure (154ms)
  ✓  4 tests/overview.spec.ts:71:1 › says a figure couldn't be read instead of showing none (155ms)
  ✓  5 tests/overview.spec.ts:77:1 › gives each of many domains one row, the most urgent first, and opens one in full (255ms)
  ✓  6 tests/overview.spec.ts:93:1 › reads Not measured when the newest run records no score (151ms)
  ✓  7 tests/overview.spec.ts:105:1 › opens a week's figure on the same answers it was counted from (269ms)

  7 passed (2.0s)
```

## `cd web && ../scripts/heavy npx playwright test roles.spec.ts`

Exit code 0, 71 s

```

Running 4 tests using 1 worker

  ✓  1 tests/roles.spec.ts:58:5 › as domain_owner › every link on every screen opens (29.9s)
  ✓  2 tests/roles.spec.ts:58:5 › as reviewer › every link on every screen opens (30.2s)
  ✓  3 tests/roles.spec.ts:58:5 › as member › every link on every screen opens (9.5s)
  ✓  4 tests/roles.spec.ts:71:3 › what a role may not do is not offered › a reviewer is offered no download, upload or release action (179ms)

  4 passed (1.2m)
```
