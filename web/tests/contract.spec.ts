// Words for what the contract added: hidden documents, a check that failed after the gate run, a model
// that is no longer running, and who had read a sealed set.
import { readFileSync } from "node:fs";
import type { Page } from "@playwright/test";
import { alone } from "../fixtures/api/alone";
import { server } from "../fixtures/api/serve";
import { expect, test } from "./served";

async function read(path: string) {
  const found = server({ signedIn: true })("GET", path, null);
  return found.body as Record<string, unknown>;
}
const domain = "/api/organisations/org-halden/domains/domain-hr";

test("counts a release's hidden documents and never names them", async ({ page }) => {
  const release = await read(`${domain}/releases/rel-13`);
  await page.route(/domain-hr\/releases\/rel-13$/, (route) =>
    route.fulfill({ json: { ...release, manifest: { documents_hidden: 2 } } }),
  );
  await page.route(/domain-hr\/releases\/rel-13\/changes$/, (route) =>
    route.fulfill({ json: [{ path: "documents_hidden", before: null, after: "3" }] }),
  );
  await page.goto("/d/hr/releases/rel-13");
  await expect(page.locator("main .notice").first()).toContainText(
    "2 of its documents can't be shown to you",
  );
  await expect(page.getByRole("listitem").filter({ hasText: "Documents you can't open" })).toHaveText(
    "Documents you can't open3 changed, not named",
  );
  await expect(page.getByRole("heading", { name: "Documents, 3 changed" })).toBeVisible();
});

async function refusePromotion(page: Page, code: string, message: string) {
  const sent: unknown[] = [];
  await page.route(/\/releases\/rel-13\/promote$/, (route) => {
    sent.push(route.request().postDataJSON());
    return sent.length === 1
      ? route.fulfill({ status: 409, json: { error: { code, message } } })
      : route.fulfill({ status: 200, json: {} });
  });
  await page.goto("/d/hr/releases");
  await page.getByRole("button", { name: "Promote", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Promote", exact: true }).click();
  return { sent, dialog };
}

test("after a later failed check, promotes only without the gate and with a reason", async ({ page }) => {
  const { sent, dialog } = await refusePromotion(page, "check_failed_since", "A check failed.");
  await expect(dialog.getByRole("alert")).toContainText("its decision can't be used");
  await expect(dialog).not.toContainText("said promote");
  await dialog.getByRole("textbox", { name: "Why promote it without the gate?" }).fill("Fixed on the box");
  await dialog.getByRole("button", { name: "Promote without the gate" }).click();
  await expect(dialog).toHaveCount(0);
  expect(sent[1]).toEqual({ reason: "Fixed on the box" });
});

test("shows which model a release needs when it is no longer running", async ({ page }) => {
  const message = "That release needs the answer model small-1, but small-2 is running.";
  const { dialog } = await refusePromotion(page, "models_changed", message);
  await expect(dialog.getByRole("alert")).toHaveText(message);
  await expect(dialog.getByRole("textbox")).toHaveCount(0);
});

for (const [readers, said] of [
  [4, "4"],
  [undefined, "Not recorded"],
] as const) {
  test(`says who had read a sealed set before the run: ${said}`, async ({ page }) => {
    const { report } = alone("alone", "measured");
    const run = { ...report.run, test_set: "sealed", sealed_readers: readers, gate_changed: ["min_units"] };
    const config = { ...report.config, min_units: 200 };
    await page.route(/\/runs\/alone$/, (route) => route.fulfill({ json: { ...report, run, config } }));
    await page.goto("/d/hr/reports/alone");
    const measured = page.locator("#measured");
    await expect(measured).toContainText(`People who had read these sealed questions${said}`);
    await expect(measured).toContainText("Settings not built inFewest units: 200, not 100");
  });
}

for (const [should_refuse, said] of [
  [true, "answered what it should have declined"],
  [false, "declined with the evidence in hand"],
] as const) {
  test(`names a refusal mistake on the answer as the report does: ${said}`, async ({ page }) => {
    const trace = await read(`${domain}/traces/t-answered`);
    // Words no screen compares: only should_refuse says which mistake it was.
    const question_marking = {
      question_id: "q-1",
      expected: "refusal (the documents don't say)",
      should_refuse,
      verdict: "wrong",
      lost_at: "refusal",
    };
    await page.route(/domain-hr\/traces\/t-answered$/, (route) =>
      route.fulfill({ json: { ...trace, question_marking } }),
    );
    await page.goto("/d/hr/traces/t-answered");
    await expect(page.locator(".verdict-line")).toContainText(`Where it went wrong: ${said}.`);
  });
}

test("links a comparison to the two releases the run names", async ({ page }) => {
  const report = JSON.parse(
    readFileSync(new URL("../fixtures/report/rejected.json", import.meta.url), "utf8"),
  );
  await page.goto("/d/hr/reports/rejected");
  const links = page.locator(".release-links a");
  await expect(links).toHaveCount(2);
  await expect(links.first()).toHaveAttribute("href", `/d/hr/releases/${report.run.live_release}`);
  await expect(links.last()).toHaveAttribute("href", `/d/hr/releases/${report.run.candidate_release}`);
});
