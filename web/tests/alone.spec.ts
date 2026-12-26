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
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("70.0% of answers are right.");
  const answer = page.locator(".alone-answer");
  await expect(answer).toContainText("Release 13 was asked 240 tuning questions and got 168 right.");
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
