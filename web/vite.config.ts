import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// `npm run dev`: dashboard on http://localhost:5173 with live reload, API calls forwarded to
// `python -m marketstrategyboard serve` on port 8000.
// `npm run build`: writes the finished dashboard into the Python package (marketstrategyboard/static),
// so `python -m marketstrategyboard serve` serves it directly and buyers never need Node.
export default defineConfig({
  plugins: [react()],
  // Plotly (~1.2 MB) is its own chunk, loaded only when a chart first opens, so the dashboard
  // itself stays small. The limit is raised so that expected chunk doesn't warn on every build.
  build: { outDir: "../marketstrategyboard/static", emptyOutDir: true, chunkSizeWarningLimit: 1300 },
  server: { port: 5173, proxy: { "/api": "http://127.0.0.1:8000" } },
});
