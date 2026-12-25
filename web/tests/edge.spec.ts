import { readFileSync } from "node:fs";
import type { Page } from "@playwright/test";
import type { Report, Row } from "../src/lib/types";
import { expect, test } from "./served";

// The fixtures are never edited: each case changes the file on its way to the page.
async function serve(page: Page, change: (report: Report) => void) {
  await page.route(/\/ready(?!-questions)[^/]*\.json$/, async (route) => {
    const name = new URL(route.request().url()).pathname.split("/").pop() as string;
    const report = JSON.parse(readFileSync(`fixtures/report/${name}`, "utf8")) as Report;
    change(report);
    await route.fulfill({ json: report });
  });
  await page.goto("/reports/ready");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
}

const overflow = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
const lookup = (report: Report) => report.rows.find((r) => r.group === "lookup") as Row;
const LONG = "Questions about leave entitlement for seasonal depot workers";

for (const width of [1440, 390]) {
  test(`holds a ${LONG.length}-character group name at ${width}`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await serve(page, (r) => {
      lookup(r).label = LONG;
    });
    await expect(page.locator('[data-row="lookup"]')).toContainText(LONG);
    expect(await overflow(page)).toBe(0);
  });
}

test("copes with one row, thirty rows and none", async ({ page }) => {
  await serve(page, (r) => {
    r.rows = r.rows.slice(0, 1);
    r.decision = null;
  });
  await expect(page.locator("[data-row]")).toHaveCount(2); // the one report row and speed
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Not measured");

  await page.unrouteAll();
  await serve(page, (r) => {
    const base = lookup(r);
    r.rows.push(
      ...Array.from({ length: 21 }, (_, i) => ({ ...base, group: `extra_${i}`, label: `Extra ${i}` })),
    );
  });
  await expect(page.locator("[data-row]")).toHaveCount(31); // thirty report rows and the speed row

  await page.unrouteAll();
  await serve(page, (r) => {
    r.rows = [];
    r.on_time = null;
    r.decision = null;
  });
  await expect(page.getByText("This run has no results by group yet.")).toBeVisible();
});

test("draws an interval as wide as the scale and a change of exactly zero", async ({ page }) => {
  await serve(page, (r) => {
    Object.assign(lookup(r), { lower: -1, upper: 1, change: 0 });
  });
  const row = page.locator('[data-row="lookup"]');
  await expect(row).toHaveAttribute("aria-label", /change 0\.0 points, 95% interval −100\.0 to \+100\.0/);
  expect(await overflow(page)).toBe(0);
});
