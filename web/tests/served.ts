// What the services would say, answered in the browser from web/fixtures. The build under test
// holds no example data, so every request for it is met here.
import { readFileSync } from "node:fs";
import { test as base, expect } from "@playwright/test";
import { frame, type Role, server } from "../fixtures/api/serve.ts";

export const test = base.extend<{ signedIn: boolean; role: Role; standIn: boolean; served: undefined }>({
  signedIn: [true, { option: true }],
  role: ["domain_owner", { option: true }],
  standIn: [false, { option: true }],
  served: [
    async ({ context, signedIn, role, standIn }, use) => {
      const handle = server({ signedIn, role, standIn });
      await context.route(/^[^?]*\/fixtures\/report\/[\w-]+\.json$/, (route) => {
        const name = new URL(route.request().url()).pathname.split("/").pop() as string;
        const file = new URL(`../fixtures/report/${name}`, import.meta.url);
        return route.fulfill({ contentType: "application/json", body: readFileSync(file, "utf8") });
      });
      await context.route(/^https?:\/\/[^/]+\/(api|v1)\//, (route) => {
        const request = route.request();
        const reply = handle(request.method(), request.url(), request.postData());
        if (reply.png) return route.fulfill({ contentType: "image/png", body: reply.png });
        return route.fulfill({
          status: reply.status,
          headers: reply.headers ?? {},
          contentType: reply.events ? "text/event-stream" : "application/json",
          body: reply.events
            ? reply.events.map(frame).join("")
            : reply.body === undefined
              ? ""
              : JSON.stringify(reply.body),
        });
      });
      await use(undefined);
    },
    { auto: true },
  ],
});

export { expect };
