// The report for a run of one release, and its row in the list. The examples are in
// web/fixtures/api/alone.ts: 240 questions, 72 of them wrong.
import { expect, test } from "./served";

test("gives each run of one release a row of its own kind, with its share and interval", async ({ page }) => {
  await page.goto("/d/hr/reports");
  const alone = page.getByRole("table", { name: "Releases tested alone" });
  const first = alone.getByRole("row").nth(1);
  await expect(first.getByRole("link")).toHaveText("Release 13 tested alone");
  await expect(first).toContainText("70.0%");
  await expect(first).toContainText("64.2% to 75.8%");
  await expect(page.locator("main")).not.toContainText("Release ? against");
  const compared = page.locator("table.runs:not(.alone-runs)");
  await expect(compared.getByRole("row").nth(1)).toContainText("against");
  await expect(compared).not.toContainText("tested alone");
  await expect(alone.getByRole("row").nth(2)).toContainText("Stand-in model");
  await expect(alone.getByRole("row").nth(2)).toContainText("Not measured");
  await expect(alone.getByRole("row").nth(2)).not.toContainText("%");
  await expect(alone.getByRole("row").nth(3)).toContainText("The run stopped at 30 of up to 240 units.");
});

test("answers first: how many are right, and how sure that is", async ({ page }) => {
  await page.goto("/d/hr/reports/alone");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "60.9% answered right. 81.3% rightly declined.",
  );
  const answer = page.locator(".alone-answer");
  await expect(answer).toContainText(
    "Release 13 was asked 240 tuning questions. It answered 81 of 133 right, and declined 87 of the 107 it should decline.",
  );
  await expect(answer).toContainText("Together, 70.0% are right.");
  await expect(answer).toContainText("declining every question would get 44.6% right.");
  await expect(answer).toContainText("64.2% to 75.8%");
  await expect(answer).toContainText("People have accepted 25.0% of these questions");
  await expect(page.locator("main")).not.toContainText(/against (release )?\d\d/);
  await expect(page.locator("#weak tbody tr").first()).toContainText("Lookup");
  await expect(page.locator("#weak tbody tr").nth(3)).toContainText("Too few to judge");
});

test("counts where the wrong answers went wrong, and lists the ones chosen", async ({ page }) => {
  await page.goto("/d/hr/reports/alone");
  const step = (name: RegExp) => page.locator("#where").getByRole("radio", { name });
  await expect(step(/^Dropped by reranking/)).toContainText("11");
  await expect(page.locator("#failed")).toContainText("72 questions.");
  await expect(page.locator("#failed tbody tr")).toHaveCount(25);

  await step(/^Dropped by reranking/).click();
  await expect(page).toHaveURL(/\?lost=reranking$/);
  await expect(page.locator("#failed tbody tr")).toHaveCount(11);
  await expect(page.locator("#failed tbody tr").first().getByRole("link")).toHaveAttribute(
    "href",
    "/d/hr/traces/t-degraded",
  );

  await page.locator("#weak").getByRole("button", { name: "Numbers" }).click();
  await expect(page).toHaveURL(/\?row=numeric$/);
  await expect(page.locator("#failed")).toContainText("10 questions in Numbers.");
  await page.getByRole("button", { name: "Show all 72" }).click();
  await expect(page).not.toHaveURL(/\?/);
});

test("shows the rest of the failed questions on request, each told apart by its ID", async ({ page }) => {
  await page.goto("/d/hr/reports/alone");
  await page.getByRole("button", { name: "Show 47 more of 47" }).click();
  await expect(page.locator("#failed tbody tr")).toHaveCount(72);
  const ids = await page.locator("#failed tbody .path-name").allTextContents();
  expect(new Set(ids).size).toBe(72);
});

test("keeps a filter it was opened with, including failures with no recorded step", async ({ page }) => {
  await page.goto("/d/hr/reports/alone?lost=unrecorded");
  await expect(page.locator("#failed tbody tr")).toHaveCount(1);
  await expect(page.locator("#failed tbody tr")).toContainText("Couldn't be read. A person should check it.");
});

test("claims no score for the stand-in model", async ({ page }) => {
  await page.goto("/d/hr/reports/alone-standin");
  await expect(page.locator(".alone-answer")).toContainText("was asked 240 tuning questions.");
  await expect(page.locator(".alone-answer")).not.toContainText("168");
  await expect(page.locator(".alone-answer .share")).toHaveCount(0);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Not tested with a real model yet.");
  await expect(page.locator(".alone-answer")).toContainText("The run is real, but the answers mean nothing");
  await expect(page.locator(".alone-answer")).not.toContainText("95% confidence");
});

test("says a stopped run stopped, and why", async ({ page }) => {
  await page.goto("/d/hr/reports/alone-stopped");
  await expect(page.locator(".alone-answer")).toContainText("The run stopped early. Priya Shah stopped it.");
  await expect(page.locator(".alone-answer")).toContainText("has been asked 30 tuning questions");
});

test("tells the two refusal mistakes apart without reading the expected words", async ({ page }) => {
  await page.goto("/d/hr/reports/alone");
  const step = (name: RegExp) => page.locator("#where").getByRole("radio", { name });
  await expect(step(/^Answered what it should have declined/)).toContainText("15");
  await expect(step(/^Declined with the evidence in hand/)).toContainText("3");
  await step(/^Answered what it should have declined/).click();
  await expect(page.locator("#failed tbody")).toContainText("refusal (the documents don't say)");
});

test("shows a difference in signed points, off the line from none to all", async ({ page }) => {
  await page.goto("/d/hr/reports/alone");
  const row = page.locator("#stages tbody tr").filter({ hasText: "What reranking added (nDCG)" });
  await expect(row).toContainText("+16.1 points");
  await expect(row).toContainText("+11.3 to +21.0");
  await expect(row).not.toContainText("%");
  await expect(row.locator(".whisker")).toHaveCount(0);
});

test("ends every value at the same place, measured or not", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/d/hr/reports/alone");
  const values = page.locator("#stages tbody td.figures strong");
  await expect(values.filter({ hasText: "Not measured" }).first()).toBeVisible();
  const ends = await values.evaluateAll((all) => all.map((v) => Math.round(v.getBoundingClientRect().right)));
  expect(new Set(ends).size).toBe(1);
  await expect(page.locator("#measured")).toContainText("Unanswerable, margin 5 points");
});

test("says whether a failed question was answered or declined", async ({ page }) => {
  await page.goto("/d/hr/reports/alone");
  const step = (name: RegExp) => page.locator("#where").getByRole("radio", { name });
  await step(/^Answered what it should have declined/).click();
  await expect(page.locator("#failed tbody tr")).toHaveCount(15);
  await expect(page.locator("#failed tbody tr").filter({ hasText: "Gave an answer" })).toHaveCount(15);
  await step(/^Dropped by reranking/).click();
  await expect(page.locator("#failed tbody tr").filter({ hasText: "Declined to answer" })).toHaveCount(11);
});

test("opens the overview from a domain's own address, not an empty page", async ({ page }) => {
  await page.goto("/d/hr");
  await expect(page).toHaveURL(/\/\?domain=hr$/);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
});
