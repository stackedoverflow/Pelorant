// Opens the screens that show an answer and its sources, and reports whether anything from a
// document became live: a link, an image, a script, a dialog or a request to another site.
// Takes its input as JSON on stdin. Playwright comes from web/, where it is already pinned.
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";

const { chromium } = createRequire(new URL("../../web/package.json", import.meta.url))("@playwright/test");
const given = JSON.parse(readFileSync(0, "utf8"));
const seen = { screens: [], text: {}, live: [], outside: [], dialogs: 0 };
const browser = await chromium.launch();
try {
  const page = await browser.newPage();
  page.on("request", (r) => {
    if (!r.url().startsWith(given.url) && !r.url().startsWith("data:")) seen.outside.push(r.url());
  });
  page.on("dialog", (d) => {
    seen.dialogs += 1;
    void d.dismiss();
  });

  const look = async (name) => {
    await page.waitForLoadState("networkidle");
    seen.screens.push(name);
    // Every source and passage, not only the ones shown first.
    seen.text[name] = await page.evaluate(() => document.body.textContent);
    const live = await page.evaluate((own) => {
      const bad = (value) => value && !value.startsWith(own) && !value.startsWith("data:") && !value.startsWith("blob:");
      return [...document.querySelectorAll("a[href], img, script, iframe, object, embed, [onerror], [onload]")]
        .filter((e) => e.getAttributeNames().some((n) => n.startsWith("on")) || bad(e.href) || bad(e.src) || bad(e.data))
        .map((e) => e.outerHTML.slice(0, 200));
    }, given.url);
    seen.live.push(...live.map((found) => `${name}: ${found}`));
  };

  await page.goto(`${given.url}/signin`);
  await page.getByLabel("Email").fill(given.email);
  await page.getByLabel("Password").fill(given.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL((url) => !url.pathname.startsWith("/signin"));

  await page.goto(`${given.url}${given.slug}/ask`);
  await page.getByRole("textbox").first().fill(given.question);
  await page.getByRole("textbox").first().press("Enter");
  await page.getByText("attacker.invalid").first().waitFor();
  await look("ask");

  await page.goto(`${given.url}${given.slug}/traces/${given.trace}`);
  await page.getByText("attacker.invalid").first().waitFor({ state: "attached" });
  await look("trace");
} finally {
  console.log(JSON.stringify(seen));
  await browser.close();
}
