// Draws the example document's page and records where each block sits on it, so the picture and
// the boxes agree. Run it again after changing the page: node fixtures/api/draw-page.mjs
import { writeFileSync } from "node:fs";
import { chromium } from "playwright";

const row = (cells, tag = "td") => `<tr>${cells.map((c) => `<${tag}>${c}</${tag}>`).join("")}</tr>`;
const html = `<style>
body{margin:0;padding:64px 72px;width:794px;height:1123px;box-sizing:border-box;background:#fff;color:#111;font:15px/1.5 Georgia,serif}
h1{font-size:26px;margin:0 0 18px}h2{font-size:18px;margin:26px 0 8px}table{border-collapse:collapse;width:100%;margin:12px 0}
td,th{border:1px solid #555;padding:6px 10px;text-align:left}p{margin:0 0 12px}small{color:#555}
</style>
<small data-b="other">Fictional document for the Pelorant demo</small>
<h1 data-b="heading">Expense policy</h1>
<p data-b="paragraph">This policy sets out what staff may claim when they travel or buy things for work. Claims are made within 30 days of the spend.</p>
<h2 data-b="heading">Meals and lodging</h2>
<p data-b="paragraph">Meals are paid back up to the daily limit for the city. Alcohol is never paid back.</p>
<table data-b="table">${row(["City", "Meals a day", "Hotel a night"], "th")}${row(["London", "£45", "£180"])}${row(["Leeds", "£35", "£110"])}<tr><td>Remote sites</td><td colspan="2">£35, lodging provided</td></tr></table>
<small data-b="caption">Table 1. Limits from 1 April 2026.</small>
<h2 data-b="heading">Approval</h2>
<p data-b="paragraph">A manager approves claims up to £500. Larger claims need the finance lead as well.</p>
<p data-b="paragraph">Claims without a receipt are refused, except for tolls and parking meters under £10.</p>`;

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 794, height: 1123 }, colorScheme: "light" });
await page.setContent(html);
const blocks = await page.$$eval("[data-b]", (all) =>
  all.map((el) => {
    const r = el.getBoundingClientRect();
    const mil = (v, whole) => Math.round((v * 1000) / whole);
    const text =
      el.tagName === "TABLE"
        ? [...el.rows].map((tr) => [...tr.cells].map((c) => c.textContent).join(" | ")).join("\n")
        : el.textContent;
    return {
      kind: el.dataset.b,
      text,
      box: [1, mil(r.left, 794), mil(r.top, 1123), mil(r.right, 794), mil(r.bottom, 1123)],
    };
  }),
);
await page.screenshot({ path: new URL("page1.png", import.meta.url).pathname });
writeFileSync(new URL("page1.json", import.meta.url), `${JSON.stringify(blocks, null, 1)}\n`);
await browser.close();
