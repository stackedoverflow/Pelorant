// Accepting questions from the keyboard. The example server holds 900, of which 312 are accepted,
// and refuses what the real one refuses.
import type { Page } from "@playwright/test";
import { expect, test } from "./served";

const at = "/d/hr/tests/dev/review";
const id = (page: Page) => page.locator(".review-question code");
const tally = (page: Page) => page.locator(".progress p").first();

function posts(page: Page) {
  const sent: { path: string; body: unknown }[] = [];
  page.on("request", (r) => {
    if (r.method() === "POST" && r.url().includes("/questions/"))
      sent.push({
        path: new URL(r.url()).pathname.split("/questions/")[1] as string,
        body: r.postDataJSON(),
      });
  });
  return sent;
}

test("shows the question, the expected answer and the evidence marked in its document", async ({ page }) => {
  await page.goto("/d/hr/tests");
  await page.getByRole("link", { name: "Read and accept the 588 waiting" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("my nan passed away");
  await expect(page.locator(".review-expected")).toHaveText("3 days");
  await expect(page.locator(".review-question")).toContainText("Staff");
  await expect(page.locator(".evidence-doc mark")).toHaveText("3 days of paid leave");
  await expect(page.locator(".evidence-doc blockquote")).toContainText(
    "Contractors follow their agency's terms",
  );
  await expect(tally(page)).toContainText("312 accepted, 0 retired, 588 still to read.");
  await expect(tally(page)).toContainText("2 more rest on documents you can't open.");
});

test("shows a quoted table row in its table, under the names of its columns", async ({ page }) => {
  await page.goto(at);
  await expect(id(page)).toHaveText("hr-policy-dev-0313");
  await page.keyboard.press("s");
  await expect(id(page)).toHaveText("hr-policy-dev-0314");
  const table = page.locator(".evidence-doc table");
  await expect(table.getByRole("columnheader")).toHaveText(["Relationship", "Paid working days"]);
  await expect(table.locator("tr[data-marked]")).toHaveCount(1);
  await expect(table.locator("tr[data-marked] td")).toHaveText(["Child or partner", "10"]);
  await expect(page.locator(".evidence-doc")).not.toContainText("Shown on its own");
});

test("accepts, skips and goes back from the keyboard, sending what was read", async ({ page }) => {
  const sent = posts(page);
  await page.goto(at);
  await expect(id(page)).toHaveText("hr-policy-dev-0313");
  await page.keyboard.press("a");
  await expect(id(page)).toHaveText("hr-policy-dev-0314");
  await expect(tally(page)).toContainText("313 accepted, 0 retired, 587 still to read.");
  expect(sent).toEqual([
    { path: "hr-policy-dev-0313/accept", body: { body_sha256: `00000312${"c".repeat(56)}` } },
  ]);

  await page.keyboard.press("s");
  await expect(id(page)).toHaveText("hr-policy-dev-0315");
  await page.keyboard.press("ArrowLeft");
  await page.keyboard.press("b");
  await expect(id(page)).toHaveText("hr-policy-dev-0313");
  await expect(page.locator(".review-decided")).toContainText("✓ Accepted by Priya Shah");
  // Already accepted: pressing A again sends nothing.
  await page.keyboard.press("a");
  await page.keyboard.press("s");
  await expect(id(page)).toHaveText("hr-policy-dev-0314");
  expect(sent).toHaveLength(1);
});

test("retires only with a reason, typed without the keys deciding anything", async ({ page }) => {
  const sent = posts(page);
  await page.goto(at);
  await expect(id(page)).toHaveText("hr-policy-dev-0313");
  await page.keyboard.press("r");
  const reason = page.getByRole("textbox", { name: "Why retire it?" });
  await expect(reason).toBeFocused();
  // The server keeps a reason of 500 characters at most.
  await expect(reason).toHaveAttribute("maxlength", "500");
  // Room to read what is typed, on a screen opened directly.
  expect((await reason.boundingBox())?.width).toBeGreaterThan(300);
  await page.keyboard.press("Enter");
  await page.keyboard.type("   ");
  await page.keyboard.press("Enter");
  expect(sent).toEqual([]);
  await reason.fill("");
  await reason.focus();
  await page.keyboard.type("as asked, a sibling also counts");
  await page.keyboard.press("Enter");
  await expect(id(page)).toHaveText("hr-policy-dev-0314");
  expect(sent).toEqual([
    { path: "hr-policy-dev-0313/retire", body: { reason: "as asked, a sibling also counts" } },
  ]);
  await expect(tally(page)).toContainText("312 accepted, 1 retired, 587 still to read.");

  await page.keyboard.press("r");
  await expect(reason).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(reason).toHaveCount(0);
  expect(sent).toHaveLength(1);
});

test("keeps the reason box when R follows a decision at once", async ({ page }) => {
  const sent = posts(page);
  await page.goto(at);
  await expect(id(page)).toHaveText("hr-policy-dev-0313");
  const reason = page.getByRole("textbox", { name: "Why retire it?" });
  // Faster than a person, so a focus that arrives a frame late is caught every time.
  await page.evaluate(async () => {
    const press = (key: string) =>
      document.body.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
    press("s");
    await new Promise<void>((done) => queueMicrotask(done));
    await new Promise<void>((done) => setTimeout(done));
    press("r");
  });
  await expect(reason).toBeVisible();
  await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => setTimeout(done, 50))));
  await expect(reason).toBeFocused();
  await page.keyboard.type("a sibling also counts as asked");
  await expect(reason).toHaveValue("a sibling also counts as asked");
  expect(sent).toEqual([]);
});

test("asks to read again a question that changed, and doesn't count it", async ({ page }) => {
  await page.route(/-0313\/accept$/, (route) =>
    route.fulfill({ status: 409, json: { error: { code: "question_changed", message: "Changed." } } }),
  );
  await page.goto(at);
  await page.getByRole("button", { name: /^Accept/ }).click();
  await expect(page.getByRole("status")).toContainText("This question changed while you were reading it.");
  await expect(id(page)).toHaveText("hr-policy-dev-0313");
  await expect(tally(page)).toContainText("312 accepted");
});

test("says a failed save failed and stays on the question", async ({ page }) => {
  await page.route(/\/accept$/, (route) =>
    route.fulfill({ status: 500, json: { error: { code: "internal", message: "It could not be saved." } } }),
  );
  await page.goto(at);
  await expect(id(page)).toHaveText("hr-policy-dev-0313");
  await page.keyboard.press("a");
  await expect(page.getByRole("alert")).toHaveText("It could not be saved.");
  await expect(id(page)).toHaveText("hr-policy-dev-0313");
  await expect(tally(page)).toContainText("312 accepted");
});

test("reads on past the first page without a pause", async ({ page }) => {
  await page.goto(at);
  await expect(id(page)).toHaveText("hr-policy-dev-0313");
  for (let n = 314; n <= 340; n++) {
    await page.keyboard.press("s");
    await expect(id(page)).toHaveText(`hr-policy-dev-0${n}`);
  }
});

test("shows every word of a long question before it can be accepted", async ({ page }) => {
  const words = "and does it matter that I work night shifts on a rotating roster? ".repeat(12);
  await page.route(/\/questions\?state=waiting$/, async (route) => {
    const question = {
      question_id: "q-long",
      body_sha256: "a".repeat(64),
      text: `How long is bereavement leave, ${words}answer for both`,
      type: "lookup",
      origin: "written",
      as_of: null,
      asker_groups: [],
      expected: "4 days",
      evidence: [],
      state: "waiting",
      decided_by: null,
      decided_at: null,
      reason: null,
    };
    await route.fulfill({
      json: {
        questions: [question],
        next_cursor: null,
        waiting: 1,
        accepted: 0,
        retired: 0,
        out_of_reach: 0,
      },
    });
  });
  await page.goto(at);
  const heading = page.getByRole("heading", { level: 1 });
  await expect(heading).toContainText("answer for both");
  expect(await heading.evaluate((h) => h.scrollHeight - h.clientHeight)).toBeLessThanOrEqual(1);
});

test("says a quote that isn't in its document isn't there", async ({ page }) => {
  await page.route(/\/questions\?state=waiting$/, async (route) => {
    const question = {
      question_id: "q-1",
      body_sha256: "a".repeat(64),
      text: "How long is bereavement leave?",
      type: "lookup",
      origin: "written",
      as_of: null,
      asker_groups: [],
      expected: "4 days",
      evidence: [
        { document_id: "doc-leave", title: "Leave", version: "1", quote: "4 days of leave", found: false },
      ],
      state: "waiting",
      decided_by: null,
      decided_at: null,
      reason: null,
    };
    await route.fulfill({
      json: {
        questions: [question],
        next_cursor: null,
        waiting: 1,
        accepted: 0,
        retired: 0,
        out_of_reach: 0,
      },
    });
  });
  await page.goto(at);
  await expect(page.locator(".evidence-doc")).toContainText("These words are not in the document.");
  await page.keyboard.press("s");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("That is the end of the list.");
});

test.describe("as a member", () => {
  test.use({ role: "member" });

  test("may not read the questions", async ({ page }) => {
    await page.goto(at);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Your role doesn't allow this.");
    await expect(page.locator(".review")).toHaveCount(0);
  });
});
