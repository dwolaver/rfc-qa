import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// In development the page is served by Vite and the API by rfc-serve on its default address, so the
// page's relative /api URLs reach the API as they do when rfc-serve serves the built page.
export default defineConfig({
  plugins: [react()],
  // The build writes the name, version and licence of each package bundled into the page to
  // licenses.txt, which rfc-serve serves with it.
  build: { license: { fileName: "licenses.txt" } },
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    restoreMocks: true,
    unstubGlobals: true,
  },
});
