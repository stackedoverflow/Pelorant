import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { expect, test } from "./served";

const ASKED = "my nan passed away. whats the bereavement leave for a grandparent";

async function open(page: Page, path: string) {
  await page.goto(path);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
}

async function ask(page: Page, question: string) {
  await open(page, "/d/hr/ask");
  await page.getByRole("textbox", { name: "Your question" }).fill(question);
  await page.keyboard.press("Enter");
}

const overflow = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

test.describe("signed out", () => {
  test.use({ signedIn: false });

  test("asks to sign in, says why it failed, and returns to the address asked for", async ({ page }) => {
    await open(page, "/d/hr/traces/t-refused");
    await expect(page).toHaveURL(/\/signin\?next=/);
    await page.getByLabel("Email").fill("priya@halden.example");
    await page.getByLabel("Password").fill("wrong");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("alert")).toHaveText("The email or password is wrong.");
    await page.getByLabel("Password").fill("right");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/d\/hr\/traces\/t-refused$/);
  });

  test("does not follow a next address to another site", async ({ page }) => {
    await open(page, "/signin?next=//elsewhere.example/x");
    await page.getByLabel("Email").fill("priya@halden.example");
    await page.getByLabel("Password").fill("right");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/127\.0\.0\.1:5175\/d\/hr\/ask$/);
  });
});

test("goes from the reports list to a report, to a question's trace, and back", async ({ page }) => {
  await open(page, "/d/hr/reports");
  await expect(page.getByRole("row")).toHaveCount(8);
  await page.getByRole("link", { name: "Release 13 against 12" }).nth(1).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Rejected");
  await page.locator('[data-row="unanswerable"]').click();
  const panel = page.getByRole("complementary", { name: "Questions behind the row" });
  await panel.getByRole("option").first().click();
  await panel.getByRole("link", { name: "why it said this" }).first().click();
  await expect(page).toHaveURL(/\/d\/hr\/traces\/fixture-/);
  await page.goBack();
  await expect(page).toHaveURL(/reports\/rejected\?row=unanswerable&q=/);
  await page.getByRole("link", { name: "Reports" }).first().click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Release reports");
});

test("answers with sources beside it and leads to the trace", async ({ page }) => {
  await ask(page, "what is bereavement leave for a grandparent");
  await expect(page.getByRole("heading", { name: "Sources" })).toBeVisible();
  await page.getByRole("button", { name: "Source 2" }).focus();
  await expect(page.locator("#source-2")).toHaveAttribute("data-lit", "true");
  await expect(page.locator("#source-1")).not.toHaveAttribute("data-lit", "true");
  await expect(page.getByText("not supported", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Why this answer" }).click();
  await expect(page).toHaveURL(/traces\/t-answered/);
});

const STATES = [
  ["refuse this", "Your documents don't answer this", /scored 0\.310 and this release needs 0\.400/],
  ["cut it off", "The answer is incomplete", /What is shown may not be complete|stopped/i],
  ["drop the line", "The answer is incomplete", /The connection dropped/],
  ["make it fail", "No answer", /A model service did not respond/],
  ["over the limit", "No answer", /Try again in 20 seconds/],
] as const;
for (const [question, title, says] of STATES) {
  test(`has its own form for: ${question}`, async ({ page }) => {
    await ask(page, question);
    await expect(page.getByRole("heading", { name: title })).toBeVisible();
    await expect(page.locator(".outcome")).toContainText(says);
  });
}

test("takes a withdrawn answer and its sources off the page", async ({ page }) => {
  await ask(page, "withdraw the source");
  await expect(page.getByRole("heading", { name: "The answer was withdrawn" })).toBeVisible();
  await expect(page.locator("body")).not.toContainText("Three days of paid leave");
  await expect(page.locator("body")).not.toContainText("A grandparent counts as a close relative");
});

test("refuses a question over the limit before sending it", async ({ page }) => {
  let sent = 0;
  page.on("request", (r) => r.url().endsWith("/v1/ask") && sent++);
  await ask(page, "a".repeat(4001));
  await expect(page.getByText("4,001 of 4,000 characters")).toBeVisible();
  expect(sent).toBe(0);
});

test("says why in a sentence and shows what reranking moved", async ({ page }) => {
  await open(page, "/d/hr/traces/t-refused");
  await expect(page.locator(".because").first()).toHaveText(
    "Refused, because the best passage scored 0.310 and this release needs 0.400.",
  );
  await open(page, "/d/hr/traces/t-answered");
  await expect(page.locator(".journey-note")).toContainText(["11 to 1", "1 to 17"]);
});

test("marks a chosen passage everywhere and keeps it in the address", async ({ page }) => {
  await open(page, "/d/hr/traces/t-answered");
  await page.getByRole("button", { name: /^1 Bereavement leave\. Meaning search/ }).click();
  await expect(page).toHaveURL(/\?p=chunk-0$/);
  await expect(page.locator(".journey-line[data-on]")).toHaveCount(1);
  await expect(page.locator(".score-dot[data-on]")).toHaveCount(1);
  await expect(page.getByRole("complementary", { name: "Selected passage" })).toContainText(
    "Bereavement leave",
  );
  await page.reload();
  await expect(page.locator(".journey-line[data-on]")).toHaveCount(1);
});

test("says what a trace is missing and what was removed", async ({ page }) => {
  await open(page, "/d/hr/traces/t-missing");
  await expect(page.getByText("This trace is incomplete.")).toBeVisible();
  await open(page, "/d/hr/traces/t-purged");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "The question was removed when its document was deleted",
  );
  await expect(page.locator("body")).not.toContainText("text_purged");
  await expect(page.locator("body")).not.toContainText("Three days of paid leave");
});

test("gives a run without a report its own state and a way back", async ({ page }) => {
  await open(page, "/d/hr/reports/queued");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("No report yet");
  await page.getByRole("link", { name: "Back to all reports" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Release reports");
});

test("opens a comparison on the first difference", async ({ page }) => {
  await open(page, "/d/hr/compare?a=t-answered&b=t-refused");
  await expect(page.getByText("They first differ at the refusal check")).toBeVisible();
  await expect(page.getByRole("row", { name: /First difference/ })).toBeInViewport();
});

test("shows nothing of one domain in another", async ({ page }) => {
  await ask(page, "what is bereavement leave for a grandparent");
  await expect(page.getByRole("heading", { name: "Sources" })).toBeVisible();
  await page.getByRole("button", { name: "HR policy", exact: false }).first().click();
  await page
    .getByRole("menuitem", { name: "Safety rules" })
    .or(page.getByRole("menuitemradio", { name: "Safety rules" }))
    .click();
  await expect(page).toHaveURL(/\/d\/safety\/ask$/);
  await expect(page.locator("body")).not.toContainText("bereavement");
});

test("finds a real answer from the command menu by keyboard", async ({ page }) => {
  await open(page, "/d/hr/ask");
  await page.keyboard.press("ControlOrMeta+k");
  await page.getByRole("searchbox", { name: "Find a command" }).fill("nan passed");
  await expect(page.getByRole("menuitem", { name: ASKED })).toBeVisible();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/traces\/t-answered/);
});

const SCREENS = [
  "/d/hr/ask",
  "/d/hr/reports",
  "/d/hr/reports/rejected",
  "/d/hr/releases/rel-13",
  "/d/hr/compare?a=t-answered&b=t-refused",
  "/d/hr/traces/t-answered?p=chunk-1",
  "/d/hr/traces/t-refused",
  "/d/hr/traces/t-missing",
  "/d/hr/traces/t-long",
  "/d/hr/traces/t-one",
  "/d/hr/traces/t-many",
  "/d/hr/traces/t-cached",
  "/d/hr/traces/t-degraded",
  "/d/hr/traces/t-cutoff",
  "/d/hr/traces/t-removed",
  "/d/hr/traces/t-purged",
  "/d/hr/reports/queued",
];

for (const [name, theme, contrast] of [
  ["light", "light", false],
  ["dark", "dark", false],
  ["high contrast", "light", true],
  ["dark high contrast", "dark", true],
] as const) {
  test(`app screens have no axe violations in ${name}`, async ({ page }) => {
    test.setTimeout(120_000);
    await page.addInitScript(
      (v) => localStorage.setItem("assay-appearance", v),
      JSON.stringify({ theme, contrast }),
    );
    for (const path of SCREENS) {
      await open(page, path);
      await page.waitForLoadState("networkidle");
      const { violations } = await new AxeBuilder({ page }).analyze();
      expect(
        violations.map(
          (v) => `${v.id}: ${v.nodes.map((n) => `${n.target.join(" ")} ${n.any[0]?.message}`).slice(0, 3)}`,
        ),
        path,
      ).toEqual([]);
    }
  });
}

test("app screens never scroll sideways at any width", async ({ page }) => {
  test.setTimeout(120_000);
  for (const width of [390, 1024, 1920]) {
    await page.setViewportSize({ width, height: 900 });
    for (const path of SCREENS) {
      await open(page, path);
      await page.waitForLoadState("networkidle");
      expect(await overflow(page), `${path} at ${width}`).toBe(0);
    }
  }
});

test("signs out and forgets", async ({ page }) => {
  await open(page, "/d/hr/ask");
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/signin/);
  await page.goto("/d/hr/ask");
  await expect(page).toHaveURL(/\/signin/);
});
