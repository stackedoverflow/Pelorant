# Evidence: web-app

Commit `90c1e0a` with uncommitted changes, 2026-12-25T20:14:26Z

## `cd web && npm run lint`

Exit code 0, 3 s

```

> pelorant-web@0.1.0 lint
> biome ci --error-on-warnings . && stylelint "src/**/*.css" && npm run types && node codegen/tokens.mjs --check

[0m[34mChecked 88 files in 94[0m[0m[2m[34mms[0m[0m[34m.[0m[0m[34m No fixes applied.[0m

> pelorant-web@0.1.0 types
> tsc && tsc -p tsconfig.node.json

Tokens match SPEC.md and pass contrast in four themes.
```

## `cd web && npm test`

Exit code 0, 2 s

```

> pelorant-web@0.1.0 test
> vitest run --passWithNoTests


 RUN  v5.1.2 /Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/web-app/web


 Test Files  5 passed (5)
      Tests  75 passed (75)
   Start at  01:44:30
   Duration  541ms (import 49%, tests 26%, transform 19%, worker 6%)
```

## `cd web && npm run build && ls -l dist/assets/*.js | awk '{printf "%.2f kB %s\n", $5/1000, $9}' | sort -rn`

Exit code 0, 2 s

```
dist/assets/useLabel-CvcCADPy.js                     0.35 kB │ gzip:  0.25 kB
dist/assets/Section-CV_1IP-1.js                      0.40 kB │ gzip:  0.23 kB
dist/assets/useFormReset-CYPw1vp2.js                 0.53 kB │ gzip:  0.35 kB
dist/assets/number-D6UvPg9C.js                       0.56 kB │ gzip:  0.34 kB
dist/assets/PickMenuList-Bu2DCFgS.js                 0.66 kB │ gzip:  0.40 kB
dist/assets/NoReport-ColkD1Zh.js                     0.71 kB │ gzip:  0.42 kB
dist/assets/format-DeEScVfd.js                       0.90 kB │ gzip:  0.52 kB
dist/assets/SignIn-tPbdU41b.js                       1.08 kB │ gzip:  0.59 kB
dist/assets/Markdown-DYStPTsR.js                     1.65 kB │ gzip:  0.82 kB
dist/assets/Release-D3KDZ1wE.js                      2.31 kB │ gzip:  0.93 kB
dist/assets/List-CUlraDvJ.js                         2.83 kB │ gzip:  1.21 kB
dist/assets/say-P-IVhUcB.js                          3.13 kB │ gzip:  1.54 kB
dist/assets/Modal-CnXGhtgI.js                        4.35 kB │ gzip:  1.74 kB
dist/assets/ToggleButton-CtPxlFTF.js                 4.44 kB │ gzip:  1.78 kB
dist/assets/Compare-BuFjk_cf.js                      4.93 kB │ gzip:  1.83 kB
dist/assets/Questions-74SP10mL.js                    7.24 kB │ gzip:  2.95 kB
dist/assets/Ask-Cu2b5vFM.js                         10.06 kB │ gzip:  4.00 kB
dist/assets/verdict-C-cUdPwA.js                     11.04 kB │ gzip:  4.50 kB
dist/assets/CommandMenu-DgWVltEX.js                 12.38 kB │ gzip:  5.01 kB
dist/assets/Dialog-BWFW0GdA.js                      13.77 kB │ gzip:  5.66 kB
dist/assets/Text-Ce0rPgqJ.js                        20.93 kB │ gzip:  6.98 kB
dist/assets/History-T32jMtPd.js                     22.43 kB │ gzip:  8.04 kB
dist/assets/Trace-C5egdB1t.js                       29.93 kB │ gzip: 10.10 kB
dist/assets/Menu-Cpp3-1BC.js                        31.68 kB │ gzip: 12.41 kB
dist/assets/Page-B1sZ_02d.js                        46.73 kB │ gzip: 16.18 kB
dist/assets/useMultipleSelectionState-SDrYXLfU.js   57.85 kB │ gzip: 17.22 kB
dist/assets/TableView-2YA3ascl.js                   67.38 kB │ gzip: 20.23 kB
dist/assets/routes-B4DcoKuX.js                      71.49 kB │ gzip: 22.35 kB
dist/assets/index-0R_KsVYa.js                      304.23 kB │ gzip: 99.55 kB

✓ built in 395ms
304.24 kB dist/assets/index-0R_KsVYa.js
71.50 kB dist/assets/routes-B4DcoKuX.js
67.39 kB dist/assets/TableView-2YA3ascl.js
57.85 kB dist/assets/useMultipleSelectionState-SDrYXLfU.js
46.73 kB dist/assets/Page-B1sZ_02d.js
31.68 kB dist/assets/Menu-Cpp3-1BC.js
29.93 kB dist/assets/Trace-C5egdB1t.js
22.44 kB dist/assets/History-T32jMtPd.js
20.94 kB dist/assets/Text-Ce0rPgqJ.js
13.77 kB dist/assets/Dialog-BWFW0GdA.js
12.39 kB dist/assets/CommandMenu-DgWVltEX.js
11.04 kB dist/assets/verdict-C-cUdPwA.js
10.06 kB dist/assets/Ask-Cu2b5vFM.js
7.25 kB dist/assets/Questions-74SP10mL.js
4.93 kB dist/assets/Compare-BuFjk_cf.js
4.45 kB dist/assets/ToggleButton-CtPxlFTF.js
4.36 kB dist/assets/Modal-CnXGhtgI.js
3.14 kB dist/assets/say-P-IVhUcB.js
2.83 kB dist/assets/List-CUlraDvJ.js
2.32 kB dist/assets/Release-D3KDZ1wE.js
1.65 kB dist/assets/Markdown-DYStPTsR.js
1.08 kB dist/assets/SignIn-tPbdU41b.js
0.90 kB dist/assets/format-DeEScVfd.js
0.71 kB dist/assets/NoReport-ColkD1Zh.js
0.67 kB dist/assets/PickMenuList-Bu2DCFgS.js
0.56 kB dist/assets/number-D6UvPg9C.js
0.53 kB dist/assets/useFormReset-CYPw1vp2.js
0.41 kB dist/assets/Section-CV_1IP-1.js
0.36 kB dist/assets/useLabel-CvcCADPy.js
```

## `! grep -rlE "Halden|fixture-access|fixture-0137|Bereavement" web/dist`

Exit code 0, 0 s

```

```

## `docker compose -f compose.yaml config -q`

Exit code 0, 1 s

```

```

## `docker run --rm -v "$PWD/web/Caddyfile:/etc/caddy/Caddyfile:ro" caddy:2.11.9-alpine caddy validate --config /etc/caddy/Caddyfile`

Exit code 0, 5 s

```
{"level":"info","ts":1798229677.5343578,"msg":"using config from file","file":"/etc/caddy/Caddyfile"}
{"level":"info","ts":1798229677.5351408,"msg":"adapted config to JSON","adapter":"caddyfile"}
{"level":"info","ts":1798229677.535444,"logger":"http.auto_https","msg":"automatic HTTPS is completely disabled for server","server_name":"srv0"}
{"level":"info","ts":1798229677.535704,"logger":"http","msg":"servers shutting down with eternal grace period"}
{"level":"info","ts":1798229677.5358005,"logger":"tls.cache.maintenance","msg":"started background certificate maintenance","cache":"0x33d1d3728500"}
Valid configuration
{"level":"info","ts":1798229677.5359108,"logger":"tls.cache.maintenance","msg":"stopped background certificate maintenance","cache":"0x33d1d3728500"}
```

## `cd web && ../scripts/heavy npx playwright test app.spec.ts`

Exit code 0, 108 s

```

Running 36 tests using 1 worker

  ✓   1 tests/app.spec.ts:22:3 › signed out › asks to sign in, says why it failed, and returns to the address asked for (923ms)
  ✓   2 tests/app.spec.ts:34:3 › signed out › does not follow a next address to another site (413ms)
  ✓   3 tests/app.spec.ts:43:1 › goes from the reports list to a report, to a question's trace, and back (568ms)
  ✓   4 tests/app.spec.ts:59:1 › answers with sources beside it and leads to the trace (169ms)
  ✓   5 tests/app.spec.ts:69:1 › says when a claim failed a check, under the answer and in the trace (219ms)
  ✓   6 tests/app.spec.ts:84:3 › has its own form for: refuse this (140ms)
  ✓   7 tests/app.spec.ts:84:3 › has its own form for: cut it off (149ms)
  ✓   8 tests/app.spec.ts:84:3 › has its own form for: drop the line (121ms)
  ✓   9 tests/app.spec.ts:84:3 › has its own form for: make it fail (129ms)
  ✓  10 tests/app.spec.ts:84:3 › has its own form for: over the limit (144ms)
  ✓  11 tests/app.spec.ts:91:1 › takes a withdrawn answer and its sources off the page (162ms)
  ✓  12 tests/app.spec.ts:98:1 › refuses a question over the limit before sending it (141ms)
  ✓  13 tests/app.spec.ts:106:1 › says why in a sentence and shows what reranking moved (241ms)
  ✓  14 tests/app.spec.ts:120:1 › marks a chosen passage everywhere and keeps it in the address (317ms)
  ✓  15 tests/app.spec.ts:133:1 › walks the passages with the keyboard, the panel following (232ms)
  ✓  16 tests/app.spec.ts:152:1 › has an address for each part of a trace, and says where the reader is (425ms)
  ✓  17 tests/app.spec.ts:170:1 › draws waiting hollow, and says so when it wasn't recorded (264ms)
  ✓  18 tests/app.spec.ts:181:1 › gives each run the gate's own reason (159ms)
  ✓  19 tests/app.spec.ts:189:1 › shows on a phone the claim and its passage together (329ms)
  ✓  20 tests/app.spec.ts:204:1 › links a source to its line in the trace (347ms)
  ✓  21 tests/app.spec.ts:213:1 › can be stopped while it waits (225ms)
  ✓  22 tests/app.spec.ts:223:1 › says what a trace is missing and what was removed (314ms)
  ✓  23 tests/app.spec.ts:234:1 › gives a run without a report its own state and a way back (998ms)
  ✓  24 tests/app.spec.ts:241:1 › shows why two releases answered differently on one rank axis (218ms)
  ✓  25 tests/app.spec.ts:251:1 › shows nothing of one domain in another, and forgets it on the way (481ms)
  ✓  26 tests/app.spec.ts:267:1 › finds a real answer from the command menu by keyboard (223ms)
  ✓  27 tests/app.spec.ts:305:3 › app screens have no axe violations in light (16.9s)
  ✓  28 tests/app.spec.ts:305:3 › app screens have no axe violations in dark (15.2s)
  ✓  29 tests/app.spec.ts:305:3 › app screens have no axe violations in high contrast (15.1s)
  ✓  30 tests/app.spec.ts:305:3 › app screens have no axe violations in dark high contrast (15.4s)
  ✓  31 tests/app.spec.ts:338:5 › light › Ask with an answer, and its passage sheet, have no axe violations (426ms)
  ✓  32 tests/app.spec.ts:351:7 › light › signed out › sign-in has no axe violations, before and after a wrong password (343ms)
  ✓  33 tests/app.spec.ts:338:5 › dark high contrast › Ask with an answer, and its passage sheet, have no axe violations (420ms)
  ✓  34 tests/app.spec.ts:351:7 › dark high contrast › signed out › sign-in has no axe violations, before and after a wrong password (342ms)
  ✓  35 tests/app.spec.ts:365:1 › app screens never scroll sideways at any width (31.5s)
  ✓  36 tests/app.spec.ts:377:1 › signs out and forgets (210ms)

  36 passed (1.8m)
```

## `cd web && ../scripts/heavy npx playwright test report.spec.ts`

Exit code 0, 9 s

```

Running 20 tests using 1 worker

  ✓   1 tests/report.spec.ts:22:1 › shows all seven states, each marked as fixture data (617ms)
  ✓   2 tests/report.spec.ts:33:1 › works from the keyboard: move, open, go deeper, come back (539ms)
  ✓   3 tests/report.spec.ts:55:1 › drills from a row to one question and keeps the path back (358ms)
  ✓   4 tests/report.spec.ts:84:1 › restores every selection from the address (724ms)
  ✓   5 tests/report.spec.ts:97:1 › replays earlier looks from the slider (187ms)
  ✓   6 tests/report.spec.ts:111:1 › turns the plot into a table with one key (929ms)
  ✓   7 tests/report.spec.ts:122:1 › runs commands and switches appearance (1.1s)
  ✓   8 tests/report.spec.ts:137:1 › offers no dead links, and says why promotion is unavailable (270ms)
  ✓   9 tests/report.spec.ts:151:1 › explains an unknown report and leads somewhere real (179ms)
  ✓  10 tests/report.spec.ts:158:1 › says what to do when the report can't be read (84ms)
  ✓  11 tests/report.spec.ts:165:1 › prints with the fixture mark and without the frame (138ms)
  ✓  12 tests/report.spec.ts:173:1 › opens each part of the changed-answers bar (333ms)
  ✓  13 tests/report.spec.ts:183:1 › shows one history chart, chosen by series (285ms)
  ✓  14 tests/report.spec.ts:194:1 › opens a group named in the verdict, and calls releases by number (293ms)
  ✓  15 tests/report.spec.ts:202:1 › keeps both releases' shares when the panel is docked and in print (222ms)
  ✓  16 tests/report.spec.ts:211:1 › does not call an uncalibrated judge's marks fixed, broken or right (357ms)
  ✓  17 tests/report.spec.ts:222:1 › shows both releases at each stage (222ms)
  ✓  18 tests/report.spec.ts:231:1 › opens Export on a press made before its menu has loaded (285ms)
  ✓  19 tests/report.spec.ts:248:1 › leaves interaction hints out of print (195ms)
  ✓  20 tests/report.spec.ts:255:1 › keeps the wordmark's weight and width in the built styles (171ms)

  20 passed (8.2s)
```

## `cd web && ../scripts/heavy npx playwright test edge.spec.ts`

Exit code 0, 3 s

```

Running 4 tests using 1 worker

  ✓  1 tests/edge.spec.ts:24:3 › holds a 60-character group name at 1440 (276ms)
  ✓  2 tests/edge.spec.ts:24:3 › holds a 60-character group name at 390 (222ms)
  ✓  3 tests/edge.spec.ts:34:1 › copes with one row, thirty rows and none (436ms)
  ✓  4 tests/edge.spec.ts:60:1 › draws an interval as wide as the scale and a change of exactly zero (224ms)

  4 passed (2.7s)
```

## `cd web && ../scripts/heavy npx playwright test axe.spec.ts`

Exit code 0, 32 s

```

Running 5 tests using 1 worker

  ✓  1 tests/axe.spec.ts:36:3 › has no axe violations in light (6.1s)
  ✓  2 tests/axe.spec.ts:36:3 › has no axe violations in dark (5.4s)
  ✓  3 tests/axe.spec.ts:36:3 › has no axe violations in high contrast (5.8s)
  ✓  4 tests/axe.spec.ts:36:3 › has no axe violations in dark high contrast (9.6s)
  ✓  5 tests/axe.spec.ts:45:1 › has no axe violations on a phone, with the sheet and command menu (2.2s)

  5 passed (30.8s)
```
