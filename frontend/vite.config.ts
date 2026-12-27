/// <reference types="vitest/config" />
import { defineConfig } from "vite"
import react from "@vitejs/plugin-react"

// Dev server proxies API-ish routes to the fused Python service so
// `just frontend-dev` against `just http` behaves like production,
// where eco_mcp_app.http_app serves the built SPA itself.
export default defineConfig(({ mode }) => ({
  plugins: [react()],
  // The weight check reads it to tell a first visit's files from a route's lazy ones.
  build: { manifest: true },
  server: {
    port: 5173,
    // data/spa_routes.json sits above this root: it is shared with the Python
    // service, which reads it for robots.txt, the sitemap, and the crawl rules.
    fs: { allow: [".."] },
    proxy: {
      "/info": "http://localhost:4000",
      "/page-auth": "http://localhost:4000",
      "/auth": "http://localhost:4000",
      "/preview": "http://localhost:4000",
      // Only the jobs API proxies - /jobs itself is an SPA route and a
      // broader prefix here would shadow it in dev.
      "/jobs/api": "http://localhost:4000",
      "/replay/api": "http://localhost:4000",
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["src/test/setup.ts"],
    // `--mode weight` runs only the checks that read a finished dist/.
    ...(mode === "weight" && { include: ["src/test/**/*.weight.ts"] }),
  },
}))
