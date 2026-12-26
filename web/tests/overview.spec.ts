// The overview: each figure with its sample, the week before and the way to what it was counted
// from. Examples only; the figures are made up in web/fixtures.
import { readFileSync } from "node:fs";
import type { Page } from "@playwright/test";
import type { DomainOverview } from "../../contracts/api";
import * as work from "../fixtures/api/work.ts";
import { expect, test } from "./served";

/** The week before is slower, dearer and answers less, so every change has a direction. */
async function twoWeeks(page: Page) {
  await page.route(/\/analytics\?/, async (route) => {
    const url = new URL(route.request().url());
    const metric = url.searchParams.get("metric") ?? "";
    const before = Date.parse(url.searchParams.get("to") ?? "") < Date.now() - 86_400_000;
    const body = work.analytics(metric, false);
    const values: Record<string, Record<string, number>> = {
      "time.total": before ? { p50: 900, p95: 2000 } : { p50: 640, p95: 2000 },
      "cost.answer": before ? { sum: 9_000_000 } : { sum: 12_000_000 },
      "outcome.answered": before ? { share: 0.8 } : { share: 0.87 },
      "outcome.refused": before ? { share: 0.2 } : { share: 0.13 },
    };
    const total = body.total.map((r) => ({ ...r, values: values[metric] ?? r.values }));
    await route.fulfill({ json: { ...body, total } });
  });
}

const hr = (page: Page) => page.locator(".domain").first();

test("sets each figure against the week before and links it to what it counts", async ({ page }) => {
  await twoWeeks(page);
  await page.goto("/");
  const domain = hr(page);
  await expect(domain).toContainText("640 ms");
  await expect(domain).toContainText("900 ms the week before, 260 ms faster");
  await expect(domain).toContainText("no change");
  await expect(domain).toContainText("$0.012");
  await expect(domain).toContainText("more");
  await expect(domain).toContainText("80.0% the week before, 7.0 points more");
  await expect(domain.getByRole("link", { name: "640 ms" })).toHaveAttribute(
    "href",
    /\/d\/hr\/analytics\?m=time\.total&days=(%22)?7(%22)?&kind=live$/,
  );
  const answered = new URL(
    (await domain.getByRole("link", { name: "87.0%" }).getAttribute("href")) as string,
    "http://x",
  );
  expect(answered.pathname).toBe("/d/hr/answers");
  expect(answered.searchParams.get("outcome")).toBe("answered");
  expect(answered.searchParams.get("kind")).toBe("live");
  const span =
    Date.parse(answered.searchParams.get("to") ?? "") - Date.parse(answered.searchParams.get("from") ?? "");
  expect(span).toBe(7 * 86_400_000);
});

test("says how right the release is from the newest finished run, and opens it", async ({ page }) => {
  await page.goto("/");
  const right = hr(page).locator(".ledger > div").first();
  await expect(right).toContainText(/\d+\.\d% right/);
  await expect(right).toContainText("test questions");
  await expect(right.getByRole("link", { name: /% right/ })).toHaveAttribute("href", /\/d\/hr\/reports\/\w+/);
});

test("reads Not measured when no run has finished, and says how to measure", async ({ page }) => {
  await page.route(/\/domains\/domain-hr\/runs$/, (route) => route.fulfill({ json: [] }));
  await page.goto("/");
  const right = hr(page).locator(".ledger > div").first();
  await expect(right).toContainText("Not measured");
  await expect(right.getByRole("link", { name: "Run a test" })).toHaveAttribute("href", "/d/hr/tests");
});

test("says a figure couldn't be read instead of showing none", async ({ page }) => {
  await page.route(/metric=cost\.answer/, (route) => route.fulfill({ status: 500, json: {} }));
  await page.goto("/");
  await expect(hr(page)).toContainText("Couldn't be read");
});

test("gives each of many domains one row, the most urgent first, and opens one in full", async ({ page }) => {
  const many: DomainOverview[] = Array.from({ length: 20 }, (_, i) => ({
    ...(work.overview()[i === 0 ? 0 : 1] as DomainOverview),
    ...(i > 0 && { domain_id: "domain-safety", slug: "safety", name: `Domain ${i}` }),
  }));
  await page.route(/\/overview$/, (route) => route.fulfill({ json: many }));
  await page.goto("/");
  await expect(page.locator(".register tbody tr")).toHaveCount(20);
  await expect(page.locator(".register tbody tr").first()).toContainText("HR policy");
  await page.getByRole("link", { name: "4 more" }).click();
  await expect(page).toHaveURL(/\/\?domain=hr$/);
  await expect(page.locator(".ledger")).toHaveCount(1);
  await page.getByRole("link", { name: "All 20 domains" }).click();
  await expect(page.locator(".register tbody tr")).toHaveCount(20);
});

test("reads Not measured when the newest run records no score", async ({ page }) => {
  await page.route(/\/domains\/domain-hr\/runs\/\w+$/, async (route) => {
    const file = new URL("../fixtures/report/ready.json", import.meta.url);
    const report = JSON.parse(readFileSync(file, "utf8"));
    await route.fulfill({ json: { ...report, rows: [] } });
  });
  await page.goto("/");
  const right = hr(page).locator(".ledger > div").first();
  await expect(right).toContainText("The newest run records no score.");
  await expect(right).not.toContainText("% right");
});

test("opens a week's figure on the same answers it was counted from", async ({ page }) => {
  await page.goto("/");
  const asked = page.waitForRequest(/\/analytics\?metric=cost\.answer&by=day&from=[^&]+&kind=live$/);
  await hr(page).locator(".ledger").getByRole("link", { name: /\$/ }).first().click();
  await asked;
  await expect(page.getByRole("button", { name: /real questions only/ })).toBeVisible();
});
