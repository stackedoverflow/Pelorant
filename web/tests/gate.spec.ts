// Starting a run with the gate's settings, and hard checks that say what was tried.
import type { Page } from "@playwright/test";
import { expect, test } from "./served";

function starts(page: Page) {
  const sent: { path: string; body: unknown }[] = [];
  page.on("request", (r) => {
    const path = new URL(r.url()).pathname.split("/domain-hr/")[1] ?? "";
    if (r.method() === "POST" && path.startsWith("runs")) sent.push({ path, body: r.postDataJSON() });
  });
  return sent;
}

async function choose(page: Page, button: RegExp, item: string) {
  await page.getByRole("button", { name: button }).click();
  await page.getByRole("menuitem", { name: item, exact: true }).click();
}

test("says what each setting means and sends none that were left alone", async ({ page }) => {
  const sent = starts(page);
  await page.goto("/d/hr/tests");
  const gate = page.getByRole("group", { name: "What the gate will ask" });
  await expect(gate).toContainText("the whole 95% interval for the change in right answers is above zero");
  await expect(gate).toContainText("may cost $0.0020 on average");
  await expect(gate).not.toContainText("Changed from");
  // A run names its set by kind, which is all the real server takes.
  await choose(page, /Test set:/, "HR tuning questions");
  await page.getByRole("button", { name: "See its size and cost" }).click();
  await page.getByRole("button", { name: "Start the run" }).click();
  await expect.poll(() => sent.length).toBe(2);
  const body = { kind: "comparison", candidate: "rel-13", test_set: "dev" };
  expect(sent).toEqual([
    { path: "runs/estimate", body },
    { path: "runs", body },
  ]);
});

test("marks what was changed and starts the run with exactly that", async ({ page }) => {
  const sent = starts(page);
  await page.goto("/d/hr/tests");
  await choose(page, /Test set:/, "HR tuning questions");
  const gate = page.getByRole("group", { name: "What the gate will ask" });
  await gate.getByRole("combobox", { name: "The new release must be" }).selectOption("no_worse");
  await gate.getByRole("spinbutton", { name: "Margin, points", exact: true }).fill("2.5");
  await gate.getByRole("spinbutton", { name: "Cost limit per answer, dollars" }).fill("0");
  await gate.getByRole("spinbutton", { name: "Unanswerable margin, points" }).fill("1");
  await expect(gate).toContainText("can't have fallen by more than 2.5 points");
  await expect(gate).toContainText("Changed from Better");
  await expect(gate).toContainText("Changed from 5 points");
  await expect(gate).toContainText("so the cost check will not run.");
  await expect(gate.locator("[data-changed]")).toHaveCount(4);
  // The marker of a change must not push its row out of line with the unchanged ones.
  const left = async (name: string) =>
    (await gate.getByRole("spinbutton", { name, exact: true }).boundingBox())?.x;
  expect(await left("Margin, points")).toBe(await left("Time budget, seconds"));
  await expect(page.locator("main")).toContainText("one organisation's text never reaches another");

  await page.getByRole("button", { name: "See its size and cost" }).click();
  await page.getByRole("button", { name: "Start the run" }).click();
  await expect.poll(() => sent.length).toBe(2);
  expect(sent[1]?.body).toEqual({
    kind: "comparison",
    candidate: "rel-13",
    test_set: "dev",
    gate: {
      mode: "no_worse",
      margin_bp: 250,
      cost_budget_nano_per_answer: 0,
      critical_groups: [{ group: "unanswerable", margin_bp: 100 }],
    },
  });
});

test("asks a run of one release only for what it is measured against", async ({ page }) => {
  await page.goto("/d/hr/tests");
  await choose(page, /Kind of run:/, "the live release alone");
  const gate = page.getByRole("group", { name: "What the run is measured against" });
  await expect(gate.getByRole("spinbutton")).toHaveCount(2);
  await expect(gate.getByRole("combobox")).toHaveCount(0);
});

test("asks for the size again once a setting changes", async ({ page }) => {
  await page.goto("/d/hr/tests");
  const start = page.getByRole("button", { name: "Start the run" });
  await page.getByRole("button", { name: "See its size and cost" }).click();
  await expect(start).toBeVisible();
  await page.getByRole("spinbutton", { name: "Fewest units" }).fill("200");
  await expect(start).toHaveCount(0);
  await expect(page.getByRole("button", { name: "See its size and cost" })).toBeVisible();
});

test("shows the server's refusal of a setting", async ({ page }) => {
  await page.goto("/d/hr/tests");
  await page.getByRole("spinbutton", { name: "Fewest units" }).fill("20");
  await page.getByRole("button", { name: "See its size and cost" }).click();
  await expect(page.getByRole("alert")).toHaveText("The fewest units can't be under 100.");
});

test("says what each hard check tried, how often, when, and what a check not run needs", async ({ page }) => {
  await page.goto("/d/hr/reports/alone");
  const checks = page.locator("#checks");
  const row = (name: string) => checks.getByRole("row", { name: new RegExp(name) });
  await expect(row("Kept apart from other organisations")).toContainText("2,360 attempts in the suite");
  await expect(row("Kept apart from other organisations")).toContainText("2,600");
  await expect(row("Deleted content stays gone")).toContainText("Not run");
  await expect(row("Deleted content stays gone")).toContainText("record-safety");
  await expect(row("Cost limit")).toContainText("Passed");
  await expect(checks).toContainText("This run ran from 25 Dec 2026, 05:22 UTC to 25 Dec 2026, 05:26 UTC.");
  await expect(page.locator("#measured")).toContainText("Settings not built inNone");
});
