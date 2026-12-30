import { readFileSync } from "node:fs";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The build goes into the Python package, which serves it. `npm run dev` passes API calls on to a running `rpa serve`.
export default defineConfig({
  base: "./",
  plugins: [react(), {
    name: "include-licenses",
    generateBundle() {
      this.emitFile({ type: "asset", fileName: "licenses.txt", source: readFileSync("public/licenses.txt") });
    },
  }],
  build: { copyPublicDir:false, outDir: "../src/rpa/static", emptyOutDir: true, assetsInlineLimit: 0 },
  preview:{port:5630},
  server: { port:5630, strictPort:true, proxy: { "/v1": "http://127.0.0.1:8000" } },
});
