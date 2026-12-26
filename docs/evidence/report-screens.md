# Evidence: report-screens

Commit `aae5212`, 2026-12-26T13:11:21Z

## `cd web && npm run lint`

Exit code 1, 0 s

```

> assay-web@0.1.0 lint
> biome ci --error-on-warnings . && stylelint "src/**/*.css" && npm run types && node codegen/tokens.mjs --check

[0msrc/review/Review.tsx[0m[0m:[0m[0m324[0m[0m:[0m[0m20[0m[0m [0m[0msuppressions/unused[0m[0m [0m[0m━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━[0m[0m

[0m[0m  [0m[0m[1m[33m⚠[0m[0m [0m[0m[33mSuppression comment has no effect. Remove the suppression or make sure you are suppressing the correct rule.[0m[0m
[0m[0m  [0m[0m
[0m[0m  [0m[0m  [0m[0m[1m322 │ [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m<[0m[0ml[0m[0ma[0m[0mb[0m[0me[0m[0ml[0m[0m [0m[0mc[0m[0ml[0m[0ma[0m[0ms[0m[0ms[0m[0mN[0m[0ma[0m[0mm[0m[0me[0m[0m=[0m[0m"[0m[0mf[0m[0mi[0m[0me[0m[0ml[0m[0md[0m[0m"[0m[0m>[0m[0m
[0m[0m  [0m[0m  [0m[0m[1m323 │ [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0mW[0m[0mh[0m[0my[0m[0m [0m[0mr[0m[0me[0m[0mt[0m[0mi[0m[0mr[0m[0me[0m[0m [0m[0mi[0m[0mt[0m[0m?[0m[0m
[0m[0m  [0m[0m[1m[31m>[0m[0m [0m[0m[1m324 │ [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m{[0m[0m/[0m[0m*[0m[0m [0m[0mb[0m[0mi[0m[0mo[0m[0mm[0m[0me[0m[0m-[0m[0mi[0m[0mg[0m[0mn[0m[0mo[0m[0mr[0m[0me[0m[0m [0m[0ml[0m[0mi[0m[0mn[0m[0mt[0m[0m/[0m[0ma[0m[0m1[0m[0m1[0m[0my[0m[0m/[0m[0mn[0m[0mo[0m[0mA[0m[0mu[0m[0mt[0m[0mo[0m[0mf[0m[0mo[0m[0mc[0m[0mu[0m[0ms[0m[0m:[0m[0m [0m[0mt[0m[0mh[0m[0me[0m[0m [0m[0mr[0m[0me[0m[0ma[0m[0md[0m[0me[0m[0mr[0m[0m [0m[0ma[0m[0ms[0m[0mk[0m[0me[0m[0md[0m[0m [0m[0mt[0m[0mo[0m[0m [0m[0mt[0m[0my[0m[0mp[0m[0me[0m[0m [0m[0ma[0m[0m [0m[0mr[0m[0me[0m[0ma[0m[0ms[0m[0mo[0m[0mn[0m[0m [0m[0mb[0m[0my[0m[0m [0m[0mp[0m[0mr[0m[0me[0m[0ms[0m[0ms[0m[0mi[0m[0mn[0m[0mg[0m[0m [0m[0mR[0m[0m [0m[0m*[0m[0m/[0m[0m}[0m[0m
[0m[0m  [0m[0m [0m[0m [0m[0m [0m[0m[1m   │ [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m
[0m[0m  [0m[0m  [0m[0m[1m325 │ [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m<[0m[0mi[0m[0mn[0m[0mp[0m[0mu[0m[0mt[0m[0m
[0m[0m  [0m[0m  [0m[0m[1m326 │ [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0ma[0m[0mu[0m[0mt[0m[0mo[0m[0mF[0m[0mo[0m[0mc[0m[0mu[0m[0ms[0m[0m
[0m[0m  [0m[0m
[0m
[0msrc/review/Review.tsx[0m[0m:[0m[0m326[0m[0m:[0m[0m21[0m[0m [0m[0m]8;;https://biomejs.dev/linter/rules/no-autofocus\lint/a11y/noAutofocus]8;;\[0m[0m [0m[0m[30m[47m FIXABLE [0m[0m [0m[0m━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━[0m[0m

[0m[0m  [0m[0m[1m[31m✖[0m[0m [0m[0m[31mAvoid the [0m[0m[1m[31mautoFocus[0m[0m[31m attribute.[0m[0m
[0m[0m  [0m[0m
[0m[0m  [0m[0m  [0m[0m[1m324 │ [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m{[0m[0m/[0m[0m*[0m[0m [0m[0mb[0m[0mi[0m[0mo[0m[0mm[0m[0me[0m[0m-[0m[0mi[0m[0mg[0m[0mn[0m[0mo[0m[0mr[0m[0me[0m[0m [0m[0ml[0m[0mi[0m[0mn[0m[0mt[0m[0m/[0m[0ma[0m[0m1[0m[0m1[0m[0my[0m[0m/[0m[0mn[0m[0mo[0m[0mA[0m[0mu[0m[0mt[0m[0mo[0m[0mf[0m[0mo[0m[0mc[0m[0mu[0m[0ms[0m[0m:[0m[0m [0m[0mt[0m[0mh[0m[0me[0m[0m [0m[0mr[0m[0me[0m[0ma[0m[0md[0m[0me[0m[0mr[0m[0m [0m[0ma[0m[0ms[0m[0mk[0m[0me[0m[0md[0m[0m [0m[0mt[0m[0mo[0m[0m [0m[0mt[0m[0my[0m[0mp[0m[0me[0m[0m [0m[0ma[0m[0m [0m[0mr[0m[0me[0m[0ma[0m[0ms[0m[0mo[0m[0mn[0m[0m [0m[0mb[0m[0my[0m[0m [0m[0mp[0m[0mr[0m[0me[0m[0ms[0m[0ms[0m[0mi[0m[0mn[0m[0mg[0m[0m [0m[0mR[0m[0m [0m[0m*[0m[0m/[0m[0m}[0m[0m
[0m[0m  [0m[0m  [0m[0m[1m325 │ [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m<[0m[0mi[0m[0mn[0m[0mp[0m[0mu[0m[0mt[0m[0m
[0m[0m  [0m[0m[1m[31m>[0m[0m [0m[0m[1m326 │ [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0ma[0m[0mu[0m[0mt[0m[0mo[0m[0mF[0m[0mo[0m[0mc[0m[0mu[0m[0ms[0m[0m
[0m[0m  [0m[0m [0m[0m [0m[0m [0m[0m[1m   │ [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m[1m[31m^[0m[0m
[0m[0m  [0m[0m  [0m[0m[1m327 │ [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0mr[0m[0me[0m[0mq[0m[0mu[0m[0mi[0m[0mr[0m[0me[0m[0md[0m[0m
[0m[0m  [0m[0m  [0m[0m[1m328 │ [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0mm[0m[0ma[0m[0mx[0m[0mL[0m[0me[0m[0mn[0m[0mg[0m[0mt[0m[0mh[0m[0m=[0m[0m{[0m[0m5[0m[0m0[0m[0m0[0m[0m}[0m[0m
[0m[0m  [0m[0m
[0m[0m  [0m[0m[1m[34mℹ[0m[0m [0m[0m[34mAutofocus moves keyboard focus without the user asking for it. This can disorient screen reader users and people who navigate with a keyboard.[0m[0m
[0m[0m  [0m[0m
[0m[0m  [0m[0m[1m[34mℹ[0m[0m [0m[0m[34mUnsafe fix: Remove the [0m[0m[1m[34mautoFocus[0m[0m[34m attribute.[0m[0m
[0m[0m  [0m[0m
[0m[0m  [0m[0m  [0m[0m[1m324[0m[0m [0m[0m[1m324[0m[0m[1m │ [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m{[0m[0m/[0m[0m*[0m[0m [0m[0mb[0m[0mi[0m[0mo[0m[0mm[0m[0me[0m[0m-[0m[0mi[0m[0mg[0m[0mn[0m[0mo[0m[0mr[0m[0me[0m[0m [0m[0ml[0m[0mi[0m[0mn[0m[0mt[0m[0m/[0m[0ma[0m[0m1[0m[0m1[0m[0my[0m[0m/[0m[0mn[0m[0mo[0m[0mA[0m[0mu[0m[0mt[0m[0mo[0m[0mf[0m[0mo[0m[0mc[0m[0mu[0m[0ms[0m[0m:[0m[0m [0m[0mt[0m[0mh[0m[0me[0m[0m [0m[0mr[0m[0me[0m[0ma[0m[0md[0m[0me[0m[0mr[0m[0m [0m[0ma[0m[0ms[0m[0mk[0m[0me[0m[0md[0m[0m [0m[0mt[0m[0mo[0m[0m [0m[0mt[0m[0my[0m[0mp[0m[0me[0m[0m [0m[0ma[0m[0m [0m[0mr[0m[0me[0m[0ma[0m[0ms[0m[0mo[0m[0mn[0m[0m [0m[0mb[0m[0my[0m[0m [0m[0mp[0m[0mr[0m[0me[0m[0ms[0m[0ms[0m[0mi[0m[0mn[0m[0mg[0m[0m [0m[0mR[0m[0m [0m[0m*[0m[0m/[0m[0m}[0m[0m
[0m[0m  [0m[0m  [0m[0m[1m325[0m[0m [0m[0m[1m325[0m[0m[1m │ [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m<[0m[0mi[0m[0mn[0m[0mp[0m[0mu[0m[0mt[0m[0m
[0m[0m  [0m[0m  [0m[0m[1m326[0m[0m [0m[0m [0m[0m [0m[0m [0m[0m[1m │ [0m[0m[31m-[0m[0m [0m[0m[1m[2m[31m·[0m[0m[1m[2m[31m·[0m[0m[1m[2m[31m·[0m[0m[1m[2m[31m·[0m[0m[1m[2m[31m·[0m[0m[1m[2m[31m·[0m[0m[1m[2m[31m·[0m[0m[1m[2m[31m·[0m[0m[1m[2m[31m·[0m[0m[1m[2m[31m·[0m[0m[1m[2m[31m·[0m[0m[1m[2m[31m·[0m[0m[1m[2m[31m·[0m[0m[1m[2m[31m·[0m[0m[1m[2m[31m·[0m[0m[1m[2m[31m·[0m[0m[1m[2m[31m·[0m[0m[1m[2m[31m·[0m[0m[1m[2m[31m·[0m[0m[1m[2m[31m·[0m[0m[1m[31ma[0m[0m[1m[31mu[0m[0m[1m[31mt[0m[0m[1m[31mo[0m[0m[1m[31mF[0m[0m[1m[31mo[0m[0m[1m[31mc[0m[0m[1m[31mu[0m[0m[1m[31ms[0m[0m
[0m[0m  [0m[0m  [0m[0m[1m327[0m[0m [0m[0m[1m326[0m[0m[1m │ [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0mr[0m[0me[0m[0mq[0m[0mu[0m[0mi[0m[0mr[0m[0me[0m[0md[0m[0m
[0m[0m  [0m[0m  [0m[0m[1m328[0m[0m [0m[0m[1m327[0m[0m[1m │ [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0m [0m[0mm[0m[0ma[0m[0mx[0m[0mL[0m[0me[0m[0mn[0m[0mg[0m[0mt[0m[0mh[0m[0m=[0m[0m{[0m[0m5[0m[0m0[0m[0m0[0m[0m}[0m[0m
[0m[0m  [0m[0m
[0m
[0m[34mChecked 147 files in 28[0m[0m[2m[34mms[0m[0m[34m.[0m[0m[34m No fixes applied.[0m[0m
[0m[0m[31mFound [0m[0m[31m1[0m[0m[31m error.[0m[0m
[0m[0m[33mFound [0m[0m[33m1[0m[0m[33m warning.[0m
[0mci[0m[0m [0m[0m━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━[0m[0m

[0m[0m  [0m[0m[1m[31m✖[0m[0m [0m[0m[31mSome [0m[0m[1m[31mwarnings[0m[0m[31m were emitted while [0m[0m[1m[31mrunning checks[0m[0m[31m.[0m[0m
[0m[0m  [0m[0m
[0m
```

## `cd web && npm test`

Exit code 0, 1 s

```

> assay-web@0.1.0 test
> vitest run --passWithNoTests


 RUN  v5.1.2 /Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/report-screens/web


 Test Files  12 passed (12)
      Tests  110 passed (110)
   Start at  18:41:22
   Duration  286ms (import 56%, transform 26%, tests 13%, worker 5%)
```

## `cd web && npm run build && ls -l dist/assets/*.js | awk '{printf "%.2f kB %s\n", $5/1000, $9}' | sort -rn`

Exit code 0, 1 s

```
dist/assets/Document-DjAahynu.js                     9.65 kB │ gzip:   3.93 kB
dist/assets/Compare-BR5vaJUX.js                      9.70 kB │ gzip:   3.57 kB
dist/assets/verdict-BEyTr8vs.js                     10.44 kB │ gzip:   4.31 kB
dist/assets/TestSets-t9BGdm8Y.js                    11.32 kB │ gzip:   3.95 kB
dist/assets/Ask-CztGw7oj.js                         11.63 kB │ gzip:   4.61 kB
dist/assets/CommandMenu-Cmn_P_JV.js                 12.39 kB │ gzip:   5.02 kB
dist/assets/Dialog-SPqi8vOk.js                      13.75 kB │ gzip:   5.65 kB
dist/assets/Analytics-DeldE_Uq.js                   14.62 kB │ gzip:   5.30 kB
dist/assets/Overview-B4MtbTXw.js                    15.08 kB │ gzip:   5.21 kB
dist/assets/Text-BotTL2fH.js                        20.91 kB │ gzip:   6.97 kB
dist/assets/History-Bd61_1DO.js                     22.39 kB │ gzip:   8.00 kB
dist/assets/Trace-DWR1ySRv.js                       26.61 kB │ gzip:   8.98 kB
dist/assets/Menu-DYOYJmCE.js                        31.69 kB │ gzip:  12.41 kB
dist/assets/Page-CGT5cj_p.js                        47.90 kB │ gzip:  16.63 kB
dist/assets/useMultipleSelectionState-6pGVnm_C.js   57.88 kB │ gzip:  17.24 kB
dist/assets/TableView-DN7hKO3I.js                   67.35 kB │ gzip:  20.22 kB
dist/assets/routes-C57baMgP.js                      87.17 kB │ gzip:  26.53 kB
dist/assets/index-dZ6opzuF.js                      328.37 kB │ gzip: 107.65 kB

✓ built in 126ms
328.37 kB dist/assets/index-dZ6opzuF.js
87.17 kB dist/assets/routes-C57baMgP.js
67.35 kB dist/assets/TableView-DN7hKO3I.js
57.88 kB dist/assets/useMultipleSelectionState-6pGVnm_C.js
47.90 kB dist/assets/Page-CGT5cj_p.js
31.69 kB dist/assets/Menu-DYOYJmCE.js
26.61 kB dist/assets/Trace-DWR1ySRv.js
22.39 kB dist/assets/History-Bd61_1DO.js
20.91 kB dist/assets/Text-BotTL2fH.js
15.08 kB dist/assets/Overview-B4MtbTXw.js
14.62 kB dist/assets/Analytics-DeldE_Uq.js
13.76 kB dist/assets/Dialog-SPqi8vOk.js
12.39 kB dist/assets/CommandMenu-Cmn_P_JV.js
11.63 kB dist/assets/Ask-CztGw7oj.js
11.33 kB dist/assets/TestSets-t9BGdm8Y.js
10.45 kB dist/assets/verdict-BEyTr8vs.js
9.70 kB dist/assets/Compare-BR5vaJUX.js
9.65 kB dist/assets/Document-DjAahynu.js
9.00 kB dist/assets/Releases-BMEvwAyv.js
8.45 kB dist/assets/Review--zAmEqE8.js
7.84 kB dist/assets/Refusal-aImI8uHp.js
7.22 kB dist/assets/Questions-CqeWBSm1.js
6.14 kB dist/assets/List-B-5sKHy6.js
5.79 kB dist/assets/model-CxppFsyP.js
5.44 kB dist/assets/Answers-ChcDe48n.js
4.76 kB dist/assets/List-Dzk-tM44.js
4.36 kB dist/assets/Modal-CMW7-fsO.js
2.26 kB dist/assets/gate-8z6p5c9A.js
2.02 kB dist/assets/Release-CoSkUMSK.js
1.69 kB dist/assets/parts-Bg78nfiX.js
1.55 kB dist/assets/model-CXGBPxtV.js
1.08 kB dist/assets/SignIn-DYn0Ga-T.js
0.94 kB dist/assets/marks-BBKuoPzZ.js
0.72 kB dist/assets/NoReport-BTU_mwjk.js
0.67 kB dist/assets/PickMenuList-BssGiC5y.js
0.56 kB dist/assets/number-D6UvPg9C.js
0.54 kB dist/assets/useFormReset-BIhegmcP.js
0.41 kB dist/assets/Section-BiBut1ry.js
0.36 kB dist/assets/useLabel-BsH_LD7b.js
0.23 kB dist/assets/refresh-DdaHJ-qN.js
```

## `! grep -rlE "Halden|fixture-access|fixture-0137|Bereavement|Expense policy|hr-policy-dev" web/dist`

Exit code 0, 0 s

```

```

## `cd web && ../scripts/heavy npx playwright test alone.spec.ts refusal.spec.ts review.spec.ts gate.spec.ts contract.spec.ts narrow.spec.ts`

Exit code 0, 8 s

```

Running 43 tests using 1 worker

  ✓   1 tests/alone.spec.ts:5:1 › gives each run of one release a row of its own kind, with its share and interval (345ms)
  ✓   2 tests/alone.spec.ts:22:1 › answers first: how many are right, and how sure that is (116ms)
  ✓   3 tests/alone.spec.ts:34:1 › counts where the wrong answers went wrong, and lists the ones chosen (236ms)
  ✓   4 tests/alone.spec.ts:56:1 › shows the rest of the failed questions on request, each told apart by its ID (140ms)
  ✓   5 tests/alone.spec.ts:64:1 › keeps a filter it was opened with, including failures with no recorded step (98ms)
  ✓   6 tests/alone.spec.ts:70:1 › claims no score for the stand-in model (104ms)
  ✓   7 tests/alone.spec.ts:80:1 › says a stopped run stopped, and why (97ms)
  ✓   8 tests/contract.spec.ts:14:1 › counts a release's hidden documents and never names them (91ms)
  ✓   9 tests/contract.spec.ts:47:1 › after a later failed check, promotes only without the gate and with a reason (245ms)
  ✓  10 tests/contract.spec.ts:57:1 › shows which model a release needs when it is no longer running (193ms)
  ✓  11 tests/contract.spec.ts:68:3 › says who had read a sealed set before the run: 4 (97ms)
  ✓  12 tests/contract.spec.ts:68:3 › says who had read a sealed set before the run: Not recorded (98ms)
  ✓  13 tests/gate.spec.ts:19:1 › says what each setting means and sends none that were left alone (281ms)
  ✓  14 tests/gate.spec.ts:38:1 › marks what was changed and starts the run with exactly that (365ms)
  ✓  15 tests/gate.spec.ts:69:1 › asks a run of one release only for what it is measured against (257ms)
  ✓  16 tests/gate.spec.ts:77:1 › asks for the size again once a setting changes (226ms)
  ✓  17 tests/gate.spec.ts:87:1 › shows the server's refusal of a setting (219ms)
  ✓  18 tests/gate.spec.ts:94:1 › says what each hard check tried, how often, when, and what a check not run needs (103ms)
  ✓  19 tests/narrow.spec.ts:6:1 › keeps what tells rows apart and what to do next (99ms)
  ✓  20 tests/narrow.spec.ts:14:1 › shows the start of a very long question in the recent list (148ms)
  ✓  21 tests/narrow.spec.ts:24:3 › as a member › keeps the two lines of a long error heading apart (81ms)
  ✓  22 tests/refusal.spec.ts:22:1 › is reached from the report and opens on the suggested line (232ms)
  ✓  23 tests/refusal.spec.ts:34:1 › moves one counted line at a time from the keyboard (172ms)
  ✓  24 tests/refusal.spec.ts:50:1 › follows a drag to the line that place on the axis stands for (151ms)
  ✓  25 tests/refusal.spec.ts:62:1 › opens the trace of a point, and of a question a line would change (129ms)
  ✓  26 tests/refusal.spec.ts:70:1 › starts a new release from the chosen line (229ms)
  ✓  27 tests/refusal.spec.ts:91:1 › takes a typed refusal line as a score, and an empty box as no change (298ms)
  ✓  28 tests/refusal.spec.ts:120:1 › says no line is clearly better when the interval includes no gain (105ms)
  ✓  29 tests/refusal.spec.ts:136:1 › tells the held-out gain apart from the counts, which are over every question (91ms)
  ✓  30 tests/refusal.spec.ts:143:1 › says how many questions it leaves out for this reader (92ms)
  ✓  31 tests/refusal.spec.ts:151:1 › says why a run can't be used, with nothing to try again (86ms)
  ✓  32 tests/refusal.spec.ts:163:3 › with the stand-in model › offers no line to use (96ms)
  ✓  33 tests/refusal.spec.ts:175:3 › as a reviewer › can see the lines and not start a release (91ms)
  ✓  34 tests/review.spec.ts:22:1 › shows the question, the expected answer and the evidence marked in its document (158ms)
  ✓  35 tests/review.spec.ts:36:1 › accepts, skips and goes back from the keyboard, sending what was read (125ms)
  ✓  36 tests/review.spec.ts:60:1 › retires only with a reason, typed without the keys deciding anything (152ms)
  ✓  37 tests/review.spec.ts:92:1 › keeps the reason box when R follows a decision at once (194ms)
  ✓  38 tests/review.spec.ts:114:1 › asks to read again a question that changed, and doesn't count it (142ms)
  ✓  39 tests/review.spec.ts:125:1 › says a failed save failed and stays on the question (115ms)
  ✓  40 tests/review.spec.ts:137:1 › reads on past the first page without a pause (160ms)
  ✓  41 tests/review.spec.ts:146:1 › shows every word of a long question before it can be accepted (90ms)
  ✓  42 tests/review.spec.ts:181:1 › says a quote that isn't in its document isn't there (90ms)
  ✓  43 tests/review.spec.ts:220:3 › as a member › may not read the questions (83ms)

  43 passed (7.7s)
```

## `cd web && ../scripts/heavy npx playwright test work.spec.ts`

Exit code 0, 31 s

```

Running 26 tests using 1 worker

  ✓   1 tests/work.spec.ts:18:1 › opens on what needs doing, most urgent first, and a quiet domain stays quiet (268ms)
  ✓   2 tests/work.spec.ts:34:1 › sends a file only after somebody is named who may read it (238ms)
  ✓   3 tests/work.spec.ts:54:1 › says which file wasn't taken, and why (202ms)
  ✓   4 tests/work.spec.ts:75:1 › rolls back with the reason it was given (154ms)
  ✓   5 tests/work.spec.ts:88:1 › marks the box for a paragraph and the paragraph for a box, and shows what was read wrongly (228ms)
  ✓   6 tests/work.spec.ts:110:1 › says what deleting can't reach, then shows what was removed (2.0s)
  ✓   7 tests/work.spec.ts:125:1 › shows what was live when, and promotes on the gate's word by sending its decision (178ms)
  ✓   8 tests/work.spec.ts:141:1 › promoting without the gate needs a reason, and sends it (219ms)
  ✓   9 tests/work.spec.ts:160:1 › publishes with only the settings that were changed (165ms)
  ✓  10 tests/work.spec.ts:170:1 › keeps the filters in the address and compares two chosen answers (329ms)
  ✓  11 tests/work.spec.ts:188:1 › draws the cut and names the live release's colour when comparing (91ms)
  ✓  12 tests/work.spec.ts:195:1 › shows what two answers read, and how two versions of a document differ (158ms)
  ✓  13 tests/work.spec.ts:211:1 › answers one question with its sample size, and each point leads to the answers (245ms)
  ✓  14 tests/work.spec.ts:226:1 › lists an import's problems and shows a run's cost before it starts (272ms)
  ✓  15 tests/work.spec.ts:246:3 › as a member › offers no action the role doesn't allow (98ms)
  ✓  16 tests/work.spec.ts:257:1 › somebody who only asks starts at the question, with no overview to open (86ms)
  ✓  17 tests/work.spec.ts:281:1 › has no accessibility violations in light, dark or high contrast (9.6s)
  ✓  18 tests/work.spec.ts:309:3 › fits 1920 px without scrolling sideways (5.0s)
  ✓  19 tests/work.spec.ts:309:3 › fits 1024 px without scrolling sideways (5.0s)
  ✓  20 tests/work.spec.ts:309:3 › fits 390 px without scrolling sideways (5.0s)
  ✓  21 tests/work.spec.ts:319:1 › draws a recent period by the hour, and keeps a period that was chosen (147ms)
  ✓  22 tests/work.spec.ts:336:1 › says where the money went by call, and from how many answers (104ms)
  ✓  23 tests/work.spec.ts:343:1 › sets two releases side by side with their samples, and judges neither (97ms)
  ✓  24 tests/work.spec.ts:354:1 › continues a stopped run only after the cost of what is left has been seen (218ms)
  ✓  25 tests/work.spec.ts:368:1 › says why a run can't be continued and offers no way to (183ms)
  ✓  26 tests/work.spec.ts:382:1 › a run the budget no longer covers says why and can't be continued (188ms)

  26 passed (31.3s)
```

## `cd web && ../scripts/heavy npx playwright test app.spec.ts`

Exit code 0, 122 s

```

Running 44 tests using 1 worker

  ✓   1 tests/app.spec.ts:22:3 › signed out › asks to sign in, says why it failed, and returns to the address asked for (273ms)
  ✓   2 tests/app.spec.ts:34:3 › signed out › does not follow a next address to another site (167ms)
  ✓   3 tests/app.spec.ts:44:1 › goes from the reports list to a report, to a question's trace, and back (417ms)
  ✓   4 tests/app.spec.ts:60:1 › answers with sources beside it and leads to the trace (176ms)
  ✓   5 tests/app.spec.ts:70:1 › says when a claim failed a check, under the answer and in the trace (192ms)
  ✓   6 tests/app.spec.ts:85:3 › has its own form for: refuse this (140ms)
  ✓   7 tests/app.spec.ts:85:3 › has its own form for: cut it off (129ms)
  ✓   8 tests/app.spec.ts:85:3 › has its own form for: drop the line (148ms)
  ✓   9 tests/app.spec.ts:85:3 › has its own form for: make it fail (116ms)
  ✓  10 tests/app.spec.ts:85:3 › has its own form for: over the limit (115ms)
  ✓  11 tests/app.spec.ts:92:1 › takes a withdrawn answer and its sources off the page (133ms)
  ✓  12 tests/app.spec.ts:99:1 › refuses a question over the limit before sending it (111ms)
  ✓  13 tests/app.spec.ts:107:1 › says why in a sentence and shows what reranking moved (163ms)
  ✓  14 tests/app.spec.ts:121:1 › marks a chosen passage everywhere and keeps it in the address (240ms)
  ✓  15 tests/app.spec.ts:134:1 › walks the passages with the keyboard, the panel following (152ms)
  ✓  16 tests/app.spec.ts:153:1 › has an address for each part of a trace, and says where the reader is (320ms)
  ✓  17 tests/app.spec.ts:171:1 › draws waiting hollow, and says so when it wasn't recorded (174ms)
  ✓  18 tests/app.spec.ts:182:1 › gives each run the gate's own reason (106ms)
  ✓  19 tests/app.spec.ts:193:3 › with the stand-in model › calls its runs real runs whose answers mean nothing (146ms)
  ✓  20 tests/app.spec.ts:202:3 › with the stand-in model › shows no score from it on the overview (128ms)
  ✓  21 tests/app.spec.ts:215:1 › counts only people's own questions until test questions are asked for (375ms)
  ✓  22 tests/app.spec.ts:241:3 › as a member › says who may see Analytics and leads back, with nothing to try again (122ms)
  ✓  23 tests/app.spec.ts:251:1 › shows on a phone the claim and its passage together (247ms)
  ✓  24 tests/app.spec.ts:266:1 › links a source to its line in the trace (217ms)
  ✓  25 tests/app.spec.ts:275:1 › can be stopped while it waits (145ms)
  ✓  26 tests/app.spec.ts:285:1 › says what a trace is missing and what was removed (168ms)
  ✓  27 tests/app.spec.ts:296:1 › gives a run without a report its own state and a way back (889ms)
  ✓  28 tests/app.spec.ts:303:1 › shows why two releases answered differently on one rank axis (170ms)
  ✓  29 tests/app.spec.ts:313:1 › shows nothing of one domain in another, and forgets it on the way (328ms)
  ✓  30 tests/app.spec.ts:329:1 › finds a real answer from the command menu by keyboard (151ms)
  ✓  31 tests/app.spec.ts:371:3 › app screens have no axe violations in light (18.6s)
  ✓  32 tests/app.spec.ts:371:3 › app screens have no axe violations in dark (18.3s)
  ✓  33 tests/app.spec.ts:371:3 › app screens have no axe violations in high contrast (18.4s)
  ✓  34 tests/app.spec.ts:371:3 › app screens have no axe violations in dark high contrast (18.4s)
  ✓  35 tests/app.spec.ts:404:5 › light › Ask with an answer, and its passage sheet, have no axe violations (490ms)
  ✓  36 tests/app.spec.ts:417:7 › light › signed out › sign-in has no axe violations, before and after a wrong password (390ms)
  ✓  37 tests/app.spec.ts:404:5 › dark high contrast › Ask with an answer, and its passage sheet, have no axe violations (474ms)
  ✓  38 tests/app.spec.ts:417:7 › dark high contrast › signed out › sign-in has no axe violations, before and after a wrong password (373ms)
  ✓  39 tests/app.spec.ts:431:1 › app screens never scroll sideways at any width (37.9s)
  ✓  40 tests/app.spec.ts:443:1 › signs out and forgets (214ms)
  ✓  41 tests/app.spec.ts:451:1 › a number the answer worked out is shown beside its claim, and not as a warning (116ms)
  ✓  42 tests/app.spec.ts:459:1 › an earlier answer opens with its passages beside it, and closes again (239ms)
  ✓  43 tests/app.spec.ts:477:1 › an earlier answer that can't be read says so and leaves the question box (94ms)
  ✓  44 tests/app.spec.ts:483:1 › tells apart passages that carry one document's title (115ms)

  44 passed (2.0m)
```

## `cd web && ../scripts/heavy npx playwright test report.spec.ts`

Exit code 0, 8 s

```

Running 21 tests using 1 worker

  ✓   1 tests/report.spec.ts:23:1 › shows all seven states, each marked as fixture data (570ms)
  ✓   2 tests/report.spec.ts:34:1 › works from the keyboard: move, open, go deeper, come back (281ms)
  ✓   3 tests/report.spec.ts:56:1 › drills from a row to one question and keeps the path back (407ms)
  ✓   4 tests/report.spec.ts:85:1 › restores every selection from the address (749ms)
  ✓   5 tests/report.spec.ts:98:1 › replays earlier looks from the slider (174ms)
  ✓   6 tests/report.spec.ts:112:1 › turns the plot into a table with one key (928ms)
  ✓   7 tests/report.spec.ts:123:1 › runs commands and switches appearance (391ms)
  ✓   8 tests/report.spec.ts:138:1 › offers no dead links, and says why promotion is unavailable (219ms)
  ✓   9 tests/report.spec.ts:152:1 › explains an unknown report and leads somewhere real (164ms)
  ✓  10 tests/report.spec.ts:159:1 › says what to do when the report can't be read (74ms)
  ✓  11 tests/report.spec.ts:166:1 › prints with the fixture mark and without the frame (149ms)
  ✓  12 tests/report.spec.ts:174:1 › opens each part of the changed-answers bar (273ms)
  ✓  13 tests/report.spec.ts:184:1 › shows one history chart, chosen by series (199ms)
  ✓  14 tests/report.spec.ts:195:1 › opens a group named in the verdict, and calls releases by number (233ms)
  ✓  15 tests/report.spec.ts:203:1 › keeps both releases' shares when the panel is docked and in print (181ms)
  ✓  16 tests/report.spec.ts:212:1 › does not call an uncalibrated judge's marks fixed, broken or right (264ms)
  ✓  17 tests/report.spec.ts:223:1 › shows both releases at each stage (134ms)
  ✓  18 tests/report.spec.ts:232:1 › opens Export on a press made before its menu has loaded (223ms)
  ✓  19 tests/report.spec.ts:249:1 › leaves interaction hints out of print (144ms)
  ✓  20 tests/report.spec.ts:256:1 › keeps the wordmark's weight and width in the built styles (132ms)
  ✓  21 tests/report.spec.ts:263:1 › calls every measure by its name in the contract, with its cut-off and which way is better (126ms)

  21 passed (6.7s)
```

## `cd web && ../scripts/heavy npx playwright test edge.spec.ts`

Exit code 0, 1 s

```

Running 4 tests using 1 worker

  ✓  1 tests/edge.spec.ts:24:3 › holds a 60-character group name at 1440 (130ms)
  ✓  2 tests/edge.spec.ts:24:3 › holds a 60-character group name at 390 (142ms)
  ✓  3 tests/edge.spec.ts:34:1 › copes with one row, thirty rows and none (247ms)
  ✓  4 tests/edge.spec.ts:60:1 › draws an interval as wide as the scale and a change of exactly zero (117ms)

  4 passed (1.3s)
```

## `cd web && ../scripts/heavy npx playwright test axe.spec.ts`

Exit code 0, 21 s

```

Running 5 tests using 1 worker

  ✓  1 tests/axe.spec.ts:36:3 › has no axe violations in light (4.4s)
  ✓  2 tests/axe.spec.ts:36:3 › has no axe violations in dark (4.7s)
  ✓  3 tests/axe.spec.ts:36:3 › has no axe violations in high contrast (4.7s)
  ✓  4 tests/axe.spec.ts:36:3 › has no axe violations in dark high contrast (4.6s)
  ✓  5 tests/axe.spec.ts:45:1 › has no axe violations on a phone, with the sheet and command menu (1.4s)

  5 passed (20.5s)
```

## `cd web && ../scripts/heavy npx playwright test overview.spec.ts`

Exit code 0, 3 s

```

Running 7 tests using 1 worker

  ✓  1 tests/overview.spec.ts:29:1 › sets each figure against the week before and links it to what it counts (170ms)
  ✓  2 tests/overview.spec.ts:55:1 › says how right the release is from the newest finished run, and opens it (148ms)
  ✓  3 tests/overview.spec.ts:63:1 › reads Not measured when no run has finished, and says how to measure (149ms)
  ✓  4 tests/overview.spec.ts:71:1 › says a figure couldn't be read instead of showing none (148ms)
  ✓  5 tests/overview.spec.ts:77:1 › gives each of many domains one row, the most urgent first, and opens one in full (229ms)
  ✓  6 tests/overview.spec.ts:93:1 › reads Not measured when the newest run records no score (151ms)
  ✓  7 tests/overview.spec.ts:105:1 › opens a week's figure on the same answers it was counted from (270ms)

  7 passed (2.0s)
```

## `cd web && ../scripts/heavy npx playwright test roles.spec.ts`

Exit code 0, 71 s

```

Running 4 tests using 1 worker

  ✓  1 tests/roles.spec.ts:58:5 › as domain_owner › every link on every screen opens (30.0s)
  ✓  2 tests/roles.spec.ts:58:5 › as reviewer › every link on every screen opens (30.1s)
  ✓  3 tests/roles.spec.ts:58:5 › as member › every link on every screen opens (9.5s)
  ✓  4 tests/roles.spec.ts:71:3 › what a role may not do is not offered › a reviewer is offered no download, upload or release action (196ms)

  4 passed (1.2m)
```
