# Evidence: web-app

Commit `84107b7`, 2026-12-25T19:34:26Z

## `cd web && npm run lint`

Exit code 0, 2 s

```

> assay-web@0.1.0 lint
> biome ci --error-on-warnings . && stylelint "src/**/*.css" && npm run types && node codegen/tokens.mjs --check

[0m[34mChecked 85 files in 74[0m[0m[2m[34mms[0m[0m[34m.[0m[0m[34m No fixes applied.[0m

> assay-web@0.1.0 types
> tsc && tsc -p tsconfig.node.json

Tokens match SPEC.md and pass contrast in four themes.
```

## `cd web && npm test`

Exit code 0, 2 s

```

> assay-web@0.1.0 test
> vitest run --passWithNoTests


 RUN  v5.1.2 /Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/web-app/web


 Test Files  4 passed (4)
      Tests  65 passed (65)
   Start at  01:04:29
   Duration  732ms (transform 73%, import 17%, tests 9%, worker 2%)
```

## `cd web && npm run build && ls -l dist/assets/*.js | awk '{printf "%.2f kB %s\n", $5/1000, $9}' | sort -rn`

Exit code 0, 2 s

```
dist/assets/routes-D0oAiUHF.css        17.76 kB │ gzip:  4.21 kB
dist/assets/index-DrYhrI1P.css         28.56 kB │ gzip:  6.70 kB
dist/assets/useLabel-H6Sq2XIy.js        0.36 kB │ gzip:  0.26 kB
dist/assets/Section-CRto17vm.js         0.40 kB │ gzip:  0.23 kB
dist/assets/useFormReset-DUu3gskq.js    0.53 kB │ gzip:  0.35 kB
dist/assets/number-D6UvPg9C.js          0.56 kB │ gzip:  0.34 kB
dist/assets/PickMenuList-Cw8uDpb4.js    0.66 kB │ gzip:  0.40 kB
dist/assets/NoReport-DH4yDgvK.js        0.71 kB │ gzip:  0.42 kB
dist/assets/format-DeEScVfd.js          0.90 kB │ gzip:  0.52 kB
dist/assets/SignIn-Cmda8UL-.js          1.08 kB │ gzip:  0.59 kB
dist/assets/Markdown-ChvVdfXr.js        1.65 kB │ gzip:  0.82 kB
dist/assets/Ruler-CFOvVz7N.js           1.88 kB │ gzip:  0.89 kB
dist/assets/Release-GP2uhSAO.js         2.31 kB │ gzip:  0.93 kB
dist/assets/say-P-IVhUcB.js             3.13 kB │ gzip:  1.54 kB
dist/assets/List-DPksr3zT.js            3.47 kB │ gzip:  1.48 kB
dist/assets/Compare-DiQzXWcd.js         3.60 kB │ gzip:  1.22 kB
dist/assets/Modal-rAH5I_6I.js           4.36 kB │ gzip:  1.75 kB
dist/assets/ToggleButton-CZou8KsY.js    4.42 kB │ gzip:  1.78 kB
dist/assets/Questions-WIGMnOwY.js       7.24 kB │ gzip:  2.94 kB
dist/assets/Ask-Dd8feYSU.js             8.77 kB │ gzip:  3.56 kB
dist/assets/CommandMenu-DVVd4RyO.js    12.34 kB │ gzip:  4.99 kB
dist/assets/Dialog-3o-HcOM1.js         13.73 kB │ gzip:  5.66 kB
dist/assets/Trace-DrOGNX1B.js          22.29 kB │ gzip:  7.18 kB
dist/assets/History-Ws9J5Zfw.js        22.46 kB │ gzip:  8.05 kB
dist/assets/Menu-DuD4QU5s.js           31.63 kB │ gzip: 12.41 kB
dist/assets/Page-CKyBsRMp.js           46.68 kB │ gzip: 16.18 kB
dist/assets/TableView-DUKgkmCW.js      67.26 kB │ gzip: 20.19 kB
dist/assets/getItemCount-CJ2Z8-6a.js   78.67 kB │ gzip: 23.46 kB
dist/assets/routes-BpA7-jo7.js         78.88 kB │ gzip: 25.22 kB
dist/assets/index--nxNNKao.js         303.89 kB │ gzip: 99.40 kB

✓ built in 290ms
303.90 kB dist/assets/index--nxNNKao.js
78.88 kB dist/assets/routes-BpA7-jo7.js
78.67 kB dist/assets/getItemCount-CJ2Z8-6a.js
67.27 kB dist/assets/TableView-DUKgkmCW.js
46.69 kB dist/assets/Page-CKyBsRMp.js
31.63 kB dist/assets/Menu-DuD4QU5s.js
22.46 kB dist/assets/History-Ws9J5Zfw.js
22.29 kB dist/assets/Trace-DrOGNX1B.js
13.74 kB dist/assets/Dialog-3o-HcOM1.js
12.35 kB dist/assets/CommandMenu-DVVd4RyO.js
8.78 kB dist/assets/Ask-Dd8feYSU.js
7.24 kB dist/assets/Questions-WIGMnOwY.js
4.43 kB dist/assets/ToggleButton-CZou8KsY.js
4.36 kB dist/assets/Modal-rAH5I_6I.js
3.60 kB dist/assets/Compare-DiQzXWcd.js
3.48 kB dist/assets/List-DPksr3zT.js
3.14 kB dist/assets/say-P-IVhUcB.js
2.32 kB dist/assets/Release-GP2uhSAO.js
1.88 kB dist/assets/Ruler-CFOvVz7N.js
1.65 kB dist/assets/Markdown-ChvVdfXr.js
1.08 kB dist/assets/SignIn-Cmda8UL-.js
0.90 kB dist/assets/format-DeEScVfd.js
0.71 kB dist/assets/NoReport-DH4yDgvK.js
0.67 kB dist/assets/PickMenuList-Cw8uDpb4.js
0.56 kB dist/assets/number-D6UvPg9C.js
0.53 kB dist/assets/useFormReset-DUu3gskq.js
0.41 kB dist/assets/Section-CRto17vm.js
0.37 kB dist/assets/useLabel-H6Sq2XIy.js
```

## `! grep -rlE "Halden|fixture-access|fixture-0137|Bereavement" web/dist`

Exit code 0, 0 s

```

```

## `docker compose -f compose.yaml config -q`

Exit code 0, 0 s

```

```

## `docker run --rm -v "$PWD/web/Caddyfile:/etc/caddy/Caddyfile:ro" caddy:2.11.9-alpine caddy validate --config /etc/caddy/Caddyfile`

Exit code 0, 1 s

```
{"level":"info","ts":1798227272.945961,"msg":"using config from file","file":"/etc/caddy/Caddyfile"}
{"level":"info","ts":1798227272.9478812,"msg":"adapted config to JSON","adapter":"caddyfile"}
{"level":"info","ts":1798227272.9487565,"logger":"http.auto_https","msg":"automatic HTTPS is completely disabled for server","server_name":"srv0"}
{"level":"info","ts":1798227272.949363,"logger":"http","msg":"servers shutting down with eternal grace period"}
{"level":"info","ts":1798227272.9495893,"logger":"tls.cache.maintenance","msg":"started background certificate maintenance","cache":"0x35e5ad921900"}
{"level":"info","ts":1798227272.9499757,"logger":"tls.cache.maintenance","msg":"stopped background certificate maintenance","cache":"0x35e5ad921900"}
Valid configuration
```

## `cd web && ../scripts/heavy npx playwright test app.spec.ts`

Exit code 0, 136 s

```

Running 24 tests using 1 worker

  ✓   1 tests/app.spec.ts:24:3 › signed out › asks to sign in, says why it failed, and returns to the address asked for (877ms)
  ✓   2 tests/app.spec.ts:36:3 › signed out › does not follow a next address to another site (353ms)
  ✓   3 tests/app.spec.ts:45:1 › goes from the reports list to a report, to a question's trace, and back (1.2s)
  ✓   4 tests/app.spec.ts:61:1 › answers with sources beside it and leads to the trace (342ms)
  ✓   5 tests/app.spec.ts:80:3 › has its own form for: refuse this (320ms)
  ✓   6 tests/app.spec.ts:80:3 › has its own form for: cut it off (310ms)
  ✓   7 tests/app.spec.ts:80:3 › has its own form for: drop the line (314ms)
  ✓   8 tests/app.spec.ts:80:3 › has its own form for: make it fail (319ms)
  ✓   9 tests/app.spec.ts:80:3 › has its own form for: over the limit (314ms)
  ✓  10 tests/app.spec.ts:87:1 › takes a withdrawn answer and its sources off the page (283ms)
  ✓  11 tests/app.spec.ts:94:1 › refuses a question over the limit before sending it (302ms)
  ✓  12 tests/app.spec.ts:102:1 › says why in a sentence and shows what reranking moved (404ms)
  ✓  13 tests/app.spec.ts:111:1 › marks a chosen passage everywhere and keeps it in the address (591ms)
  ✓  14 tests/app.spec.ts:124:1 › says what a trace is missing and what was removed (523ms)
  ✓  15 tests/app.spec.ts:135:1 › gives a run without a report its own state and a way back (1.0s)
  ✓  16 tests/app.spec.ts:142:1 › opens a comparison on the first difference (247ms)
  ✓  17 tests/app.spec.ts:148:1 › shows nothing of one domain in another (437ms)
  ✓  18 tests/app.spec.ts:160:1 › finds a real answer from the command menu by keyboard (321ms)
  ✓  19 tests/app.spec.ts:196:3 › app screens have no axe violations in light (22.9s)
  ✓  20 tests/app.spec.ts:196:3 › app screens have no axe violations in dark (21.6s)
  ✓  21 tests/app.spec.ts:196:3 › app screens have no axe violations in high contrast (20.7s)
  ✓  22 tests/app.spec.ts:196:3 › app screens have no axe violations in dark high contrast (22.8s)
  ✓  23 tests/app.spec.ts:216:1 › app screens never scroll sideways at any width (33.4s)
  ✓  24 tests/app.spec.ts:228:1 › signs out and forgets (458ms)

  24 passed (2.2m)
```

## `cd web && ../scripts/heavy npx playwright test report.spec.ts`

Exit code 0, 18 s

```

Running 20 tests using 1 worker

  ✓   1 tests/report.spec.ts:22:1 › shows all seven states, each marked as fixture data (1.5s)
  ✓   2 tests/report.spec.ts:33:1 › works from the keyboard: move, open, go deeper, come back (647ms)
  ✓   3 tests/report.spec.ts:55:1 › drills from a row to one question and keeps the path back (844ms)
  ✓   4 tests/report.spec.ts:84:1 › restores every selection from the address (1.4s)
  ✓   5 tests/report.spec.ts:97:1 › replays earlier looks from the slider (497ms)
  ✓   6 tests/report.spec.ts:111:1 › turns the plot into a table with one key (651ms)
  ✓   7 tests/report.spec.ts:122:1 › runs commands and switches appearance (1.1s)
  ✓   8 tests/report.spec.ts:137:1 › offers no dead links, and says why promotion is unavailable (611ms)
  ✓   9 tests/report.spec.ts:151:1 › explains an unknown report and leads somewhere real (357ms)
  ✓  10 tests/report.spec.ts:158:1 › says what to do when the report can't be read (304ms)
  ✓  11 tests/report.spec.ts:165:1 › prints with the fixture mark and without the frame (328ms)
  ✓  12 tests/report.spec.ts:173:1 › opens each part of the changed-answers bar (576ms)
  ✓  13 tests/report.spec.ts:183:1 › shows one history chart, chosen by series (515ms)
  ✓  14 tests/report.spec.ts:194:1 › opens a group named in the verdict, and calls releases by number (511ms)
  ✓  15 tests/report.spec.ts:202:1 › keeps both releases' shares when the panel is docked and in print (474ms)
  ✓  16 tests/report.spec.ts:211:1 › does not call an uncalibrated judge's marks fixed, broken or right (578ms)
  ✓  17 tests/report.spec.ts:222:1 › shows both releases at each stage (357ms)
  ✓  18 tests/report.spec.ts:231:1 › opens Export on a press made before its menu has loaded (478ms)
  ✓  19 tests/report.spec.ts:248:1 › leaves interaction hints out of print (333ms)
  ✓  20 tests/report.spec.ts:255:1 › keeps the wordmark's weight and width in the built styles (310ms)

  20 passed (15.6s)
```

## `cd web && ../scripts/heavy npx playwright test edge.spec.ts`

Exit code 0, 5 s

```

Running 4 tests using 1 worker

  ✓  1 tests/edge.spec.ts:24:3 › holds a 60-character group name at 1440 (356ms)
  ✓  2 tests/edge.spec.ts:24:3 › holds a 60-character group name at 390 (266ms)
  ✓  3 tests/edge.spec.ts:34:1 › copes with one row, thirty rows and none (509ms)
  ✓  4 tests/edge.spec.ts:60:1 › draws an interval as wide as the scale and a change of exactly zero (328ms)

  4 passed (3.2s)
```

## `cd web && ../scripts/heavy npx playwright test axe.spec.ts`

Exit code 0, 48 s

```

Running 5 tests using 1 worker

  ✓  1 tests/axe.spec.ts:36:3 › has no axe violations in light (10.2s)
  ✓  2 tests/axe.spec.ts:36:3 › has no axe violations in dark (10.3s)
  ✓  3 tests/axe.spec.ts:36:3 › has no axe violations in high contrast (11.3s)
  ✓  4 tests/axe.spec.ts:36:3 › has no axe violations in dark high contrast (10.3s)
  ✓  5 tests/axe.spec.ts:45:1 › has no axe violations on a phone, with the sheet and command menu (2.6s)

  5 passed (46.4s)
```
