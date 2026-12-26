# Evidence: report-screens

Commit `10f495f`, 2026-12-26T13:03:39Z

## `cd web && npm run lint`

Exit code 0, 0 s

```

> assay-web@0.1.0 lint
> biome ci --error-on-warnings . && stylelint "src/**/*.css" && npm run types && node codegen/tokens.mjs --check

[0m[34mChecked 147 files in 51[0m[0m[2m[34mms[0m[0m[34m.[0m[0m[34m No fixes applied.[0m

> assay-web@0.1.0 types
> tsc && tsc -p tsconfig.node.json

Tokens match SPEC.md and pass contrast in four themes.
```

## `cd web && npm test`

Exit code 0, 1 s

```

> assay-web@0.1.0 test
> vitest run --passWithNoTests


 RUN  v5.1.2 /Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/report-screens/web


 Test Files  12 passed (12)
      Tests  110 passed (110)
   Start at  18:33:40
   Duration  266ms (import 57%, tests 19%, transform 15%, worker 9%)
```

## `cd web && npm run build && ls -l dist/assets/*.js | awk '{printf "%.2f kB %s\n", $5/1000, $9}' | sort -rn`

Exit code 0, 1 s

```
dist/assets/Document-DcqJGL5N.js                     9.65 kB │ gzip:   3.93 kB
dist/assets/Compare-C23jbi1I.js                      9.70 kB │ gzip:   3.57 kB
dist/assets/verdict-DrmR33cM.js                     10.44 kB │ gzip:   4.31 kB
dist/assets/TestSets-B0H2c801.js                    11.32 kB │ gzip:   3.95 kB
dist/assets/Ask-DfSYJDUe.js                         11.63 kB │ gzip:   4.61 kB
dist/assets/CommandMenu-BEdiaouO.js                 12.39 kB │ gzip:   5.02 kB
dist/assets/Dialog-CBeGCXQV.js                      13.75 kB │ gzip:   5.65 kB
dist/assets/Analytics-D9LWrovU.js                   14.62 kB │ gzip:   5.30 kB
dist/assets/Overview-r9mpViLW.js                    15.08 kB │ gzip:   5.21 kB
dist/assets/Text-DR0klmx-.js                        20.91 kB │ gzip:   6.97 kB
dist/assets/History-DsOKxn0b.js                     22.39 kB │ gzip:   8.00 kB
dist/assets/Trace-RIH8zD8x.js                       26.61 kB │ gzip:   8.98 kB
dist/assets/Menu-D29-_u9d.js                        31.69 kB │ gzip:  12.41 kB
dist/assets/Page-BnK2Hpz8.js                        47.90 kB │ gzip:  16.62 kB
dist/assets/useMultipleSelectionState-DXUbh-8F.js   57.88 kB │ gzip:  17.24 kB
dist/assets/TableView-DX8QgHO9.js                   67.35 kB │ gzip:  20.22 kB
dist/assets/routes-CGKmIg5L.js                      87.17 kB │ gzip:  26.53 kB
dist/assets/index-CgzthWL-.js                      328.37 kB │ gzip: 107.65 kB

✓ built in 94ms
328.37 kB dist/assets/index-CgzthWL-.js
87.17 kB dist/assets/routes-CGKmIg5L.js
67.35 kB dist/assets/TableView-DX8QgHO9.js
57.88 kB dist/assets/useMultipleSelectionState-DXUbh-8F.js
47.90 kB dist/assets/Page-BnK2Hpz8.js
31.69 kB dist/assets/Menu-D29-_u9d.js
26.61 kB dist/assets/Trace-RIH8zD8x.js
22.39 kB dist/assets/History-DsOKxn0b.js
20.91 kB dist/assets/Text-DR0klmx-.js
15.08 kB dist/assets/Overview-r9mpViLW.js
14.62 kB dist/assets/Analytics-D9LWrovU.js
13.76 kB dist/assets/Dialog-CBeGCXQV.js
12.39 kB dist/assets/CommandMenu-BEdiaouO.js
11.63 kB dist/assets/Ask-DfSYJDUe.js
11.33 kB dist/assets/TestSets-B0H2c801.js
10.45 kB dist/assets/verdict-DrmR33cM.js
9.70 kB dist/assets/Compare-C23jbi1I.js
9.65 kB dist/assets/Document-DcqJGL5N.js
9.00 kB dist/assets/Releases-CzDl1Cmi.js
8.43 kB dist/assets/Review-pQeNlChK.js
7.84 kB dist/assets/Refusal-BYnFcna1.js
7.22 kB dist/assets/Questions-DvfG8x84.js
6.14 kB dist/assets/List-i0f6dCRS.js
5.79 kB dist/assets/model-CKO33XOC.js
5.44 kB dist/assets/Answers-DlC-z9Dc.js
4.76 kB dist/assets/List-8ZDZRhe9.js
4.36 kB dist/assets/Modal-BQkDh3rY.js
2.26 kB dist/assets/gate-C792ACt0.js
2.02 kB dist/assets/Release-CppHHnSH.js
1.69 kB dist/assets/parts-CKOMz952.js
1.55 kB dist/assets/model-CXGBPxtV.js
1.08 kB dist/assets/SignIn-D0xnbUZ8.js
0.94 kB dist/assets/marks-C2tz085A.js
0.72 kB dist/assets/NoReport-Parzo6Rn.js
0.67 kB dist/assets/PickMenuList-BroS2opL.js
0.56 kB dist/assets/number-D6UvPg9C.js
0.54 kB dist/assets/useFormReset-C5x5-35s.js
0.41 kB dist/assets/Section-4RxGIEDd.js
0.36 kB dist/assets/useLabel-nZVmLEIV.js
0.23 kB dist/assets/refresh-Ce1qvgJn.js
```

## `! grep -rlE "Halden|fixture-access|fixture-0137|Bereavement|Expense policy|hr-policy-dev" web/dist`

Exit code 0, 0 s

```

```

## `cd web && ../scripts/heavy npx playwright test alone.spec.ts refusal.spec.ts review.spec.ts gate.spec.ts contract.spec.ts narrow.spec.ts`

Exit code 0, 7 s

```

Running 43 tests using 1 worker

  ✓   1 tests/alone.spec.ts:5:1 › gives each run of one release a row of its own kind, with its share and interval (122ms)
  ✓   2 tests/alone.spec.ts:22:1 › answers first: how many are right, and how sure that is (119ms)
  ✓   3 tests/alone.spec.ts:34:1 › counts where the wrong answers went wrong, and lists the ones chosen (257ms)
  ✓   4 tests/alone.spec.ts:56:1 › shows the rest of the failed questions on request, each told apart by its ID (182ms)
  ✓   5 tests/alone.spec.ts:64:1 › keeps a filter it was opened with, including failures with no recorded step (100ms)
  ✓   6 tests/alone.spec.ts:70:1 › claims no score for the stand-in model (112ms)
  ✓   7 tests/alone.spec.ts:80:1 › says a stopped run stopped, and why (89ms)
  ✓   8 tests/contract.spec.ts:14:1 › counts a release's hidden documents and never names them (98ms)
  ✓   9 tests/contract.spec.ts:47:1 › after a later failed check, promotes only without the gate and with a reason (242ms)
  ✓  10 tests/contract.spec.ts:57:1 › shows which model a release needs when it is no longer running (195ms)
  ✓  11 tests/contract.spec.ts:68:3 › says who had read a sealed set before the run: 4 (98ms)
  ✓  12 tests/contract.spec.ts:68:3 › says who had read a sealed set before the run: Not recorded (93ms)
  ✓  13 tests/gate.spec.ts:19:1 › says what each setting means and sends none that were left alone (281ms)
  ✓  14 tests/gate.spec.ts:38:1 › marks what was changed and starts the run with exactly that (336ms)
  ✓  15 tests/gate.spec.ts:69:1 › asks a run of one release only for what it is measured against (256ms)
  ✓  16 tests/gate.spec.ts:77:1 › asks for the size again once a setting changes (220ms)
  ✓  17 tests/gate.spec.ts:87:1 › shows the server's refusal of a setting (224ms)
  ✓  18 tests/gate.spec.ts:94:1 › says what each hard check tried, how often, when, and what a check not run needs (122ms)
  ✓  19 tests/narrow.spec.ts:6:1 › keeps what tells rows apart and what to do next (122ms)
  ✓  20 tests/narrow.spec.ts:14:1 › shows the start of a very long question in the recent list (105ms)
  ✓  21 tests/narrow.spec.ts:24:3 › as a member › keeps the two lines of a long error heading apart (86ms)
  ✓  22 tests/refusal.spec.ts:22:1 › is reached from the report and opens on the suggested line (241ms)
  ✓  23 tests/refusal.spec.ts:34:1 › moves one counted line at a time from the keyboard (191ms)
  ✓  24 tests/refusal.spec.ts:50:1 › follows a drag to the line that place on the axis stands for (169ms)
  ✓  25 tests/refusal.spec.ts:62:1 › opens the trace of a point, and of a question a line would change (139ms)
  ✓  26 tests/refusal.spec.ts:70:1 › starts a new release from the chosen line (261ms)
  ✓  27 tests/refusal.spec.ts:91:1 › takes a typed refusal line as a score, and an empty box as no change (298ms)
  ✓  28 tests/refusal.spec.ts:120:1 › says no line is clearly better when the interval includes no gain (104ms)
  ✓  29 tests/refusal.spec.ts:136:1 › tells the held-out gain apart from the counts, which are over every question (98ms)
  ✓  30 tests/refusal.spec.ts:143:1 › says how many questions it leaves out for this reader (95ms)
  ✓  31 tests/refusal.spec.ts:151:1 › says why a run can't be used, with nothing to try again (89ms)
  ✓  32 tests/refusal.spec.ts:163:3 › with the stand-in model › offers no line to use (104ms)
  ✓  33 tests/refusal.spec.ts:175:3 › as a reviewer › can see the lines and not start a release (118ms)
  ✓  34 tests/review.spec.ts:22:1 › shows the question, the expected answer and the evidence marked in its document (168ms)
  ✓  35 tests/review.spec.ts:36:1 › accepts, skips and goes back from the keyboard, sending what was read (111ms)
  ✓  36 tests/review.spec.ts:60:1 › retires only with a reason, typed without the keys deciding anything (159ms)
  ✓  37 tests/review.spec.ts:90:1 › keeps the reason box when R follows a decision at once (177ms)
  ✓  38 tests/review.spec.ts:112:1 › asks to read again a question that changed, and doesn't count it (147ms)
  ✓  39 tests/review.spec.ts:123:1 › says a failed save failed and stays on the question (137ms)
  ✓  40 tests/review.spec.ts:135:1 › reads on past the first page without a pause (174ms)
  ✓  41 tests/review.spec.ts:144:1 › shows every word of a long question before it can be accepted (99ms)
  ✓  42 tests/review.spec.ts:179:1 › says a quote that isn't in its document isn't there (95ms)
  ✓  43 tests/review.spec.ts:218:3 › as a member › may not read the questions (88ms)

  43 passed (7.5s)
```

## `cd web && ../scripts/heavy npx playwright test work.spec.ts`

Exit code 0, 32 s

```

Running 26 tests using 1 worker

  ✓   1 tests/work.spec.ts:18:1 › opens on what needs doing, most urgent first, and a quiet domain stays quiet (285ms)
  ✓   2 tests/work.spec.ts:34:1 › sends a file only after somebody is named who may read it (243ms)
  ✓   3 tests/work.spec.ts:54:1 › says which file wasn't taken, and why (201ms)
  ✓   4 tests/work.spec.ts:75:1 › rolls back with the reason it was given (168ms)
  ✓   5 tests/work.spec.ts:88:1 › marks the box for a paragraph and the paragraph for a box, and shows what was read wrongly (230ms)
  ✓   6 tests/work.spec.ts:110:1 › says what deleting can't reach, then shows what was removed (2.0s)
  ✓   7 tests/work.spec.ts:125:1 › shows what was live when, and promotes on the gate's word by sending its decision (205ms)
  ✓   8 tests/work.spec.ts:141:1 › promoting without the gate needs a reason, and sends it (233ms)
  ✓   9 tests/work.spec.ts:160:1 › publishes with only the settings that were changed (168ms)
  ✓  10 tests/work.spec.ts:170:1 › keeps the filters in the address and compares two chosen answers (343ms)
  ✓  11 tests/work.spec.ts:188:1 › draws the cut and names the live release's colour when comparing (98ms)
  ✓  12 tests/work.spec.ts:195:1 › shows what two answers read, and how two versions of a document differ (170ms)
  ✓  13 tests/work.spec.ts:211:1 › answers one question with its sample size, and each point leads to the answers (293ms)
  ✓  14 tests/work.spec.ts:226:1 › lists an import's problems and shows a run's cost before it starts (292ms)
  ✓  15 tests/work.spec.ts:246:3 › as a member › offers no action the role doesn't allow (93ms)
  ✓  16 tests/work.spec.ts:257:1 › somebody who only asks starts at the question, with no overview to open (98ms)
  ✓  17 tests/work.spec.ts:281:1 › has no accessibility violations in light, dark or high contrast (9.8s)
  ✓  18 tests/work.spec.ts:309:3 › fits 1920 px without scrolling sideways (5.0s)
  ✓  19 tests/work.spec.ts:309:3 › fits 1024 px without scrolling sideways (5.0s)
  ✓  20 tests/work.spec.ts:309:3 › fits 390 px without scrolling sideways (5.1s)
  ✓  21 tests/work.spec.ts:319:1 › draws a recent period by the hour, and keeps a period that was chosen (158ms)
  ✓  22 tests/work.spec.ts:336:1 › says where the money went by call, and from how many answers (93ms)
  ✓  23 tests/work.spec.ts:343:1 › sets two releases side by side with their samples, and judges neither (88ms)
  ✓  24 tests/work.spec.ts:354:1 › continues a stopped run only after the cost of what is left has been seen (200ms)
  ✓  25 tests/work.spec.ts:368:1 › says why a run can't be continued and offers no way to (168ms)
  ✓  26 tests/work.spec.ts:382:1 › a run the budget no longer covers says why and can't be continued (183ms)

  26 passed (31.6s)
```

## `cd web && ../scripts/heavy npx playwright test app.spec.ts`

Exit code 0, 123 s

```

Running 44 tests using 1 worker

  ✓   1 tests/app.spec.ts:22:3 › signed out › asks to sign in, says why it failed, and returns to the address asked for (264ms)
  ✓   2 tests/app.spec.ts:34:3 › signed out › does not follow a next address to another site (163ms)
  ✓   3 tests/app.spec.ts:44:1 › goes from the reports list to a report, to a question's trace, and back (436ms)
  ✓   4 tests/app.spec.ts:60:1 › answers with sources beside it and leads to the trace (189ms)
  ✓   5 tests/app.spec.ts:70:1 › says when a claim failed a check, under the answer and in the trace (206ms)
  ✓   6 tests/app.spec.ts:85:3 › has its own form for: refuse this (137ms)
  ✓   7 tests/app.spec.ts:85:3 › has its own form for: cut it off (133ms)
  ✓   8 tests/app.spec.ts:85:3 › has its own form for: drop the line (130ms)
  ✓   9 tests/app.spec.ts:85:3 › has its own form for: make it fail (127ms)
  ✓  10 tests/app.spec.ts:85:3 › has its own form for: over the limit (102ms)
  ✓  11 tests/app.spec.ts:92:1 › takes a withdrawn answer and its sources off the page (101ms)
  ✓  12 tests/app.spec.ts:99:1 › refuses a question over the limit before sending it (99ms)
  ✓  13 tests/app.spec.ts:107:1 › says why in a sentence and shows what reranking moved (151ms)
  ✓  14 tests/app.spec.ts:121:1 › marks a chosen passage everywhere and keeps it in the address (197ms)
  ✓  15 tests/app.spec.ts:134:1 › walks the passages with the keyboard, the panel following (145ms)
  ✓  16 tests/app.spec.ts:153:1 › has an address for each part of a trace, and says where the reader is (312ms)
  ✓  17 tests/app.spec.ts:171:1 › draws waiting hollow, and says so when it wasn't recorded (160ms)
  ✓  18 tests/app.spec.ts:182:1 › gives each run the gate's own reason (103ms)
  ✓  19 tests/app.spec.ts:193:3 › with the stand-in model › calls its runs real runs whose answers mean nothing (126ms)
  ✓  20 tests/app.spec.ts:202:3 › with the stand-in model › shows no score from it on the overview (126ms)
  ✓  21 tests/app.spec.ts:215:1 › counts only people's own questions until test questions are asked for (379ms)
  ✓  22 tests/app.spec.ts:241:3 › as a member › says who may see Analytics and leads back, with nothing to try again (136ms)
  ✓  23 tests/app.spec.ts:251:1 › shows on a phone the claim and its passage together (234ms)
  ✓  24 tests/app.spec.ts:266:1 › links a source to its line in the trace (227ms)
  ✓  25 tests/app.spec.ts:275:1 › can be stopped while it waits (150ms)
  ✓  26 tests/app.spec.ts:285:1 › says what a trace is missing and what was removed (168ms)
  ✓  27 tests/app.spec.ts:296:1 › gives a run without a report its own state and a way back (904ms)
  ✓  28 tests/app.spec.ts:303:1 › shows why two releases answered differently on one rank axis (149ms)
  ✓  29 tests/app.spec.ts:313:1 › shows nothing of one domain in another, and forgets it on the way (294ms)
  ✓  30 tests/app.spec.ts:329:1 › finds a real answer from the command menu by keyboard (125ms)
  ✓  31 tests/app.spec.ts:371:3 › app screens have no axe violations in light (18.7s)
  ✓  32 tests/app.spec.ts:371:3 › app screens have no axe violations in dark (18.7s)
  ✓  33 tests/app.spec.ts:371:3 › app screens have no axe violations in high contrast (18.5s)
  ✓  34 tests/app.spec.ts:371:3 › app screens have no axe violations in dark high contrast (18.6s)
  ✓  35 tests/app.spec.ts:404:5 › light › Ask with an answer, and its passage sheet, have no axe violations (488ms)
  ✓  36 tests/app.spec.ts:417:7 › light › signed out › sign-in has no axe violations, before and after a wrong password (365ms)
  ✓  37 tests/app.spec.ts:404:5 › dark high contrast › Ask with an answer, and its passage sheet, have no axe violations (450ms)
  ✓  38 tests/app.spec.ts:417:7 › dark high contrast › signed out › sign-in has no axe violations, before and after a wrong password (387ms)
  ✓  39 tests/app.spec.ts:431:1 › app screens never scroll sideways at any width (38.5s)
  ✓  40 tests/app.spec.ts:443:1 › signs out and forgets (219ms)
  ✓  41 tests/app.spec.ts:451:1 › a number the answer worked out is shown beside its claim, and not as a warning (100ms)
  ✓  42 tests/app.spec.ts:459:1 › an earlier answer opens with its passages beside it, and closes again (225ms)
  ✓  43 tests/app.spec.ts:477:1 › an earlier answer that can't be read says so and leaves the question box (88ms)
  ✓  44 tests/app.spec.ts:483:1 › tells apart passages that carry one document's title (109ms)

  44 passed (2.0m)
```

## `cd web && ../scripts/heavy npx playwright test report.spec.ts`

Exit code 0, 7 s

```

Running 21 tests using 1 worker

  ✓   1 tests/report.spec.ts:23:1 › shows all seven states, each marked as fixture data (563ms)
  ✓   2 tests/report.spec.ts:34:1 › works from the keyboard: move, open, go deeper, come back (207ms)
  ✓   3 tests/report.spec.ts:56:1 › drills from a row to one question and keeps the path back (348ms)
  ✓   4 tests/report.spec.ts:85:1 › restores every selection from the address (676ms)
  ✓   5 tests/report.spec.ts:98:1 › replays earlier looks from the slider (154ms)
  ✓   6 tests/report.spec.ts:112:1 › turns the plot into a table with one key (948ms)
  ✓   7 tests/report.spec.ts:123:1 › runs commands and switches appearance (402ms)
  ✓   8 tests/report.spec.ts:138:1 › offers no dead links, and says why promotion is unavailable (215ms)
  ✓   9 tests/report.spec.ts:152:1 › explains an unknown report and leads somewhere real (162ms)
  ✓  10 tests/report.spec.ts:159:1 › says what to do when the report can't be read (72ms)
  ✓  11 tests/report.spec.ts:166:1 › prints with the fixture mark and without the frame (138ms)
  ✓  12 tests/report.spec.ts:174:1 › opens each part of the changed-answers bar (239ms)
  ✓  13 tests/report.spec.ts:184:1 › shows one history chart, chosen by series (183ms)
  ✓  14 tests/report.spec.ts:195:1 › opens a group named in the verdict, and calls releases by number (196ms)
  ✓  15 tests/report.spec.ts:203:1 › keeps both releases' shares when the panel is docked and in print (156ms)
  ✓  16 tests/report.spec.ts:212:1 › does not call an uncalibrated judge's marks fixed, broken or right (228ms)
  ✓  17 tests/report.spec.ts:223:1 › shows both releases at each stage (138ms)
  ✓  18 tests/report.spec.ts:232:1 › opens Export on a press made before its menu has loaded (217ms)
  ✓  19 tests/report.spec.ts:249:1 › leaves interaction hints out of print (111ms)
  ✓  20 tests/report.spec.ts:256:1 › keeps the wordmark's weight and width in the built styles (127ms)
  ✓  21 tests/report.spec.ts:263:1 › calls every measure by its name in the contract, with its cut-off and which way is better (118ms)

  21 passed (6.3s)
```

## `cd web && ../scripts/heavy npx playwright test edge.spec.ts`

Exit code 0, 2 s

```

Running 4 tests using 1 worker

  ✓  1 tests/edge.spec.ts:24:3 › holds a 60-character group name at 1440 (128ms)
  ✓  2 tests/edge.spec.ts:24:3 › holds a 60-character group name at 390 (137ms)
  ✓  3 tests/edge.spec.ts:34:1 › copes with one row, thirty rows and none (225ms)
  ✓  4 tests/edge.spec.ts:60:1 › draws an interval as wide as the scale and a change of exactly zero (113ms)

  4 passed (1.3s)
```

## `cd web && ../scripts/heavy npx playwright test axe.spec.ts`

Exit code 0, 19 s

```

Running 5 tests using 1 worker

  ✓  1 tests/axe.spec.ts:36:3 › has no axe violations in light (4.1s)
  ✓  2 tests/axe.spec.ts:36:3 › has no axe violations in dark (4.1s)
  ✓  3 tests/axe.spec.ts:36:3 › has no axe violations in high contrast (4.3s)
  ✓  4 tests/axe.spec.ts:36:3 › has no axe violations in dark high contrast (4.3s)
  ✓  5 tests/axe.spec.ts:45:1 › has no axe violations on a phone, with the sheet and command menu (1.1s)

  5 passed (18.8s)
```

## `cd web && ../scripts/heavy npx playwright test overview.spec.ts`

Exit code 0, 2 s

```

Running 7 tests using 1 worker

  ✓  1 tests/overview.spec.ts:29:1 › sets each figure against the week before and links it to what it counts (129ms)
  ✓  2 tests/overview.spec.ts:55:1 › says how right the release is from the newest finished run, and opens it (147ms)
  ✓  3 tests/overview.spec.ts:63:1 › reads Not measured when no run has finished, and says how to measure (146ms)
  ✓  4 tests/overview.spec.ts:71:1 › says a figure couldn't be read instead of showing none (139ms)
  ✓  5 tests/overview.spec.ts:77:1 › gives each of many domains one row, the most urgent first, and opens one in full (204ms)
  ✓  6 tests/overview.spec.ts:93:1 › reads Not measured when the newest run records no score (141ms)
  ✓  7 tests/overview.spec.ts:105:1 › opens a week's figure on the same answers it was counted from (261ms)

  7 passed (1.8s)
```

## `cd web && ../scripts/heavy npx playwright test roles.spec.ts`

Exit code 0, 73 s

```

Running 4 tests using 1 worker

  ✓  1 tests/roles.spec.ts:58:5 › as domain_owner › every link on every screen opens (31.1s)
  ✓  2 tests/roles.spec.ts:58:5 › as reviewer › every link on every screen opens (30.8s)
  ✓  3 tests/roles.spec.ts:58:5 › as member › every link on every screen opens (9.8s)
  ✓  4 tests/roles.spec.ts:71:3 › what a role may not do is not offered › a reviewer is offered no download, upload or release action (159ms)

  4 passed (1.2m)
```
