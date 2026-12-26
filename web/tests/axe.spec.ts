import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { expect, test } from "./served";

const PAGES = [
  "/reports/ready",
  "/reports/rejected",
  "/reports/rolled_back",
  "/reports/inconclusive",
  "/reports/running",
  "/reports/not_calibrated",
  "/reports/stopped",
  "/reports/ready?view=table",
  "/reports/rejected?row=unanswerable",
  "/reports/rejected?row=unanswerable&q=fixture-0137",
];

async function check(page: Page, path: string) {
  await page.goto(path);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  const { violations } = await new AxeBuilder({ page }).analyze();
  expect(
    violations.map(
      (v) => `${v.id}: ${v.nodes.map((n) => `${n.target.join(" ")} ${n.any[0]?.message}`).slice(0, 3)}`,
    ),
    path,
  ).toEqual([]);
}

for (const [name, theme, contrast] of [
  ["light", "light", false],
  ["dark", "dark", false],
  ["high contrast", "light", true],
  ["dark high contrast", "dark", true],
] as const) {
  test(`has no axe violations in ${name}`, async ({ page }) => {
    await page.addInitScript(
      (value) => localStorage.setItem("pelorant-appearance", value),
      JSON.stringify({ theme, contrast }),
    );
    for (const path of PAGES) await check(page, path);
  });
}

test("has no axe violations on a phone, with the sheet and command menu", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await check(page, "/reports/rejected");
  await check(page, "/reports/rejected?row=unanswerable");
  await page.goto("/reports/ready");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await page.keyboard.press("ControlOrMeta+k");
  await expect(page.getByRole("searchbox")).toBeVisible();
  const { violations } = await new AxeBuilder({ page }).analyze();
  expect(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" "))}`)).toEqual([]);
});
