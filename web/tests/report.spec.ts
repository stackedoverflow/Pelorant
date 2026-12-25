import { expect, type Page, test } from "@playwright/test";

const TITLES = {
  ready: "Ready to promote",
  rejected: "Rejected",
  rolled_back: "Rolled back",
  inconclusive: "Inconclusive",
  running: "Still running",
  not_calibrated: "Inconclusive",
  stopped: "Stopped early",
};

const row = (page: Page, key: string) => page.locator(`[data-row="${key}"]`);
const panel = (page: Page) => page.getByRole("complementary", { name: "Questions behind the row" });

async function open(page: Page, path: string) {
  await page.goto(path);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
}

test("shows all seven states, each marked as fixture data", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(String(error)));
  for (const [state, title] of Object.entries(TITLES)) {
    await open(page, `/reports/${state}`);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(title);
    await expect(page.getByRole("button", { name: "Fixture data" })).toBeVisible();
  }
  expect(errors).toEqual([]);
});

test("works from the keyboard: move, open, go deeper, come back", async ({ page }) => {
  await open(page, "/reports/rejected");
  await row(page, "all").focus();
  await page.keyboard.press("ArrowDown");
  await expect(row(page, "unanswerable")).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/row=unanswerable/);
  await expect(panel(page).getByRole("heading", { level: 2 })).toBeFocused();

  const first = panel(page).getByRole("option").first();
  await first.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/q=fixture-/);
  await expect(panel(page).getByText("Where the candidate lost it")).toBeVisible();

  await page.keyboard.press("Escape");
  await expect(page).not.toHaveURL(/q=/);
  await page.keyboard.press("Escape");
  await expect(page).not.toHaveURL(/row=/);
  await expect(row(page, "unanswerable")).toBeFocused();
});

test("drills from a row to one question and keeps the path back", async ({ page }) => {
  await open(page, "/reports/rejected");
  await row(page, "unanswerable").click();
  await expect(row(page, "unanswerable")).toHaveAttribute("data-current", "true");
  await expect(panel(page).getByText(/The record lists 30 of the 133 compared questions/)).toBeVisible();
  // Newly broken questions come first.
  await expect(panel(page).getByRole("option").first()).toContainText("Refusal check got it wrong");
  await panel(page).getByRole("option").first().click();
  await expect(panel(page).getByText("Expected", { exact: true })).toBeVisible();
  await expect(panel(page).getByText(/fixture-\d+-candidate/)).toBeVisible();
  await expect(panel(page).getByRole("link")).toHaveCount(0);
  await panel(page).getByRole("button", { name: "Next question" }).click();
  await expect(panel(page).getByText("2 of 30")).toBeVisible();
  await panel(page)
    .getByRole("navigation", { name: "Path" })
    .getByRole("button", { name: "Unanswerable" })
    .click();
  await panel(page)
    .getByRole("radio", { name: /Refusal check/ })
    .click();
  await expect(page).toHaveURL(/lost=refusal/);
});

test("restores every selection from the address", async ({ page }) => {
  await open(page, "/reports/rejected?row=unanswerable&q=fixture-0137");
  await expect(panel(page).getByRole("heading", { level: 3 }).first()).toContainText("moving house");
  await open(page, "/reports/inconclusive?look=2");
  await expect(page.getByRole("status")).toContainText("look 2 of 12, at 200 units");
  await page.getByRole("button", { name: "Back to the final look" }).click();
  await expect(page).not.toHaveURL(/look=/);
  await open(page, "/reports/ready?view=table");
  await expect(page.getByRole("grid", { name: "Change by group" })).toBeVisible();
  await page.goto("/reports/ready?look=abc&row=nothing");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Ready to promote");
});

test("replays earlier looks from the slider", async ({ page }) => {
  await open(page, "/reports/ready");
  const slider = page.getByRole("slider");
  await slider.focus();
  await page.keyboard.press("ArrowLeft");
  await page.keyboard.press("ArrowLeft");
  await expect(page).toHaveURL(/look=4/);
  await expect(row(page, "unanswerable")).toHaveAttribute("aria-label", /95% interval/);
  await expect(row(page, "lookup")).toContainText("Recorded at the end only");
  await page.keyboard.press("End");
  await expect(page).not.toHaveURL(/look=/);
});

test("turns the plot into a table with one key", async ({ page }) => {
  await open(page, "/reports/ready");
  await page.keyboard.press("t");
  await expect(page).toHaveURL(/view=table/);
  const table = page.getByRole("grid", { name: "Change by group", exact: true });
  await expect(table.getByRole("row")).toHaveCount(11);
  await expect(table.getByRole("row", { name: /Conflicting sources/ })).toContainText("Too few");
  await page.keyboard.press("t");
  await expect(table).toBeHidden();
});

test("runs commands and switches appearance", async ({ page }) => {
  await open(page, "/reports/ready");
  await page.keyboard.press("ControlOrMeta+k");
  await page.getByRole("searchbox", { name: "Find a command" }).fill("fixture: rolled");
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/rolled_back/);
  await page.getByRole("button", { name: "Theme" }).click();
  await page.getByRole("menuitem", { name: "Dark" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.getByRole("button", { name: "Theme" }).click();
  await page.getByRole("menuitem", { name: "High contrast" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-contrast", "more");
});

test("offers no dead links, and says why promotion is unavailable", async ({ page, request }) => {
  await open(page, "/reports/ready");
  for (const link of await page.getByRole("link").all()) {
    expect((await request.get((await link.getAttribute("href")) ?? "")).ok()).toBe(true);
  }
  const promote = page.getByRole("button", { name: "Promote v13" });
  await expect(promote).toHaveAttribute("aria-disabled", "true");
  await expect(promote).toHaveAccessibleDescription(/server that doesn't exist yet/);
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export" }).click();
  await page.getByRole("menuitem", { name: /JSON/ }).click();
  expect((await download).suggestedFilename()).toBe("release-report-fixture-ready.json");
});

test("explains an unknown report and leads somewhere real", async ({ page }) => {
  await page.goto("/reports/nope");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("There is no report with that name.");
  await page.getByRole("link", { name: "Rejected" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Rejected");
});

test("says what to do when the report can't be read", async ({ page }) => {
  await page.route(/\/ready[^/]*\.json$/, (route) => route.fulfill({ status: 500, body: "" }));
  await page.goto("/reports/ready");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("The report could not be read.");
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
});

test("prints with the fixture mark and without the frame", async ({ page }) => {
  await open(page, "/reports/ready");
  await page.emulateMedia({ media: "print" });
  await expect(page.getByText("Fixture data. Not a measured result.")).toBeVisible();
  await expect(page.getByRole("banner")).toBeHidden();
  await expect(page.getByRole("button", { name: "Export" })).toBeHidden();
});
