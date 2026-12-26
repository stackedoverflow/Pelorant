// The overview, documents, releases, answers, analytics and test sets, against the examples.
import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { ME } from "../fixtures/api/serve.ts";
import * as work from "../fixtures/api/work.ts";
import { expect, test } from "./served";

async function open(page: Page, path: string) {
  await page.goto(path);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
}
const title = (page: Page) => page.getByRole("heading", { level: 1 });
const overflow = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
const sent = (page: Page, method: string, ending: RegExp) =>
  page.waitForRequest((r) => r.method() === method && ending.test(new URL(r.url()).pathname));

test("opens on what needs doing, most urgent first, and a quiet domain stays quiet", async ({ page }) => {
  await open(page, "/");
  await expect(title(page)).toHaveText("4 things need you.");
  const domains = page.locator(".domain");
  await expect(domains.nth(0).locator(".needs li").first()).toContainText("9 questions failed");
  await expect(domains.nth(1)).toHaveAttribute("data-quiet", "true");
  await expect(domains.nth(1)).toContainText("Nothing needs doing");
  const listed = sent(page, "GET", /\/answers$/);
  await page.getByRole("link", { name: "See the failures" }).click();
  expect((await listed).url()).toMatch(/outcome=broken&kind=live&from=20/);
  await expect(page.getByRole("button", { name: /Outcome: Failed or stopped early/ })).toBeVisible();
  await page.goBack();
  await page.getByRole("link", { name: "See which" }).click();
  await expect(page).toHaveURL(/\/d\/hr\/documents\?state=failed$/);
});

test("sends a file only after somebody is named who may read it", async ({ page }) => {
  await open(page, "/d/hr/documents");
  await expect(page.getByRole("row", { name: /Travel rules/ })).toContainText("Reading, 0 of 1");
  await page.getByTestId("files").setInputFiles({
    name: "rules.md",
    mimeType: "text/markdown",
    buffer: Buffer.from("# Rules"),
  });
  const upload = page.getByRole("button", { name: "Upload 1 file" });
  await expect(upload).toBeDisabled();
  await page.getByRole("checkbox", { name: "managers" }).check();
  await page.getByRole("checkbox", { name: "all-staff" }).check();
  const request = sent(page, "POST", /\/documents$/);
  await upload.click();
  const body = (await request).postData();
  expect(body).toContain("g-managers");
  expect(body).toContain("g-all");
  await expect(page.getByText("rules.md: Received as version 1.")).toBeVisible();
});

test("says which file wasn't taken, and why", async ({ page }) => {
  await open(page, "/d/hr/documents");
  await page.route(/\/documents$/, (route) =>
    route.request().method() === "POST"
      ? route.fulfill({
          status: 415,
          contentType: "application/json",
          body: JSON.stringify({ error: { code: "unsupported_type", message: "Upload a PDF." } }),
        })
      : route.fallback(),
  );
  await page.getByTestId("files").setInputFiles({
    name: "photo.heic",
    mimeType: "image/heic",
    buffer: Buffer.from("x"),
  });
  await page.getByRole("checkbox", { name: "managers" }).check();
  await page.getByRole("button", { name: "Upload 1 file" }).click();
  await expect(page.getByText("photo.heic: Upload a PDF.")).toBeVisible();
});

test("rolls back with the reason it was given", async ({ page }) => {
  await open(page, "/d/hr/releases");
  await page.getByRole("button", { name: "Roll back to it" }).first().click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("textbox").fill("Wrong leave figures");
  const request = sent(page, "POST", /\/releases\/roll-back$/);
  await dialog.getByRole("button", { name: "Roll back" }).click();
  expect((await request).postDataJSON()).toEqual({
    release_id: expect.any(String),
    reason: "Wrong leave figures",
  });
});

test("marks the box for a paragraph and the paragraph for a box, and shows what was read wrongly", async ({
  page,
}) => {
  await open(page, "/d/hr/documents/doc-expenses");
  await expect(page.getByRole("img", { name: "Page 1 of the original file" })).toBeVisible();
  const table = page.locator('.block[data-kind="table"]');
  await expect(table).toContainText("don't have 3 cells");
  await expect(table.locator("tr[data-odd]")).toContainText("Remote sites");
  await expect(page.locator("mark.lost")).toContainText("Claims without a receipt");
  await expect(page.locator('.box[data-mark="lost"]')).toHaveCount(1);
  const paragraph = page.locator(".block").nth(2);
  await paragraph.hover();
  await expect(page.locator(".box[data-on]")).toHaveCount(1);
  const [box, text] = [await page.locator(".box[data-on]").boundingBox(), await paragraph.textContent()];
  expect(text).toContain("This policy sets out");
  expect(box?.height).toBeGreaterThan(10);
  await page.locator(".box").nth(5).hover();
  await expect(table).toHaveAttribute("data-on", "true");
  await page.getByRole("checkbox", { name: /passages begins/ }).check();
  await expect(page.getByText("Passage 1", { exact: true })).toBeVisible();
});

test("says what deleting can't reach, then shows what was removed", async ({ page }) => {
  await open(page, "/d/hr/documents/doc-expenses");
  await page.getByRole("button", { name: "Delete" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("backups, and whatever a hosted model provider keeps");
  await dialog.getByRole("textbox").fill("Replaced");
  const request = sent(page, "DELETE", /\/documents\/doc-expenses$/);
  await dialog.getByRole("button", { name: "Delete it" }).click();
  expect((await request).postDataJSON()).toEqual({ reason: "Replaced" });
  await expect(title(page)).toHaveText("Deleted, and checked.");
  await expect(page.getByRole("listitem").filter({ hasText: "Traces cleared" })).toContainText(
    "Traces cleared of its text: 14",
  );
  await expect(page.getByRole("listitem").filter({ hasText: "Test questions" })).toHaveText(
    "Test questions about it deleted: 5",
  );
});

test("shows what was live when, and promotes on the gate's word by sending its decision", async ({
  page,
}) => {
  await open(page, "/d/hr/releases");
  await expect(title(page)).toHaveText("Release 12 is live.");
  await expect(page.locator(".axis li")).toHaveCount(3);
  await expect(page.getByText("Refusal threshold", { exact: true })).toBeVisible();
  await expect(page.locator(".releases li").nth(0)).toContainText("Embedding passages, 640 of 1,210");
  await page.getByRole("button", { name: "Promote", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("said promote");
  const request = sent(page, "POST", /\/releases\/rel-13\/promote$/);
  await dialog.getByRole("button", { name: "Promote" }).click();
  expect((await request).postDataJSON()).toHaveProperty("decision_id");
});

test("promoting without the gate needs a reason, and sends it", async ({ page }) => {
  // With no run that compared this pair, the gate has nothing to say.
  await page.route(/\/runs$/, (route) => route.fulfill({ contentType: "application/json", body: "[]" }));
  const posted: unknown[] = [];
  page.on("request", (r) => {
    if (r.method() === "POST" && r.url().endsWith("/promote")) posted.push(r.postDataJSON());
  });
  await open(page, "/d/hr/releases");
  await page.getByRole("button", { name: "Promote", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Promote without the gate" }).click();
  await expect(dialog).toBeVisible();
  expect(posted).toEqual([]);
  await dialog.getByRole("textbox").fill("Law changed");
  await dialog.getByRole("button", { name: "Promote without the gate" }).click();
  await expect(dialog).toBeHidden();
  expect(posted).toEqual([{ reason: "Law changed" }]);
});

test("publishes with only the settings that were changed", async ({ page }) => {
  await open(page, "/d/hr/releases");
  await page.getByText("Change a setting for this release only").click();
  await page.getByRole("spinbutton", { name: /Prompt token budget/ }).fill("3200");
  await page.getByRole("textbox", { name: "What is this release for?" }).fill("Longer prompts");
  const request = sent(page, "POST", /\/releases$/);
  await page.getByRole("button", { name: "Publish a release" }).click();
  expect((await request).postDataJSON()).toEqual({ note: "Longer prompts", changes: { token_budget: 3200 } });
});

test("keeps the filters in the address and compares two chosen answers", async ({ page }) => {
  await open(page, "/d/hr/answers");
  const request = sent(page, "GET", /\/answers$/);
  await page.getByRole("button", { name: /Outcome: Every answer/ }).click();
  await page.getByRole("menuitem", { name: "Refused" }).click();
  await expect(page).toHaveURL(/outcome=refused/);
  expect((await request).url()).toContain("outcome=refused");
  await expect(page.getByRole("link", { name: "Answers" })).toHaveAttribute("href", "/d/hr/answers");
  await page.reload();
  await expect(page.getByRole("button", { name: /Outcome: Refused/ })).toBeVisible();
  const boxes = page.getByRole("checkbox");
  await boxes.nth(0).check();
  await boxes.nth(3).check();
  await expect(boxes.nth(1)).toBeDisabled();
  await page.getByRole("link", { name: "Compare them" }).click();
  await expect(page).toHaveURL(/\/compare\?a=t-answered&b=t-/);
});

test("draws the cut and names the live release's colour when comparing", async ({ page }) => {
  await open(page, "/d/hr/compare?a=t-previous&b=t-refused");
  await expect(page.locator(".ranks-key")).toContainText("keeps");
  await expect(page.locator(".ranks-cut").first()).toBeVisible();
  await expect(page.getByText("packed, not sent").first()).toBeVisible();
});

test("shows what two answers read, and how two versions of a document differ", async ({ page }) => {
  await open(page, "/d/hr/compare?a=t-answered&b=t-earlier");
  await expect(page.getByRole("heading", { name: "As of 2025-06-01" })).toBeVisible();
  const pair = page.locator(".readings > li").filter({ hasText: /version \d against version \d/ });
  await expect(pair.first()).toContainText(/As of 2025-06-01 prompt \d/);
  await expect(page.locator(".readings .changes mark").filter({ hasText: "2025" })).not.toHaveCount(0);
  // What neither prompt held is folded away, not drawn as fifty lines.
  await expect(page.getByText(/passages reached neither prompt/)).toBeVisible();
  await expect(page.locator(".ranks-rows > li")).toHaveCount(0);
  await open(page, "/d/hr/traces/t-earlier");
  await expect(page.getByText("No refusal line set: it always answers")).toBeVisible();
  await expect(page.locator("body")).not.toContainText("100.000");
  await expect(page.getByText(/checked again before the first word/)).toBeVisible();
  await expect(page.getByText(/checked again at the end/)).toBeVisible();
});

test("answers one question with its sample size, and each point leads to the answers", async ({ page }) => {
  await open(page, "/d/hr/analytics");
  await expect(page.locator(".answer")).toContainText("From 318 answers.");
  await expect(page.locator(".went-live")).toHaveText("Release 12");
  await page.locator(".point").first().click();
  await expect(page.getByRole("region", { name: "Answers behind it" })).toContainText("14 answers");
  await page.getByRole("button", { name: /under 1,000 ms\s*170\s*answers/ }).click();
  await expect(page.getByRole("region", { name: "Answers behind it" })).toContainText("170 answers");
  await open(page, "/d/hr/analytics?m=cost.answer");
  await expect(page.getByText("3 are estimates, not the provider's figures.")).toBeVisible();
  await open(page, "/d/hr/analytics?m=check.unclear");
  await expect(page.locator(".answer")).toHaveText("Not measured: no check has run.");
  await expect(page.locator(".point")).toHaveCount(0);
});

test("lists an import's problems and shows a run's cost before it starts", async ({ page }) => {
  await open(page, "/d/hr/tests");
  await expect(page.getByRole("heading", { name: "Sets of questions" })).toBeVisible();
  await page.getByRole("textbox", { name: "Name" }).fill("New set");
  await page.locator('input[type="file"]').setInputFiles({
    name: "q.jsonl",
    mimeType: "application/jsonl",
    buffer: Buffer.from("{}"),
  });
  await page.getByRole("button", { name: "Import" }).click();
  await expect(page.getByRole("status")).toContainText("No group is named drivers.");
  await expect(page.getByRole("button", { name: "Start the run" })).toHaveCount(0);
  await page.getByRole("button", { name: "See its size and cost" }).click();
  await expect(page.locator(".publish .answer")).toContainText(
    "1,180 questions, 2,360 answers, at most $0.21",
  );
  await expect(page.getByRole("button", { name: "Start the run" })).toBeEnabled();
});

test.describe("as a member", () => {
  test.use({ role: "member" });
  test("offers no action the role doesn't allow", async ({ page }) => {
    await open(page, "/d/safety/documents");
    await expect(page.getByRole("button", { name: "Choose files" })).toHaveCount(0);
    await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link")).toHaveText([
      "Ask",
      "Answers",
      "Documents",
    ]);
  });
});

test("somebody who only asks starts at the question, with no overview to open", async ({ page }) => {
  await page.route("**/api/me", (route) => {
    const domains = ME.domains.filter((d) => d.slug === "safety");
    return route.fulfill({ json: { ...ME, domains } });
  });
  await open(page, "/");
  await expect(page).toHaveURL(/\/d\/safety\/ask$/);
  await expect(
    page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Overview" }),
  ).toHaveCount(0);
});

const SCREENS = [
  "/",
  "/d/hr/documents",
  "/d/hr/documents/doc-expenses",
  "/d/hr/releases",
  "/d/hr/answers",
  "/d/hr/analytics",
  "/d/hr/analytics?m=time.stage",
  "/d/hr/tests",
  "/d/hr/compare?a=t-previous&b=t-refused",
];

test("has no accessibility violations in light, dark or high contrast", async ({ page }) => {
  test.setTimeout(120_000);
  for (const screen of SCREENS) {
    await open(page, screen);
    await page.waitForLoadState("networkidle");
    for (const [theme, contrast] of [
      ["light", ""],
      ["dark", ""],
      ["dark", "more"],
    ]) {
      await page.evaluate(
        ([t, c]) => {
          document.documentElement.dataset.theme = t as string;
          if (c) document.documentElement.dataset.contrast = c;
          else delete document.documentElement.dataset.contrast;
        },
        [theme, contrast],
      );
      const { violations } = await new AxeBuilder({ page }).analyze();
      expect(
        violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(", ")}`),
        `${screen} ${theme} ${contrast}`,
      ).toEqual([]);
    }
  }
});

for (const width of [1920, 1024, 390]) {
  test(`fits ${width} px without scrolling sideways`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    for (const screen of SCREENS) {
      await open(page, screen);
      await page.waitForLoadState("networkidle");
      expect(await overflow(page), screen).toBeLessThanOrEqual(0);
    }
  });
}

test("draws a recent period by the hour, and keeps a period that was chosen", async ({ page }) => {
  const hour = new Date(Math.floor(Date.now() / 3_600_000) * 3_600_000 - 3_600_000).toISOString();
  await page.route(/\/analytics\?metric=traffic\.questions/, async (route) => {
    const body = work.analytics("traffic.questions", false);
    await route.fulfill({
      json: { ...body, points: [{ start: hour, rows: body.points[0]?.rows ?? [] }] },
    });
  });
  const listed = page.waitForRequest(/\/analytics\?metric=time\.total/);
  await open(page, "/d/hr/analytics");
  expect((await listed).url()).toContain("by=hour");
  await expect(page.getByText("answers each hour")).toBeVisible();
  const week = page.waitForRequest(/\/analytics\?metric=time\.total/);
  await open(page, "/d/hr/analytics?days=30");
  expect((await week).url()).toContain("by=day");
});

test("says where the money went by call, and from how many answers", async ({ page }) => {
  await open(page, "/d/hr/analytics?m=time.stage");
  const money = page.getByRole("region", { name: "Money, by call" });
  await expect(money.getByRole("row", { name: /^Answer/ })).toBeVisible();
  await expect(money).toContainText("From the calls of 2 of 318 answers, the dearest first.");
});

test("sets two releases side by side with their samples, and judges neither", async ({ page }) => {
  const one = page.waitForRequest(/release=rel-13/);
  const two = page.waitForRequest(/release=rel-12/);
  await open(page, "/d/hr/analytics?a=rel-13&b=rel-12");
  await Promise.all([one, two]);
  const sides = page.getByRole("region", { name: "Two releases side by side" });
  await expect(sides.getByRole("row", { name: /Answers counted\s*318\s*318/ })).toBeVisible();
  await expect(sides).toContainText("not a test");
  await expect(sides.locator("table")).not.toContainText(/better|faster|slower|worse/i);
});

test("continues a stopped run only after the cost of what is left has been seen", async ({ page }) => {
  const posted: string[] = [];
  page.on("request", (r) => r.method() === "POST" && posted.push(new URL(r.url()).pathname));
  await open(page, "/d/hr/tests");
  await page
    .getByRole("button", { name: /^Continue the run:/ })
    .first()
    .click();
  await expect(page.getByText("620 answers left to ask, at most $0.062.")).toBeVisible();
  expect(posted.filter((p) => p.endsWith("/continue"))).toEqual([]);
  await page.getByRole("button", { name: "Continue the run", exact: true }).click();
  await expect.poll(() => posted.filter((p) => p.endsWith("/runs/stopped/continue")).length).toBe(1);
});

test("says why a run can't be continued and offers no way to", async ({ page }) => {
  const reason = "A person stopped this run, so it can't be continued.";
  await page.route(/\/runs\/stopped\/continue$/, (route) =>
    route.fulfill({ status: 409, json: { error: { code: "conflict", message: reason } } }),
  );
  await open(page, "/d/hr/tests");
  await page
    .getByRole("button", { name: /^Continue the run:/ })
    .first()
    .click();
  await expect(page.getByRole("alert")).toHaveText(reason);
  await expect(page.getByRole("button", { name: "Continue the run", exact: true })).toHaveCount(0);
});

test("a run the budget no longer covers says why and can't be continued", async ({ page }) => {
  const reason = "What is left would cost more than the budget has.";
  await page.route(/\/runs\/stopped\/continue$/, (route) =>
    route.fulfill({
      json: {
        questions: 310,
        answers: 620,
        units: 290,
        highest_cost_nano: 900_000_000,
        budget_left_nano: 1_000_000,
        allowed: false,
        reason,
      },
    }),
  );
  await open(page, "/d/hr/tests");
  await page
    .getByRole("button", { name: /^Continue the run:/ })
    .first()
    .click();
  await expect(page.getByText(reason)).toBeVisible();
  await expect(page.getByRole("button", { name: "Continue the run", exact: true })).toBeDisabled();
});
