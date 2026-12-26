// The development server's stand-in for /api and /v1. PELORANT_API=real proxies to the services.
import type { Plugin } from "vite";
import { frame, server } from "./serve.ts";

export function fixtureApi(): Plugin {
  const handle = server();
  return {
    name: "pelorant-fixture-api",
    apply: "serve",
    configureServer(vite) {
      vite.middlewares.use((req, res, next) => {
        if (!req.url?.startsWith("/api/") && !req.url?.startsWith("/v1/")) return next();
        const parts: Buffer[] = [];
        req.on("data", (chunk: Buffer) => parts.push(chunk));
        req.on("end", async () => {
          const reply = handle(req.method ?? "GET", req.url ?? "/", Buffer.concat(parts).toString());
          res.statusCode = reply.status;
          for (const [k, v] of Object.entries(reply.headers ?? {})) res.setHeader(k, v);
          if (reply.events) {
            res.setHeader("content-type", "text/event-stream");
            for (const event of reply.events) {
              if (res.destroyed) return;
              res.write(frame(event));
              await new Promise((done) => setTimeout(done, 70));
            }
            return res.end();
          }
          if (reply.png) {
            res.setHeader("content-type", "image/png");
            return res.end(reply.png);
          }
          res.setHeader("content-type", "application/json");
          res.end(reply.body === undefined ? "" : JSON.stringify(reply.body));
        });
      });
    },
  };
}
