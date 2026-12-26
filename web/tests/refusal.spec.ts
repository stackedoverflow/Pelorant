// Where should it refuse? Every count on the screen is one the server counted, so each test reads
// the example server's lines and compares.
import type { Page } from "@playwright/test";
import { refusalLine } from "../fixtures/api/alone.ts";
import { expect, test } from "./served";

const data = refusalLine("alone", "measured");
const best = data.suggested as NonNullable<typeof data.suggested>;
const start = data.lines.findIndex((l) => (l.line ?? 0) === best.line);
const shown = (millionths: number) => (millionths / 1e6).toFixed(3);
const at = `/d/hr/reports/alone/refusal`;

async function expectCounts(page: Page, i: number) {
  const line = data.lines[i] as (typeof data.lines)[number];
  const cell = (name: string) => page.getByRole("row", { name: new RegExp(`^${name}`) }).locator("strong");
  await expect(cell("Right")).toHaveText(String(line.right));
  await expect(cell("Wrong answers shown")).toHaveText(String(line.wrong_shown));
  await expect(cell("Refused though it should answer")).toHaveText(String(line.wrongly_refused));
  await expect(cell("Request failed")).toHaveText(String(line.failed));
}

test("is reached from the report and opens on the suggested line", async ({ page }) => {
  await page.goto("/d/hr/reports/alone");
  await page.getByRole("link", { name: /every refusal line/ }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    `Refusing under ${shown(best.line)} gets more answers right.`,
  );
  await expect(page.locator(".alone-answer")).toContainText("questions held back from the choice");
  await expect(page.locator(".alone-answer")).toContainText(`${data.without_score} of 240 questions`);
  await expectCounts(page, start);
  await expect(page.locator(".dot-link")).toHaveCount(data.points.length);
});

test("moves one counted line at a time from the keyboard", async ({ page }) => {
  await page.goto(at);
  const line = page.getByRole("slider", { name: "Refusal line" });
  await line.focus();
  await page.keyboard.press("ArrowRight");
  await expectCounts(page, start + 1);
  await page.keyboard.press("PageDown");
  await expectCounts(page, start - 9);
  await page.keyboard.press("End");
  await expectCounts(page, data.lines.length - 1);
  await page.keyboard.press("Home");
  await expectCounts(page, 0);
  await page.getByRole("button", { name: "Back to the suggested line" }).click();
  await expectCounts(page, start);
});

test("follows a drag to the line that place on the axis stands for", async ({ page }) => {
  await page.goto(at);
  const box = await page.locator(".refusal-plot").boundingBox();
  if (!box) throw new Error("no plot");
  await page.mouse.move(box.x + box.width * 0.6, box.y + 4);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * 0.5, box.y + 4);
  await page.mouse.up();
  const i = data.lines.findIndex((l) => (l.line ?? 0) >= 500_000);
  await expectCounts(page, i);
});

test("opens the trace of a point, and of a question a line would change", async ({ page }) => {
  await page.goto(at);
  const stopped = page.getByRole("heading", { name: /Wrong answers it would stop/ }).locator("..");
  await expect(stopped.getByRole("link").first()).toHaveAttribute("href", "/d/hr/traces/t-answered");
  await page.locator(".dot-link").first().click();
  await expect(page).toHaveURL(/\/d\/hr\/traces\/t-/);
});

test("starts a new release from the chosen line", async ({ page }) => {
  const posted: unknown[] = [];
  page.on(
    "request",
    (r) => r.method() === "POST" && r.url().endsWith("/releases") && posted.push(r.postDataJSON()),
  );
  await page.goto(at);
  await page.getByRole("link", { name: `Use ${shown(best.line)} in a new release` }).click();
  await expect(page).toHaveURL(new RegExp(`/d/hr/releases\\?line=${best.line}$`));
  await expect(page.getByText(`scores under ${shown(best.line)}`)).toBeVisible();
  // The box holds the score people saw, not the millionths that are stored.
  await expect(page.getByRole("spinbutton", { name: /Refusal threshold/ })).toHaveValue(
    String((best.line ?? 0) / 1_000_000),
  );
  await page.getByRole("textbox", { name: "What is this release for?" }).fill("Refuse weak evidence");
  await page.getByRole("button", { name: /^Publish/ }).click();
  await expect
    .poll(() => posted)
    .toEqual([{ note: "Refuse weak evidence", changes: { refusal_threshold: best.line } }]);
});

test("takes a typed refusal line as a score, and an empty box as no change", async ({ page }) => {
  const posted: unknown[] = [];
  page.on("request", (q) => {
    if (q.method() === "POST" && q.url().endsWith("/releases")) posted.push(q.postDataJSON());
  });
  await page.goto("/d/hr/releases");
  await page.getByText("Change a setting for this release only").click();
  const line = page.getByRole("spinbutton", { name: /Refusal threshold/ });
  await expect(line).toHaveValue("");
  await line.fill("0.31");
  await line.fill("");
  await page.getByRole("spinbutton", { name: /Prompt token budget/ }).fill("");
  const note = page.getByRole("textbox", { name: "What is this release for?" });
  await note.fill("Nothing changed");
  await page.getByRole("button", { name: /^Publish/ }).click();
  await expect.poll(() => posted.length).toBe(1);
  await page.reload();
  await page.getByText("Change a setting for this release only").click();
  await line.fill("0.31");
  await note.fill("Refuse under 0.31");
  await page.getByRole("button", { name: /^Publish/ }).click();
  await expect
    .poll(() => posted)
    .toEqual([
      { note: "Nothing changed" },
      { note: "Refuse under 0.31", changes: { refusal_threshold: 310_000 } },
    ]);
});

test("says no line is clearly better when the interval includes no gain", async ({ page }) => {
  const unclear = { ...data, suggested: { ...best, gain: 0.004, lower: -0.01, upper: 0.02, clear: false } };
  await page.route(/\/refusal-line$/, (route) => route.fulfill({ json: unclear }));
  await page.goto(at);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "No refusal line is clearly better than none.",
  );
  const answer = page.locator(".alone-answer");
  await expect(answer).toContainText("That is an answer, not a fault.");
  await expect(answer).toContainText("between −1.0 and +2.0 points");
  await expect(answer).toContainText("You can still choose a line");
  // The line can still be moved and used.
  await page.getByRole("slider", { name: "Refusal line" }).press("ArrowRight");
  await expect(page.getByRole("link", { name: /in a new release/ })).toBeVisible();
});

test("tells the held-out gain apart from the counts, which are over every question", async ({ page }) => {
  await page.goto(at);
  await expect(page.locator(".alone-answer")).toContainText("On questions held back from the choice");
  await expect(page.locator(".line-counts caption")).toContainText("Counted on every question");
  await expect(page.locator(".alone-answer")).not.toContainText("can't open");
});

test("says how many questions it leaves out for this reader", async ({ page }) => {
  await page.route(/\/refusal-line$/, (route) => route.fulfill({ json: { ...data, out_of_reach: 3 } }));
  await page.goto(at);
  await expect(page.locator(".alone-answer")).toContainText(
    "3 questions rest on documents you can't open. Every number here leaves them out.",
  );
});

test("says why a run can't be used, with nothing to try again", async ({ page }) => {
  await page.goto("/d/hr/reports/alone-stopped/refusal");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "This run can't be used to choose a refusal line.",
  );
  await expect(page.locator("main")).toContainText("Only a finished run of one release on the tuning set");
  await expect(page.getByRole("button", { name: "Try again" })).toHaveCount(0);
});

test.describe("with the stand-in model", () => {
  test.use({ standIn: true });

  test("offers no line to use", async ({ page }) => {
    await page.goto(at);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(
      "No line can be chosen from a stand-in model.",
    );
    await expect(page.getByRole("link", { name: /in a new release/ })).toHaveCount(0);
  });
});

test.describe("as a reviewer", () => {
  test.use({ role: "reviewer" });

  test("can see the lines and not start a release", async ({ page }) => {
    await page.goto(at);
    await expect(page.getByRole("slider", { name: "Refusal line" })).toBeVisible();
    await expect(page.getByRole("link", { name: /in a new release/ })).toHaveCount(0);
  });
});
