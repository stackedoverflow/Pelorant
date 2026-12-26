import { readFileSync } from "node:fs";
import type { Page } from "@playwright/test";
import { expect, test } from "./served";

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
  await expect(panel(page).getByText("Where release 13 lost it")).toBeVisible();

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
  await expect(
    panel(page).getByText(
      /The record lists \d+ of the 133 compared questions, including every newly broken one/,
    ),
  ).toBeVisible();
  // Newly broken questions come first.
  await expect(panel(page).getByRole("option").first()).toContainText(
    "Answered what it should have declined",
  );
  await panel(page).getByRole("option").first().click();
  await expect(panel(page).getByText("Expected", { exact: true })).toBeVisible();
  await expect(panel(page).getByText(/fixture-\d+-candidate/)).toBeVisible();
  await expect(panel(page).getByRole("link")).toHaveCount(0);
  await panel(page).getByRole("button", { name: "Next question" }).click();
  await expect(panel(page).getByText(/^2 of \d+$/)).toBeVisible();
  await panel(page)
    .getByRole("navigation", { name: "Path" })
    .getByRole("button", { name: "Unanswerable" })
    .click();
  await panel(page)
    .getByRole("radio", { name: /should have declined/ })
    .click();
  await expect(page).toHaveURL(/lost=answered/);
});

test("restores every selection from the address", async ({ page }) => {
  await open(page, "/reports/rejected?row=unanswerable&q=fixture-0137");
  await expect(panel(page).getByRole("heading", { level: 3 }).first()).toContainText("moving house");
  await open(page, "/reports/inconclusive?look=2");
  await expect(page.getByRole("status")).toContainText("Look 2 of 12, at 200 units");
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
  await expect(row(page, "lookup")).toHaveAttribute("data-absent", "true");
  await expect(page.getByRole("status")).toContainText("Dimmed rows were only recorded at the end");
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
  const promote = page.getByRole("button", { name: "Promote release 13" });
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

test("opens each part of the changed-answers bar", async ({ page }) => {
  await open(page, "/reports/rejected");
  await expect(page.getByText("Release 13 fixed 62 and newly broke 24, of 500 compared.")).toBeVisible();
  await page.getByRole("button", { name: /24 Newly broken/ }).click();
  await expect(page).toHaveURL(/change=introduced/);
  await expect(panel(page).getByRole("option")).toHaveCount(24);
  await panel(page).getByRole("button", { name: "Show all" }).click();
  await expect(page).not.toHaveURL(/change=/);
});

test("shows one history chart, chosen by series", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await open(page, "/reports/rejected");
  const chart = page.locator("[data-panel]");
  // The series that decided the rejection comes first.
  await expect(chart).toHaveAttribute("data-panel", "unanswerable");
  await expect(chart).toContainText("Alarm fired, 500 units");
  await page.getByRole("radio", { name: /^Answered within/ }).click();
  await expect(chart).toHaveAttribute("data-panel", "latency");
});

test("opens a group named in the verdict, and calls releases by number", async ({ page }) => {
  await open(page, "/reports/rejected");
  await expect(page.getByRole("heading", { name: "What would change it" })).toBeVisible();
  await expect(page.locator("main")).not.toContainText(/candidate release|\bv13\b/i);
  await page.getByRole("button", { name: "Unanswerable" }).first().click();
  await expect(page).toHaveURL(/row=unanswerable/);
});

test("keeps both releases' shares when the panel is docked and in print", async ({ page }) => {
  await open(page, "/reports/rejected?row=unanswerable");
  await expect(panel(page)).toBeVisible();
  await expect(row(page, "lookup").getByText("62.6%")).toBeVisible();
  await expect(row(page, "lookup").getByText("82.1%")).toBeVisible();
  await page.emulateMedia({ media: "print" });
  await expect(row(page, "lookup").getByText("62.6%")).toBeVisible();
});

test("does not call an uncalibrated judge's marks fixed, broken or right", async ({ page }) => {
  await open(page, "/reports/not_calibrated");
  await expect(page.locator("#answers")).toContainText("An uncalibrated judge marked 98 up and 35 down");
  await expect(page.locator("#answers")).not.toContainText(/fixed|newly broke/i);
  await expect(page.locator("#stages")).toContainText("An uncalibrated judge's marks");
  await page.getByRole("button", { name: /35 Marked down/ }).click();
  await panel(page).getByRole("option").first().click();
  await expect(panel(page)).toContainText("Marked wrong");
  await expect(panel(page)).not.toContainText(/✓|✕|lost it|newly broken/i);
});

test("shows both releases at each stage", async ({ page }) => {
  await open(page, "/reports/ready");
  const stage = page.getByRole("row", { name: /Evidence in the prompt/ });
  await expect(stage).toContainText("86.0%");
  await expect(stage).toContainText("93.0%");
  await expect(stage).toContainText("+7.0");
  await expect(page.getByRole("heading", { name: "Which stage changed?" })).toBeVisible();
});

test("opens Export on a press made before its menu has loaded", async ({ page }) => {
  let release = () => {};
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(/PickMenuList.*\.js$/, async (route) => {
    await held;
    await route.continue();
  });
  await open(page, "/reports/ready");
  const button = page.getByRole("button", { name: "Export" });
  await expect(button).toBeEnabled();
  await button.click();
  release();
  await expect(page.getByRole("menuitem", { name: /JSON/ })).toBeVisible();
});

test("leaves interaction hints out of print", async ({ page }) => {
  await open(page, "/reports/ready");
  await page.emulateMedia({ media: "print" });
  await expect(page.getByText("Each count opens its questions.")).toBeHidden();
  await expect(page.getByText(/move the slider to replay/)).toBeHidden();
});

test("keeps the wordmark's weight and width in the built styles", async ({ page }) => {
  await page.goto("/reports/ready");
  const mark = page.locator(".wordmark");
  await expect(mark).toHaveCSS("font-weight", "800");
  await expect(mark).toHaveCSS("font-size", "20px");
});

test("calls every measure by its name in the contract, with its cut-off and which way is better", async ({
  page,
}) => {
  const { metrics } = JSON.parse(readFileSync("../contracts/metrics.json", "utf8")) as {
    metrics: Record<string, { label: string; better: string }>;
  };
  const report = JSON.parse(readFileSync("fixtures/report/ready.json", "utf8")) as {
    stage_metrics: { live: { metric: string; k: number | null; group: string }[] };
  };
  await page.goto("/reports/ready");
  const rows = page.locator("#stages tbody tr th");
  const shown = report.stage_metrics.live.filter((m) => m.group === "all");
  await expect(rows).toHaveCount(shown.length);
  for (const [i, m] of shown.entries()) {
    const known = metrics[m.metric] as { label: string; better: string };
    const lower = known.better === "lower" ? "Lower is better" : "";
    const name = known.label.replace("top k", `top ${m.k}`);
    await expect(rows.nth(i)).toContainText(`${name}${lower}`);
  }
});
