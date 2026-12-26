# Evidence: web-screens

Commit `0f5b04a`, 2026-12-26T05:20:02Z

## `cd web && npm run lint`

Exit code 0, 1 s

```

> pelorant-web@0.1.0 lint
> biome ci --error-on-warnings . && stylelint "src/**/*.css" && npm run types && node codegen/tokens.mjs --check

[0m[34mChecked 122 files in 69[0m[0m[2m[34mms[0m[0m[34m.[0m[0m[34m No fixes applied.[0m

> pelorant-web@0.1.0 types
> tsc && tsc -p tsconfig.node.json

Tokens match SPEC.md and pass contrast in four themes.
```

## `cd web && npm test`

Exit code 0, 1 s

```

> pelorant-web@0.1.0 test
> vitest run --passWithNoTests


 RUN  v5.1.2 /Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/web-screens/web


 Test Files  8 passed (8)
      Tests  95 passed (95)
   Start at  10:50:04
   Duration  342ms (import 49%, transform 30%, tests 15%, worker 6%)
```

## `cd web && npm run build && ls -l dist/assets/*.js | awk '{printf "%.2f kB %s\n", $5/1000, $9}' | sort -rn`

Exit code 0, 2 s

```
dist/assets/List-mZ_p1jFw.js                         6.13 kB │ gzip:   2.54 kB
dist/assets/Questions-7qapzjQB.js                    7.21 kB │ gzip:   2.95 kB
dist/assets/Releases-qiamr242.js                     7.79 kB │ gzip:   2.99 kB
dist/assets/TestSets-stZc8tES.js                     8.29 kB │ gzip:   2.84 kB
dist/assets/Document-BmItj536.js                     9.65 kB │ gzip:   3.93 kB
dist/assets/Compare-CSqaFXID.js                      9.70 kB │ gzip:   3.59 kB
dist/assets/verdict-BPEXqOGM.js                     11.00 kB │ gzip:   4.49 kB
dist/assets/Ask-CZb1tuam.js                         11.64 kB │ gzip:   4.60 kB
dist/assets/CommandMenu-Cyn4maAw.js                 12.39 kB │ gzip:   5.02 kB
dist/assets/Dialog-CJBnR8Ok.js                      13.75 kB │ gzip:   5.65 kB
dist/assets/Analytics-KMuzQTC9.js                   14.40 kB │ gzip:   5.24 kB
dist/assets/Overview-BItD3MkF.js                    14.77 kB │ gzip:   5.16 kB
dist/assets/Text-D2DhFJMW.js                        20.91 kB │ gzip:   6.97 kB
dist/assets/History-Di7JEmxX.js                     22.37 kB │ gzip:   7.99 kB
dist/assets/Trace-DcyFvnfK.js                       26.34 kB │ gzip:   8.95 kB
dist/assets/Menu-C2nc0K-j.js                        31.69 kB │ gzip:  12.41 kB
dist/assets/Page-Bz-42xrY.js                        48.03 kB │ gzip:  16.69 kB
dist/assets/useMultipleSelectionState-DpjNkGrj.js   57.88 kB │ gzip:  17.24 kB
dist/assets/TableView-AUjOVlBr.js                   67.35 kB │ gzip:  20.22 kB
dist/assets/routes-C5CkWUB2.js                      71.38 kB │ gzip:  22.30 kB
dist/assets/index-DBcDZIai.js                      318.84 kB │ gzip: 104.93 kB

✓ built in 241ms
318.84 kB dist/assets/index-DBcDZIai.js
71.38 kB dist/assets/routes-C5CkWUB2.js
67.35 kB dist/assets/TableView-AUjOVlBr.js
57.88 kB dist/assets/useMultipleSelectionState-DpjNkGrj.js
48.04 kB dist/assets/Page-Bz-42xrY.js
31.69 kB dist/assets/Menu-C2nc0K-j.js
26.34 kB dist/assets/Trace-DcyFvnfK.js
22.38 kB dist/assets/History-Di7JEmxX.js
20.91 kB dist/assets/Text-D2DhFJMW.js
14.78 kB dist/assets/Overview-BItD3MkF.js
14.40 kB dist/assets/Analytics-KMuzQTC9.js
13.76 kB dist/assets/Dialog-CJBnR8Ok.js
12.39 kB dist/assets/CommandMenu-Cyn4maAw.js
11.64 kB dist/assets/Ask-CZb1tuam.js
11.00 kB dist/assets/verdict-BPEXqOGM.js
9.70 kB dist/assets/Compare-CSqaFXID.js
9.65 kB dist/assets/Document-BmItj536.js
8.29 kB dist/assets/TestSets-stZc8tES.js
7.80 kB dist/assets/Releases-qiamr242.js
7.21 kB dist/assets/Questions-7qapzjQB.js
6.13 kB dist/assets/List-mZ_p1jFw.js
5.52 kB dist/assets/model-Dz4VA5k8.js
5.43 kB dist/assets/Answers-CGAD3ebb.js
4.45 kB dist/assets/ToggleButton-B7AXPHPf.js
4.36 kB dist/assets/Modal-CR9oigrl.js
2.81 kB dist/assets/List-DL7H8wd-.js
1.80 kB dist/assets/Release-CqjKL44J.js
1.69 kB dist/assets/parts-BgdBiCpq.js
1.55 kB dist/assets/model-CXGBPxtV.js
1.08 kB dist/assets/SignIn-BRS6hZKN.js
0.72 kB dist/assets/NoReport-BTU0cpT5.js
0.67 kB dist/assets/PickMenuList-WJF2ZiTk.js
0.56 kB dist/assets/number-D6UvPg9C.js
0.54 kB dist/assets/useFormReset-BLde6YiC.js
0.41 kB dist/assets/Section-D5Xz870p.js
0.36 kB dist/assets/useLabel-C_mc-f2A.js
0.23 kB dist/assets/refresh-alA7dZgb.js
```

## `for f in $(git ls-tree -r --name-only a1265ed web/src/styles); do git show a1265ed:$f; done | wc -l; cat web/src/styles/*.css | wc -l; wc -l web/src/styles/*.css`

Exit code 0, 0 s

```
    3998
    5252
     728 web/src/styles/app.css
      90 web/src/styles/base.css
     742 web/src/styles/evidence.css
     158 web/src/styles/marks.css
     300 web/src/styles/overview.css
     756 web/src/styles/report.css
    1504 web/src/styles/screens.css
     118 web/src/styles/tokens.css
     856 web/src/styles/work.css
    5252 total
```

## `! grep -rlE "Halden|fixture-access|fixture-0137|Bereavement|Expense policy" web/dist`

Exit code 0, 0 s

```

```

## `cd web && ../scripts/heavy npx playwright test work.spec.ts`

Exit code 0, 39 s

```

Running 26 tests using 1 worker

  ✓   1 tests/work.spec.ts:18:1 › opens on what needs doing, most urgent first, and a quiet domain stays quiet (389ms)
  ✓   2 tests/work.spec.ts:34:1 › sends a file only after somebody is named who may read it (346ms)
  ✓   3 tests/work.spec.ts:54:1 › says which file wasn't taken, and why (240ms)
  ✓   4 tests/work.spec.ts:75:1 › rolls back with the reason it was given (283ms)
  ✓   5 tests/work.spec.ts:88:1 › marks the box for a paragraph and the paragraph for a box, and shows what was read wrongly (329ms)
  ✓   6 tests/work.spec.ts:110:1 › says what deleting can't reach, then shows what was removed (2.1s)
  ✓   7 tests/work.spec.ts:125:1 › shows what was live when, and promotes on the gate's word by sending its decision (301ms)
  ✓   8 tests/work.spec.ts:141:1 › promoting without the gate needs a reason, and sends it (343ms)
  ✓   9 tests/work.spec.ts:160:1 › publishes with only the settings that were changed (284ms)
  ✓  10 tests/work.spec.ts:170:1 › keeps the filters in the address and compares two chosen answers (453ms)
  ✓  11 tests/work.spec.ts:188:1 › draws the cut and names the live release's colour when comparing (143ms)
  ✓  12 tests/work.spec.ts:195:1 › shows what two answers read, and how two versions of a document differ (247ms)
  ✓  13 tests/work.spec.ts:211:1 › answers one question with its sample size, and each point leads to the answers (362ms)
  ✓  14 tests/work.spec.ts:226:1 › lists an import's problems and shows a run's cost before it starts (330ms)
  ✓  15 tests/work.spec.ts:246:3 › as a member › offers no action the role doesn't allow (126ms)
  ✓  16 tests/work.spec.ts:257:1 › somebody who only asks starts at the question, with no overview to open (122ms)
  ✓  17 tests/work.spec.ts:281:1 › has no accessibility violations in light, dark or high contrast (11.6s)
  ✓  18 tests/work.spec.ts:309:3 › fits 1920 px without scrolling sideways (5.4s)
  ✓  19 tests/work.spec.ts:309:3 › fits 1024 px without scrolling sideways (5.7s)
  ✓  20 tests/work.spec.ts:309:3 › fits 390 px without scrolling sideways (5.5s)
  ✓  21 tests/work.spec.ts:319:1 › draws a recent period by the hour, and keeps a period that was chosen (277ms)
  ✓  22 tests/work.spec.ts:336:1 › says where the money went by call, and from how many answers (200ms)
  ✓  23 tests/work.spec.ts:343:1 › sets two releases side by side with their samples, and judges neither (190ms)
  ✓  24 tests/work.spec.ts:354:1 › continues a stopped run only after the cost of what is left has been seen (326ms)
  ✓  25 tests/work.spec.ts:365:1 › says why a run can't be continued and offers no way to (330ms)
  ✓  26 tests/work.spec.ts:376:1 › a run the budget no longer covers says why and can't be continued (342ms)

  26 passed (37.8s)
```

## `cd web && ../scripts/heavy npx playwright test app.spec.ts`

Exit code 0, 134 s

```

Running 39 tests using 1 worker

  ✓   1 tests/app.spec.ts:22:3 › signed out › asks to sign in, says why it failed, and returns to the address asked for (400ms)
  ✓   2 tests/app.spec.ts:34:3 › signed out › does not follow a next address to another site (311ms)
  ✓   3 tests/app.spec.ts:44:1 › goes from the reports list to a report, to a question's trace, and back (715ms)
  ✓   4 tests/app.spec.ts:60:1 › answers with sources beside it and leads to the trace (348ms)
  ✓   5 tests/app.spec.ts:70:1 › says when a claim failed a check, under the answer and in the trace (384ms)
  ✓   6 tests/app.spec.ts:85:3 › has its own form for: refuse this (269ms)
  ✓   7 tests/app.spec.ts:85:3 › has its own form for: cut it off (277ms)
  ✓   8 tests/app.spec.ts:85:3 › has its own form for: drop the line (279ms)
  ✓   9 tests/app.spec.ts:85:3 › has its own form for: make it fail (273ms)
  ✓  10 tests/app.spec.ts:85:3 › has its own form for: over the limit (274ms)
  ✓  11 tests/app.spec.ts:92:1 › takes a withdrawn answer and its sources off the page (293ms)
  ✓  12 tests/app.spec.ts:99:1 › refuses a question over the limit before sending it (286ms)
  ✓  13 tests/app.spec.ts:107:1 › says why in a sentence and shows what reranking moved (430ms)
  ✓  14 tests/app.spec.ts:121:1 › marks a chosen passage everywhere and keeps it in the address (533ms)
  ✓  15 tests/app.spec.ts:134:1 › walks the passages with the keyboard, the panel following (443ms)
  ✓  16 tests/app.spec.ts:153:1 › has an address for each part of a trace, and says where the reader is (685ms)
  ✓  17 tests/app.spec.ts:171:1 › draws waiting hollow, and says so when it wasn't recorded (429ms)
  ✓  18 tests/app.spec.ts:182:1 › gives each run the gate's own reason (226ms)
  ✓  19 tests/app.spec.ts:190:1 › shows on a phone the claim and its passage together (458ms)
  ✓  20 tests/app.spec.ts:205:1 › links a source to its line in the trace (338ms)
  ✓  21 tests/app.spec.ts:214:1 › can be stopped while it waits (266ms)
  ✓  22 tests/app.spec.ts:224:1 › says what a trace is missing and what was removed (358ms)
  ✓  23 tests/app.spec.ts:235:1 › gives a run without a report its own state and a way back (1.0s)
  ✓  24 tests/app.spec.ts:242:1 › shows why two releases answered differently on one rank axis (315ms)
  ✓  25 tests/app.spec.ts:252:1 › shows nothing of one domain in another, and forgets it on the way (488ms)
  ✓  26 tests/app.spec.ts:268:1 › finds a real answer from the command menu by keyboard (277ms)
  ✓  27 tests/app.spec.ts:306:3 › app screens have no axe violations in light (22.1s)
  ✓  28 tests/app.spec.ts:306:3 › app screens have no axe violations in dark (21.9s)
  ✓  29 tests/app.spec.ts:306:3 › app screens have no axe violations in high contrast (18.3s)
  ✓  30 tests/app.spec.ts:306:3 › app screens have no axe violations in dark high contrast (19.7s)
  ✓  31 tests/app.spec.ts:339:5 › light › Ask with an answer, and its passage sheet, have no axe violations (1.0s)
  ✓  32 tests/app.spec.ts:352:7 › light › signed out › sign-in has no axe violations, before and after a wrong password (721ms)
  ✓  33 tests/app.spec.ts:339:5 › dark high contrast › Ask with an answer, and its passage sheet, have no axe violations (979ms)
  ✓  34 tests/app.spec.ts:352:7 › dark high contrast › signed out › sign-in has no axe violations, before and after a wrong password (740ms)
  ✓  35 tests/app.spec.ts:366:1 › app screens never scroll sideways at any width (34.6s)
  ✓  36 tests/app.spec.ts:378:1 › signs out and forgets (313ms)
  ✓  37 tests/app.spec.ts:386:1 › a number the answer worked out is shown beside its claim, and not as a warning (193ms)
  ✓  38 tests/app.spec.ts:394:1 › an earlier answer opens with its passages beside it, and closes again (335ms)
  ✓  39 tests/app.spec.ts:412:1 › an earlier answer that can't be read says so and leaves the question box (191ms)

  39 passed (2.2m)
```

## `cd web && ../scripts/heavy npx playwright test report.spec.ts`

Exit code 0, 13 s

```

Running 20 tests using 1 worker

  ✓   1 tests/report.spec.ts:22:1 › shows all seven states, each marked as fixture data (1.1s)
  ✓   2 tests/report.spec.ts:33:1 › works from the keyboard: move, open, go deeper, come back (773ms)
  ✓   3 tests/report.spec.ts:55:1 › drills from a row to one question and keeps the path back (632ms)
  ✓   4 tests/report.spec.ts:84:1 › restores every selection from the address (1.0s)
  ✓   5 tests/report.spec.ts:97:1 › replays earlier looks from the slider (311ms)
  ✓   6 tests/report.spec.ts:111:1 › turns the plot into a table with one key (1.0s)
  ✓   7 tests/report.spec.ts:122:1 › runs commands and switches appearance (1.3s)
  ✓   8 tests/report.spec.ts:137:1 › offers no dead links, and says why promotion is unavailable (391ms)
  ✓   9 tests/report.spec.ts:151:1 › explains an unknown report and leads somewhere real (293ms)
  ✓  10 tests/report.spec.ts:158:1 › says what to do when the report can't be read (159ms)
  ✓  11 tests/report.spec.ts:165:1 › prints with the fixture mark and without the frame (267ms)
  ✓  12 tests/report.spec.ts:173:1 › opens each part of the changed-answers bar (494ms)
  ✓  13 tests/report.spec.ts:183:1 › shows one history chart, chosen by series (370ms)
  ✓  14 tests/report.spec.ts:194:1 › opens a group named in the verdict, and calls releases by number (367ms)
  ✓  15 tests/report.spec.ts:202:1 › keeps both releases' shares when the panel is docked and in print (360ms)
  ✓  16 tests/report.spec.ts:211:1 › does not call an uncalibrated judge's marks fixed, broken or right (412ms)
  ✓  17 tests/report.spec.ts:222:1 › shows both releases at each stage (242ms)
  ✓  18 tests/report.spec.ts:231:1 › opens Export on a press made before its menu has loaded (355ms)
  ✓  19 tests/report.spec.ts:248:1 › leaves interaction hints out of print (194ms)
  ✓  20 tests/report.spec.ts:255:1 › keeps the wordmark's weight and width in the built styles (192ms)

  20 passed (11.9s)
```

## `cd web && ../scripts/heavy npx playwright test edge.spec.ts`

Exit code 0, 4 s

```

Running 4 tests using 1 worker

  ✓  1 tests/edge.spec.ts:24:3 › holds a 60-character group name at 1440 (297ms)
  ✓  2 tests/edge.spec.ts:24:3 › holds a 60-character group name at 390 (224ms)
  ✓  3 tests/edge.spec.ts:34:1 › copes with one row, thirty rows and none (431ms)
  ✓  4 tests/edge.spec.ts:60:1 › draws an interval as wide as the scale and a change of exactly zero (270ms)

  4 passed (2.8s)
```

## `cd web && ../scripts/heavy npx playwright test axe.spec.ts`

Exit code 0, 47 s

```

Running 5 tests using 1 worker

  ✓  1 tests/axe.spec.ts:36:3 › has no axe violations in light (9.3s)
  ✓  2 tests/axe.spec.ts:36:3 › has no axe violations in dark (10.1s)
  ✓  3 tests/axe.spec.ts:36:3 › has no axe violations in high contrast (10.5s)
  ✓  4 tests/axe.spec.ts:36:3 › has no axe violations in dark high contrast (10.2s)
  ✓  5 tests/axe.spec.ts:45:1 › has no axe violations on a phone, with the sheet and command menu (2.9s)

  5 passed (45.9s)
```

## `cd web && ../scripts/heavy npx playwright test overview.spec.ts`

Exit code 0, 5 s

```

Running 6 tests using 1 worker

  ✓  1 tests/overview.spec.ts:29:1 › sets each figure against the week before and links it to what it counts (327ms)
  ✓  2 tests/overview.spec.ts:55:1 › says how right the release is from the newest finished run, and opens it (269ms)
  ✓  3 tests/overview.spec.ts:63:1 › reads Not measured when no run has finished, and says how to measure (253ms)
  ✓  4 tests/overview.spec.ts:71:1 › says a figure couldn't be read instead of showing none (258ms)
  ✓  5 tests/overview.spec.ts:77:1 › gives each of many domains one row, the most urgent first, and opens one in full (435ms)
  ✓  6 tests/overview.spec.ts:93:1 › reads Not measured when the newest run records no score (255ms)

  6 passed (3.5s)
```

## `cd web && ../scripts/heavy npx playwright test roles.spec.ts`

Exit code 0, 78 s

```

Running 4 tests using 1 worker

  ✓  1 tests/roles.spec.ts:58:5 › as domain_owner › every link on every screen opens (32.5s)
  ✓  2 tests/roles.spec.ts:58:5 › as reviewer › every link on every screen opens (31.9s)
  ✓  3 tests/roles.spec.ts:58:5 › as member › every link on every screen opens (10.4s)
  ✓  4 tests/roles.spec.ts:71:3 › what a role may not do is not offered › a reviewer is offered no download, upload or release action (285ms)

  4 passed (1.3m)
```
