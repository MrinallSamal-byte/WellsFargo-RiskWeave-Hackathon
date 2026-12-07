import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": "http://localhost:8080",
      "/health": "http://localhost:8080"
    }
  },
  build: {
    outDir: "dist",
    emptyOutDir: true,
    // The graph library (about 500 kB) loads only on the graph and review screens, never up front.
    chunkSizeWarningLimit: 600,
    rollupOptions: {
      output: {
        // Libraries change less often than the app: separate files cache across releases and load in parallel.
        manualChunks: {
          react: ["react", "react-dom", "react-router-dom", "@tanstack/react-query"],
          charts: ["recharts"],
          graph: ["cytoscape", "cytoscape-dagre", "dagre"]
        }
      }
    }
  }
});
