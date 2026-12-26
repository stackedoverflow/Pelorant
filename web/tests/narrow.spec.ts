// On a phone, and with awkward text: nothing a person needs is dropped to make it fit.
import { expect, test } from "./served";

test.use({ viewport: { width: 390, height: 844 } });

test("keeps what tells rows apart and what to do next", async ({ page }) => {
  await page.goto("/d/hr/reports/alone-stopped");
  await expect(page.getByText("hr-policy-dev-0001")).toBeVisible();
  await expect(page.locator(".weak").getByText("Too few to judge").first()).toBeVisible();
  await expect(page.locator(".weak").getByText("Critical").first()).toBeVisible();
  await expect(page.locator("#checks").getByText("record-safety")).toBeVisible();
});

test("shows the start of a very long question in the recent list", async ({ page }) => {
  await page.goto("/d/hr/ask");
  const long = page.getByRole("link", { name: /rotating roster/ });
  await expect(long).toBeVisible();
  expect((await long.boundingBox())?.height).toBeLessThanOrEqual(61);
});

test.describe("as a member", () => {
  test.use({ role: "member" });

  test("keeps the two lines of a long error heading apart", async ({ page }) => {
    await page.goto("/d/hr/analytics");
    const title = page.getByRole("heading", { level: 1 });
    await expect(title).toHaveCSS("line-height", "36px");
  });
});
