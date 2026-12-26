// Follows every link on every screen as each role. A link a role is shown must open: the examples
// refuse what the platform refuses, so a refusal here is one a person would have met.
import type { Page } from "@playwright/test";
import { expect, test } from "./served";

/** One address stands for all others of its shape, so the walk ends. */
const shape = (href: string) => {
  const url = new URL(href, "http://walk");
  const path = url.pathname.replace(
    /\/(traces|releases|reports|documents)\/[^/]+/,
    (_, kind: string) => `/${kind}/:id`,
  );
  return `${path}?${[...url.searchParams.keys()].sort().join("&")}`;
};

async function walk(page: Page) {
  const refused: string[] = [];
  let at = "/";
  page.on("response", (r) => {
    const path = new URL(r.url()).pathname;
    if (r.status() >= 400 && /^\/(api|v1)\//.test(path) && path !== "/api/session/refresh")
      refused.push(`${at} asked for ${path} and got ${r.status()}`);
  });
  const queue = ["/"];
  const seen = new Map<string, number>([[shape("/"), 1]]);
  while (queue.length > 0) {
    at = queue.shift() as string;
    await page.goto(at);
    await page.getByRole("heading", { level: 1 }).first().waitFor();
    await page.waitForLoadState("networkidle");
    if (await page.locator("main.problem").count()) refused.push(`${at} shows an error`);
    const links = await page
      .locator('a[href^="/"]')
      .evaluateAll((all) => all.map((a) => a.getAttribute("href") as string));
    for (const href of links) {
      const key = shape(href);
      const times = seen.get(key) ?? 0;
      if (times >= 2 || queue.includes(href)) continue;
      seen.set(key, times + 1);
      queue.push(href);
    }
  }
  return { refused, shapes: [...seen.keys()].map((k) => k.split("?")[0] as string) };
}

const EVERYBODY = ["/d/hr/ask", "/d/hr/answers", "/d/hr/traces/:id", "/d/hr/documents/:id"];
const CHECKERS = ["/d/hr/releases/:id", "/d/hr/reports/:id", "/d/hr/analytics", "/d/hr/tests"];

const ROLES = [
  { role: "domain_owner", reaches: [...EVERYBODY, ...CHECKERS], never: [] },
  { role: "reviewer", reaches: [...EVERYBODY, ...CHECKERS], never: [] },
  { role: "member", reaches: EVERYBODY, never: CHECKERS },
] as const;

for (const { role, reaches, never } of ROLES) {
  test.describe(`as ${role}`, () => {
    test.use({ role });
    test("every link on every screen opens", async ({ page }) => {
      test.setTimeout(180_000);
      const { refused, shapes } = await walk(page);
      expect(refused).toEqual([]);
      // A walk that found nothing would pass for the wrong reason.
      expect(reaches.filter((path) => !shapes.includes(path))).toEqual([]);
      expect(never.filter((path) => shapes.includes(path))).toEqual([]);
    });
  });
}

test.describe("what a role may not do is not offered", () => {
  test.use({ role: "reviewer" });
  test("a reviewer is offered no download, upload or release action", async ({ page }) => {
    await page.goto("/d/hr/traces/t-answered");
    await expect(
      page.getByRole("heading", { level: 2, name: "What exactly was sent and stored?" }),
    ).toBeVisible();
    await expect(page.getByRole("button", { name: "Download with texts" })).toHaveCount(0);
    await page.goto("/d/hr/releases");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.getByRole("button", { name: /^(Promote|Roll back|Publish)/ })).toHaveCount(0);
  });
});
