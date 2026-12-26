# Evidence: web-screens

Commit `9025904`, 2026-12-26T04:02:00Z

## `cd web && npm run lint`

Exit code 0, 1 s

```

> assay-web@0.1.0 lint
> biome ci --error-on-warnings . && stylelint "src/**/*.css" && npm run types && node codegen/tokens.mjs --check

[0m[34mChecked 112 files in 54[0m[0m[2m[34mms[0m[0m[34m.[0m[0m[34m No fixes applied.[0m

> assay-web@0.1.0 types
> tsc && tsc -p tsconfig.node.json

Tokens match SPEC.md and pass contrast in four themes.
```

## `cd web && npm test`

Exit code 0, 0 s

```

> assay-web@0.1.0 test
> vitest run --passWithNoTests


 RUN  v5.1.2 /Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/web-screens/web


 Test Files  7 passed (7)
      Tests  88 passed (88)
   Start at  09:32:01
   Duration  151ms (import 56%, transform 21%, tests 18%, worker 5%)
```

## `cd web && npm run build && ls -l dist/assets/*.js | awk '{printf "%.2f kB %s\n", $5/1000, $9}' | sort -rn`

Exit code 0, 1 s

```
dist/assets/Answers-DgsSi99d.js                      5.39 kB │ gzip:   2.13 kB
dist/assets/List-C0ncVku5.js                         6.12 kB │ gzip:   2.53 kB
dist/assets/TestSets-BomCvXJt.js                     6.53 kB │ gzip:   2.50 kB
dist/assets/Questions-CwLFGOrd.js                    7.22 kB │ gzip:   2.94 kB
dist/assets/Releases-FENV1n6q.js                     7.94 kB │ gzip:   3.07 kB
dist/assets/Analytics-CA15VYlI.js                    8.92 kB │ gzip:   3.53 kB
dist/assets/Document-B_hC2n9p.js                     9.63 kB │ gzip:   3.93 kB
dist/assets/Compare-BPXY1DD6.js                      9.69 kB │ gzip:   3.57 kB
dist/assets/Ask-B1nMwaGh.js                          9.98 kB │ gzip:   3.97 kB
dist/assets/verdict-B64Ne1Rf.js                     10.99 kB │ gzip:   4.49 kB
dist/assets/CommandMenu-jIZcMJ2Z.js                 12.39 kB │ gzip:   5.02 kB
dist/assets/Dialog-CtkcxFaA.js                      13.75 kB │ gzip:   5.65 kB
dist/assets/Text-B_1e8Ja3.js                        20.91 kB │ gzip:   6.97 kB
dist/assets/History-sekpihEQ.js                     22.38 kB │ gzip:   8.00 kB
dist/assets/Trace-BmHnevTB.js                       29.72 kB │ gzip:   9.99 kB
dist/assets/Menu-C4At2txP.js                        31.69 kB │ gzip:  12.41 kB
dist/assets/Page-jYpVo-km.js                        47.98 kB │ gzip:  16.66 kB
dist/assets/useMultipleSelectionState-0y8DEuyO.js   57.88 kB │ gzip:  17.24 kB
dist/assets/TableView-DH1zJRRr.js                   67.35 kB │ gzip:  20.22 kB
dist/assets/routes-DrvZX4vR.js                      71.37 kB │ gzip:  22.29 kB
dist/assets/index-DRhYwGxZ.js                      317.44 kB │ gzip: 104.36 kB

✓ built in 126ms
317.44 kB dist/assets/index-DRhYwGxZ.js
71.38 kB dist/assets/routes-DrvZX4vR.js
67.35 kB dist/assets/TableView-DH1zJRRr.js
57.88 kB dist/assets/useMultipleSelectionState-0y8DEuyO.js
47.99 kB dist/assets/Page-jYpVo-km.js
31.69 kB dist/assets/Menu-C4At2txP.js
29.72 kB dist/assets/Trace-BmHnevTB.js
22.38 kB dist/assets/History-sekpihEQ.js
20.91 kB dist/assets/Text-B_1e8Ja3.js
13.76 kB dist/assets/Dialog-CtkcxFaA.js
12.39 kB dist/assets/CommandMenu-jIZcMJ2Z.js
11.00 kB dist/assets/verdict-B64Ne1Rf.js
9.99 kB dist/assets/Ask-B1nMwaGh.js
9.69 kB dist/assets/Compare-BPXY1DD6.js
9.63 kB dist/assets/Document-B_hC2n9p.js
8.93 kB dist/assets/Analytics-CA15VYlI.js
7.95 kB dist/assets/Releases-FENV1n6q.js
7.22 kB dist/assets/Questions-CwLFGOrd.js
6.53 kB dist/assets/TestSets-BomCvXJt.js
6.12 kB dist/assets/List-C0ncVku5.js
5.39 kB dist/assets/Answers-DgsSi99d.js
4.54 kB dist/assets/Overview-6UfBQzIv.js
4.45 kB dist/assets/ToggleButton-v185Ysgy.js
4.36 kB dist/assets/Modal-BYuM8tir.js
2.81 kB dist/assets/List-JeIPj8xG.js
1.80 kB dist/assets/Release-g3DBdDpR.js
1.69 kB dist/assets/parts-CET7VA3B.js
1.66 kB dist/assets/Markdown-CvH0Z88W.js
1.55 kB dist/assets/model-CXGBPxtV.js
1.08 kB dist/assets/SignIn-AVssSvcJ.js
0.72 kB dist/assets/NoReport-Cn3ZjZ5o.js
0.67 kB dist/assets/PickMenuList-BBShdoja.js
0.56 kB dist/assets/number-D6UvPg9C.js
0.54 kB dist/assets/useFormReset-Jax3JHMO.js
0.41 kB dist/assets/Section-Ce7c5TGs.js
0.36 kB dist/assets/useLabel-xoii2K3q.js
0.23 kB dist/assets/refresh-EtHuQfIc.js
```

## `for f in $(git ls-tree -r --name-only a1265ed web/src/styles); do git show a1265ed:$f; done | wc -l; cat web/src/styles/*.css | wc -l; wc -l web/src/styles/*.css`

Exit code 0, 0 s

```
    3998
    4961
     728 web/src/styles/app.css
      90 web/src/styles/base.css
     742 web/src/styles/evidence.css
     158 web/src/styles/marks.css
     756 web/src/styles/report.css
    1486 web/src/styles/screens.css
     118 web/src/styles/tokens.css
     883 web/src/styles/work.css
    4961 total
```

## `! grep -rlE "Halden|fixture-access|fixture-0137|Bereavement|Expense policy" web/dist`

Exit code 0, 0 s

```

```

## `cd web && ../scripts/heavy npx playwright test work.spec.ts`

Exit code 0, 610 s

```
heavy: waiting for process 91373
heavy: waiting for process 91373
heavy: waiting for process 91373
heavy: waiting for process 91373
heavy: waiting for process 91373
heavy: waiting for process 91373
heavy: waiting for process 91373
heavy: waiting for process 91373
heavy: waiting for process 91373
heavy: waiting for process 91373
heavy: waiting for process 91373
heavy: waiting for process 91373
heavy: waiting for process 91373
heavy: waiting for process 91373
heavy: waiting for process 91373
heavy: waiting for process 91373
heavy: waiting for process 91373
heavy: waiting for process 91373
heavy: waiting for process 91373

Running 17 tests using 1 worker

  ✓   1 tests/work.spec.ts:16:1 › opens on what needs doing, most urgent first, and a quiet domain stays quiet (287ms)
  ✓   2 tests/work.spec.ts:27:1 › sends a file only after somebody is named who may read it (197ms)
  ✓   3 tests/work.spec.ts:44:1 › marks the box for a paragraph and the paragraph for a box, and shows what was read wrongly (268ms)
  ✓   4 tests/work.spec.ts:66:1 › says what deleting can't reach, then shows what was removed (2.0s)
  ✓   5 tests/work.spec.ts:81:1 › shows what was live when, and promotes on the gate's word by sending its decision (170ms)
  ✓   6 tests/work.spec.ts:97:1 › promoting without the gate needs a reason, and sends it (222ms)
  ✓   7 tests/work.spec.ts:116:1 › publishes with only the settings that were changed (159ms)
  ✓   8 tests/work.spec.ts:126:1 › keeps the filters in the address and compares two chosen answers (367ms)
  ✓   9 tests/work.spec.ts:144:1 › draws the cut and names the live release's colour when comparing (93ms)
  ✓  10 tests/work.spec.ts:151:1 › shows what two answers read, and how two versions of a document differ (158ms)
  ✓  11 tests/work.spec.ts:167:1 › answers one question with its sample size, and each point leads to the answers (210ms)
  ✓  12 tests/work.spec.ts:180:1 › lists an import's problems and shows a run's cost before it starts (271ms)
  ✓  13 tests/work.spec.ts:198:1 › offers no action the role doesn't allow (87ms)
  ✓  14 tests/work.spec.ts:221:1 › has no accessibility violations in light, dark or high contrast (9.4s)
  ✓  15 tests/work.spec.ts:249:3 › fits 1920 px without scrolling sideways (5.0s)
  ✓  16 tests/work.spec.ts:249:3 › fits 1024 px without scrolling sideways (5.0s)
  ✓  17 tests/work.spec.ts:249:3 › fits 390 px without scrolling sideways (5.0s)

  17 passed (29.8s)
```

## `cd web && ../scripts/heavy npx playwright test app.spec.ts`

Exit code 0, 101 s

```

Running 36 tests using 1 worker

  ✓   1 tests/app.spec.ts:22:3 › signed out › asks to sign in, says why it failed, and returns to the address asked for (278ms)
  ✓   2 tests/app.spec.ts:34:3 › signed out › does not follow a next address to another site (145ms)
  ✓   3 tests/app.spec.ts:44:1 › goes from the reports list to a report, to a question's trace, and back (376ms)
  ✓   4 tests/app.spec.ts:60:1 › answers with sources beside it and leads to the trace (161ms)
  ✓   5 tests/app.spec.ts:70:1 › says when a claim failed a check, under the answer and in the trace (191ms)
  ✓   6 tests/app.spec.ts:85:3 › has its own form for: refuse this (132ms)
  ✓   7 tests/app.spec.ts:85:3 › has its own form for: cut it off (135ms)
  ✓   8 tests/app.spec.ts:85:3 › has its own form for: drop the line (132ms)
  ✓   9 tests/app.spec.ts:85:3 › has its own form for: make it fail (131ms)
  ✓  10 tests/app.spec.ts:85:3 › has its own form for: over the limit (136ms)
  ✓  11 tests/app.spec.ts:92:1 › takes a withdrawn answer and its sources off the page (115ms)
  ✓  12 tests/app.spec.ts:99:1 › refuses a question over the limit before sending it (110ms)
  ✓  13 tests/app.spec.ts:107:1 › says why in a sentence and shows what reranking moved (166ms)
  ✓  14 tests/app.spec.ts:121:1 › marks a chosen passage everywhere and keeps it in the address (207ms)
  ✓  15 tests/app.spec.ts:134:1 › walks the passages with the keyboard, the panel following (142ms)
  ✓  16 tests/app.spec.ts:153:1 › has an address for each part of a trace, and says where the reader is (308ms)
  ✓  17 tests/app.spec.ts:171:1 › draws waiting hollow, and says so when it wasn't recorded (157ms)
  ✓  18 tests/app.spec.ts:182:1 › gives each run the gate's own reason (90ms)
  ✓  19 tests/app.spec.ts:190:1 › shows on a phone the claim and its passage together (219ms)
  ✓  20 tests/app.spec.ts:205:1 › links a source to its line in the trace (182ms)
  ✓  21 tests/app.spec.ts:214:1 › can be stopped while it waits (133ms)
  ✓  22 tests/app.spec.ts:224:1 › says what a trace is missing and what was removed (159ms)
  ✓  23 tests/app.spec.ts:235:1 › gives a run without a report its own state and a way back (939ms)
  ✓  24 tests/app.spec.ts:242:1 › shows why two releases answered differently on one rank axis (203ms)
  ✓  25 tests/app.spec.ts:252:1 › shows nothing of one domain in another, and forgets it on the way (352ms)
  ✓  26 tests/app.spec.ts:268:1 › finds a real answer from the command menu by keyboard (124ms)
  ✓  27 tests/app.spec.ts:306:3 › app screens have no axe violations in light (15.3s)
  ✓  28 tests/app.spec.ts:306:3 › app screens have no axe violations in dark (15.2s)
  ✓  29 tests/app.spec.ts:306:3 › app screens have no axe violations in high contrast (15.2s)
  ✓  30 tests/app.spec.ts:306:3 › app screens have no axe violations in dark high contrast (15.2s)
  ✓  31 tests/app.spec.ts:339:5 › light › Ask with an answer, and its passage sheet, have no axe violations (469ms)
  ✓  32 tests/app.spec.ts:352:7 › light › signed out › sign-in has no axe violations, before and after a wrong password (360ms)
  ✓  33 tests/app.spec.ts:339:5 › dark high contrast › Ask with an answer, and its passage sheet, have no axe violations (493ms)
  ✓  34 tests/app.spec.ts:352:7 › dark high contrast › signed out › sign-in has no axe violations, before and after a wrong password (422ms)
  ✓  35 tests/app.spec.ts:366:1 › app screens never scroll sideways at any width (31.4s)
  ✓  36 tests/app.spec.ts:378:1 › signs out and forgets (206ms)

  36 passed (1.7m)
```

## `cd web && ../scripts/heavy npx playwright test report.spec.ts`

Exit code 0, 8 s

```

Running 20 tests using 1 worker

  ✓   1 tests/report.spec.ts:22:1 › shows all seven states, each marked as fixture data (506ms)
  ✓   2 tests/report.spec.ts:33:1 › works from the keyboard: move, open, go deeper, come back (538ms)
  ✓   3 tests/report.spec.ts:55:1 › drills from a row to one question and keeps the path back (392ms)
  ✓   4 tests/report.spec.ts:84:1 › restores every selection from the address (665ms)
  ✓   5 tests/report.spec.ts:97:1 › replays earlier looks from the slider (162ms)
  ✓   6 tests/report.spec.ts:111:1 › turns the plot into a table with one key (910ms)
  ✓   7 tests/report.spec.ts:122:1 › runs commands and switches appearance (1.1s)
  ✓   8 tests/report.spec.ts:137:1 › offers no dead links, and says why promotion is unavailable (217ms)
  ✓   9 tests/report.spec.ts:151:1 › explains an unknown report and leads somewhere real (165ms)
  ✓  10 tests/report.spec.ts:158:1 › says what to do when the report can't be read (79ms)
  ✓  11 tests/report.spec.ts:165:1 › prints with the fixture mark and without the frame (128ms)
  ✓  12 tests/report.spec.ts:173:1 › opens each part of the changed-answers bar (328ms)
  ✓  13 tests/report.spec.ts:183:1 › shows one history chart, chosen by series (211ms)
  ✓  14 tests/report.spec.ts:194:1 › opens a group named in the verdict, and calls releases by number (215ms)
  ✓  15 tests/report.spec.ts:202:1 › keeps both releases' shares when the panel is docked and in print (206ms)
  ✓  16 tests/report.spec.ts:211:1 › does not call an uncalibrated judge's marks fixed, broken or right (242ms)
  ✓  17 tests/report.spec.ts:222:1 › shows both releases at each stage (154ms)
  ✓  18 tests/report.spec.ts:231:1 › opens Export on a press made before its menu has loaded (201ms)
  ✓  19 tests/report.spec.ts:248:1 › leaves interaction hints out of print (124ms)
  ✓  20 tests/report.spec.ts:255:1 › keeps the wordmark's weight and width in the built styles (99ms)

  20 passed (7.4s)
```

## `cd web && ../scripts/heavy npx playwright test edge.spec.ts`

Exit code 0, 9 s

```
heavy: waiting for process 9090

Running 4 tests using 1 worker

  ✓  1 tests/edge.spec.ts:24:3 › holds a 60-character group name at 1440 (160ms)
  ✓  2 tests/edge.spec.ts:24:3 › holds a 60-character group name at 390 (121ms)
  ✓  3 tests/edge.spec.ts:34:1 › copes with one row, thirty rows and none (274ms)
  ✓  4 tests/edge.spec.ts:60:1 › draws an interval as wide as the scale and a change of exactly zero (120ms)

  4 passed (1.4s)
```

## `cd web && ../scripts/heavy npx playwright test axe.spec.ts`

Exit code 0, 20 s

```

Running 5 tests using 1 worker

  ✓  1 tests/axe.spec.ts:36:3 › has no axe violations in light (4.7s)
  ✓  2 tests/axe.spec.ts:36:3 › has no axe violations in dark (4.4s)
  ✓  3 tests/axe.spec.ts:36:3 › has no axe violations in high contrast (4.5s)
  ✓  4 tests/axe.spec.ts:36:3 › has no axe violations in dark high contrast (4.0s)
  ✓  5 tests/axe.spec.ts:45:1 › has no axe violations on a phone, with the sheet and command menu (1.3s)

  5 passed (19.6s)
```
