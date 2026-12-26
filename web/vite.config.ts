import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";
import { fixtureApi } from "./fixtures/api/dev.ts";

const real = process.env.ASSAY_API === "real";

export default defineConfig({
  plugins: [react(), ...(real ? [] : [fixtureApi()])],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    ...(real && {
      proxy: {
        "/api": {
          target: process.env.ASSAY_PLATFORM ?? "http://127.0.0.1:58001",
          rewrite: (path: string) => path.slice(4),
        },
        "/v1": process.env.ASSAY_GATEWAY ?? "http://127.0.0.1:58088",
      },
    }),
  },
  preview: { host: "127.0.0.1", port: 4173, strictPort: true },
  test: { include: ["src/**/*.test.{ts,tsx}"] },
});
