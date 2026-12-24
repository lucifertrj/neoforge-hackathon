import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The build goes into the Python package, which serves it. `npm run dev` passes API calls on to a running `rpa serve`.
export default defineConfig({
  base: "./",
  plugins: [react()],
  build: { outDir: "../src/rpa/static", emptyOutDir: true, assetsInlineLimit: 0 },
  server: { proxy: { "/v1": "http://127.0.0.1:8000" } },
});
