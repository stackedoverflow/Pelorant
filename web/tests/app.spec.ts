import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { expect, test } from "./served";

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
    // The start is now the overview.
    await expect(page).toHaveURL(/127\.0\.0\.1:5175\/$/);
  });
});

test("goes from the reports list to a report, to a question's trace, and back", async ({ page }) => {
  await open(page, "/d/hr/reports");
  await expect(page.getByRole("row")).toHaveCount(12);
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
  await page.getByRole("link", { name: "Why this answer" }).click();
  await expect(page).toHaveURL(/traces\/t-answered/);
});

test("says when a claim failed a check, under the answer and in the trace", async ({ page }) => {
  await ask(page, "bereavement leave, mismatch");
  await expect(page.getByText("not supported", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Why this answer" }).click();
  await expect(page.locator("#answer .claim-bad")).toContainText("numbers don't match");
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
  await expect(page.locator(".journey-note")).toContainText(["Cut: keeps 8", "12 to 1", "1 to 16"]);
  await expect(page.locator(".journey-lost")).toContainText([
    "Duplicate",
    "Prompt full",
    "Blocked by access",
  ]);
});

test("marks a chosen passage everywhere and keeps it in the address", async ({ page }) => {
  await open(page, "/d/hr/traces/t-answered");
  await page.getByRole("button", { name: /^1 .*Bereavement leave\. Meaning search/ }).click();
  await expect(page).toHaveURL(/\?p=chunk-0$/);
  await expect(page.locator(".journey-line[data-on]")).toHaveCount(1);
  await expect(page.locator(".score-dot[data-on]")).toHaveCount(1);
  await expect(page.getByRole("complementary", { name: "Selected passage" })).toContainText(
    "Bereavement leave",
  );
  await page.reload();
  await expect(page.locator(".journey-line[data-on]")).toHaveCount(1);
});

test("walks the passages with the keyboard, the panel following", async ({ page }) => {
  await open(page, "/d/hr/traces/t-answered");
  const chart = page.getByRole("listbox", { name: /^Passages, in reranked order/ });
  const panel = page.getByRole("complementary", { name: "Selected passage" });
  const reranked = panel.locator('.steps div:has(dt:text-is("Reranked")) dd');
  await chart.focus();
  await page.keyboard.press("Home");
  await expect(reranked).toHaveText("1");
  await page.keyboard.press("ArrowDown");
  await expect(reranked).toHaveText("2");
  await expect(page).toHaveURL(/\?p=chunk-/);
  await page.keyboard.press("ArrowUp");
  await expect(reranked).toHaveText("1");
  await page.keyboard.press("End");
  await expect(reranked).toHaveText("—");
  await page.keyboard.press("Escape");
  await expect(page).not.toHaveURL(/\?p=/);
});

test("has an address for each part of a trace, and says where the reader is", async ({ page }) => {
  await open(page, "/d/hr/traces/t-answered");
  const index = page.getByRole("navigation", { name: "On this page" });
  await index.getByRole("link", { name: "Time" }).click();
  await expect(page).toHaveURL(/#time$/);
  await expect(index.getByRole("link", { name: "Time" })).toHaveAttribute("aria-current", "location");
  await expect(index).toBeInViewport();
  // Choosing a passage rewrites the address and must keep the part of the page in it.
  await page.getByRole("listbox").press("Home");
  await expect(page).toHaveURL(/\?p=chunk-\d+#time$/);
  await index.getByRole("link", { name: "Time" }).click();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Where did the time go?" })).toBeInViewport();
  await page.setViewportSize({ width: 390, height: 844 });
  await index.getByRole("combobox").selectOption("cost");
  await expect(page.getByRole("heading", { name: "What did it cost?" })).toBeInViewport();
});

test("draws waiting hollow, and says so when it wasn't recorded", async ({ page }) => {
  await open(page, "/d/hr/traces/t-answered");
  await expect(page.locator('#time tr:has-text("Writing") .wait')).toHaveCount(1);
  await expect(page.locator("#time .figures")).toContainText("Pelorant's own");
  await open(page, "/d/hr/traces/t-degraded");
  const rerank = page.locator('#time tr:has-text("Reranking")');
  await expect(rerank).toContainText("Waiting wasn't recorded");
  await expect(rerank.locator(".wait")).toHaveCount(0);
  await expect(page.locator("#time .figures")).toContainText("can't be told apart");
});

test("gives each run the gate's own reason", async ({ page }) => {
  await open(page, "/d/hr/reports");
  await expect(page.getByRole("row").nth(2)).toContainText("Unanswerable got worse.");
  await expect(page.locator("main")).not.toContainText("Open the report for");
  await expect(page.getByRole("table", { name: /^Releases compared/ })).not.toContainText("Stand-in model");
  await expect(page.getByText("The run is real, but the answers mean nothing")).toHaveCount(0);
});

test.describe("with the stand-in model", () => {
  test.use({ standIn: true });

  test("calls its runs real runs whose answers mean nothing", async ({ page }) => {
    await open(page, "/d/hr/reports");
    await expect(page.getByText("The run is real, but the answers mean nothing")).toBeVisible();
    await expect(page.locator("main")).not.toContainText("example data");
    await page.getByRole("link", { name: "Release 13 against 12" }).first().click();
    await expect(page.getByText("The stand-in model wrote these answers.")).toBeVisible();
    await expect(page.getByRole("button", { name: "Fixture data" })).toHaveCount(0);
  });

  test("shows no score from it on the overview", async ({ page }) => {
    await open(page, "/");
    const right = page.locator(".domain .ledger > div").first();
    await expect(right).toContainText("Not measured");
    await expect(right).toContainText("No real model has been tested yet.");
    await expect(right).not.toContainText("% right");
    await expect(right.getByRole("link", { name: "See that run" })).toHaveAttribute(
      "href",
      "/d/hr/reports/ready",
    );
  });
});

test("counts only people's own questions until test questions are asked for", async ({ page }) => {
  const recent = page.waitForRequest(/\/answers\?kind=live&limit=8$/);
  await open(page, "/d/hr/ask");
  await recent;

  const own = page.waitForRequest(/\/analytics\?metric=time\.total&.*&kind=live$/);
  await page.goto("/d/hr/analytics?days=7");
  await own;
  const tests = page.waitForRequest(/\/analytics\?metric=time\.total&.*&kind=eval$/);
  await page.getByRole("button", { name: /people's questions/ }).click();
  await page.getByRole("menuitem", { name: "test questions", exact: true }).click();
  await tests;
  await expect(page.getByRole("button", { name: /Which answers: test questions/ })).toBeVisible();

  const both: string[] = [];
  page.on("request", (r) => r.url().includes("/analytics?") && both.push(r.url()));
  await page.getByRole("button", { name: /Which answers: test questions/ }).click();
  await page.getByRole("menuitem", { name: "people's and test questions" }).click();
  await expect(page.getByRole("button", { name: /people's and test questions/ })).toBeVisible();
  expect(both.length).toBeGreaterThan(0);
  expect(both.filter((u) => u.includes("kind="))).toEqual([]);
});

test.describe("as a member", () => {
  test.use({ role: "member" });

  test("says who may see Analytics and leads back, with nothing to try again", async ({ page }) => {
    await open(page, "/d/hr/analytics");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Your role doesn't allow this.");
    await expect(page.locator("main")).toContainText("only reviewers, domain owners and organisation admins");
    await expect(page.getByRole("button", { name: "Try again" })).toHaveCount(0);
    await page.getByRole("link", { name: "Back to the start" }).click();
    await expect(page).toHaveURL(/\/d\/hr\/ask$/);
  });
});

test("shows on a phone the claim and its passage together", async ({ page }) => {
  // Short enough that the claim would sit under the sheet if the page did not move it.
  await page.setViewportSize({ width: 390, height: 560 });
  await ask(page, "what is bereavement leave for a grandparent");
  const ref = page.getByRole("button", { name: "Source 2" });
  await ref.click();
  const sheet = page.getByRole("dialog", { name: "Source 2" });
  await expect(sheet).toContainText("Contractors follow their agency's terms instead.");
  const [claim, passage] = [await ref.boundingBox(), await sheet.boundingBox()];
  expect(claim?.y).toBeGreaterThanOrEqual(0);
  expect((claim?.y ?? 0) + (claim?.height ?? 0)).toBeLessThan(passage?.y ?? 0);
  await sheet.getByRole("button", { name: "Close" }).click();
  await expect(sheet).toHaveCount(0);
});

test("links a source to its line in the trace", async ({ page }) => {
  await ask(page, "what is bereavement leave for a grandparent");
  await page.locator("#source-2").getByRole("link", { name: "How it was found" }).click();
  await expect(page).toHaveURL(/traces\/t-answered\?p=chunk-15#journey$/);
  await expect(page.getByRole("complementary", { name: "Selected passage" })).toContainText(
    "Contractor terms",
  );
});

test("can be stopped while it waits", async ({ page }) => {
  // Never answered, so the question stays on its way until the reader stops it.
  await page.route("**/v1/ask", () => {});
  await ask(page, "what is bereavement leave");
  await expect(page.getByRole("status")).toContainText("Looking for passages");
  await page.getByRole("button", { name: "Stop" }).click();
  await expect(page.locator(".outcome")).toContainText("You stopped it.");
  await expect(page.getByRole("button", { name: "Stop" })).toHaveCount(0);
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

test("shows why two releases answered differently on one rank axis", async ({ page }) => {
  await open(page, "/d/hr/compare?a=t-previous&b=t-answered");
  await expect(page.getByText("Different releases answered: release 12 and release 13.")).toBeVisible();
  await expect(page.getByRole("img", { name: "Rank 1 in Release 12, 16 in Release 13." })).toBeVisible();
  await expect(page.locator(".ranks-rows > li")).toHaveCount(2);
  await open(page, "/d/hr/compare?a=t-answered&b=t-strict");
  await expect(page.getByText("Every passage took the same way into both.")).toBeVisible();
  await expect(page.locator(".ranks")).toHaveCount(0);
});

test("shows nothing of one domain in another, and forgets it on the way", async ({ page }) => {
  const to = async (from: string, name: string) => {
    await page.getByRole("button", { name: from, exact: false }).first().click();
    await page.getByRole("menuitem", { name }).or(page.getByRole("menuitemradio", { name })).click();
  };
  await ask(page, "what is bereavement leave for a grandparent");
  await expect(page.getByRole("heading", { name: "Sources" })).toBeVisible();
  await to("HR policy", "Safety rules");
  await expect(page).toHaveURL(/\/d\/safety\/ask$/);
  await expect(page.locator("body")).not.toContainText("bereavement");
  // Coming back is what shows whether the exchange was thrown away or only hidden.
  await to("Safety rules", "HR policy");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Ask HR policy");
  await expect(page.getByRole("heading", { name: "Sources" })).toHaveCount(0);
});

test("finds a real answer from the command menu by keyboard", async ({ page }) => {
  await open(page, "/d/hr/ask");
  await page.keyboard.press("ControlOrMeta+k");
  // Asked only once among the examples, so there is one item to land on.
  await page.getByRole("searchbox", { name: "Find a command" }).fill("dog to the depot");
  await expect(page.getByRole("menuitem", { name: /dog to the depot/ })).toBeVisible();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/traces\/t-refused/);
});

const SCREENS = [
  "/d/hr/ask",
  "/d/hr/reports",
  "/d/hr/reports/rejected",
  "/d/hr/releases/rel-13",
  "/d/hr/compare?a=t-previous&b=t-answered",
  "/d/hr/compare?a=t-answered&b=t-strict",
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
  "/d/hr/reports/alone",
  "/d/hr/reports/alone-stopped",
  "/d/hr/reports/alone/refusal",
  "/d/hr/tests/dev/review",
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
      (v) => localStorage.setItem("pelorant-appearance", v),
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

for (const [theme, contrast] of [
  ["light", false],
  ["dark", true],
] as const) {
  test.describe(`${theme}${contrast ? " high contrast" : ""}`, () => {
    const prefer = (page: Page) =>
      page.addInitScript(
        (v) => localStorage.setItem("pelorant-appearance", v),
        JSON.stringify({ theme, contrast }),
      );
    const clean = async (page: Page) =>
      expect((await new AxeBuilder({ page }).analyze()).violations.map((v) => v.id)).toEqual([]);

    test("Ask with an answer, and its passage sheet, have no axe violations", async ({ page }) => {
      await prefer(page);
      await ask(page, "what is bereavement leave for a grandparent");
      await expect(page.getByRole("link", { name: "Why this answer" })).toBeVisible();
      await clean(page);
      await page.setViewportSize({ width: 390, height: 844 });
      await page.getByRole("button", { name: "Source 2" }).click();
      await expect(page.getByRole("dialog")).toBeVisible();
      await clean(page);
    });

    test.describe("signed out", () => {
      test.use({ signedIn: false });
      test("sign-in has no axe violations, before and after a wrong password", async ({ page }) => {
        await prefer(page);
        await open(page, "/signin");
        await clean(page);
        await page.getByLabel("Email").fill("priya@halden.example");
        await page.getByLabel("Password").fill("wrong");
        await page.getByRole("button", { name: "Sign in" }).click();
        await expect(page.getByRole("alert")).toBeVisible();
        await clean(page);
      });
    });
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

test("a number the answer worked out is shown beside its claim, and not as a warning", async ({ page }) => {
  await page.goto("/d/hr/traces/t-worked");
  const note = page.getByText("Worked out, not quoted: 3 + 1 = 4");
  await expect(note).toBeVisible();
  await expect(note).not.toHaveClass("claim-bad");
  await expect(page.locator(".claim[data-check='unsupported']")).toHaveCount(0);
});

test("an earlier answer opens with its passages beside it, and closes again", async ({ page }) => {
  await open(page, "/d/hr/ask");
  const recent = page.getByRole("region", { name: "Recent answers" });
  await recent.getByRole("link").first().click();
  await expect(page).toHaveURL(/\/d\/hr\/ask\?a=t-answered$/);
  const sources = page.getByRole("complementary", { name: "Sources" });
  await expect(sources.getByRole("listitem").first()).toBeVisible();
  const beside = await sources.boundingBox();
  const answer = await page.getByRole("article").boundingBox();
  expect(beside?.x).toBeGreaterThan((answer?.x ?? 0) + (answer?.width ?? 0));
  await expect(page.getByRole("link", { name: "Why this answer" })).toHaveAttribute(
    "href",
    "/d/hr/traces/t-answered",
  );
  await page.getByRole("link", { name: "Close" }).click();
  await expect(recent).toBeVisible();
});

test("an earlier answer that can't be read says so and leaves the question box", async ({ page }) => {
  await open(page, "/d/hr/ask?a=t-nobody");
  await expect(page.getByText("That answer can't be opened.")).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Your question" })).toBeVisible();
});

test("tells apart passages that carry one document's title", async ({ page }) => {
  await open(page, "/d/hr/traces/t-answered");
  const rows = page.locator("table.passages tbody tr th");
  await expect(rows.first().locator(".where")).toContainText(/p\. \d/);
  const shown = await rows.allTextContents();
  expect(new Set(shown).size).toBe(shown.length);
});
