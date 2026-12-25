import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { Markdown } from "./Markdown";

it("places a claim by code points, past characters that take two units", () => {
  const text = "🎉🎉 Three days.";
  const start = [...text].indexOf("T");
  const html = renderToStaticMarkup(
    <Markdown
      text={text}
      marks={[{ start, end: start + 5, render: (c, key) => <mark key={key}>{c}</mark> }]}
    />,
  );
  expect(html).toContain("<mark>Three</mark>");
});
