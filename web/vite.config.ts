/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { fileURLToPath, URL } from "node:url";

// Build vai direto para o pacote Python (servido pelo FastAPI).
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  build: {
    outDir: "../src/kinsight/api/static",
    emptyOutDir: true,
    chunkSizeWarningLimit: 1500,
    // Fonte nunca embutida no CSS: os recortes pequenos (< 4 kB) viravam `data:` e a política de segurança do
    // servidor (default-src 'self') os barrava, com erro no console em toda página. Como arquivo, passam.
    assetsInlineLimit: (arquivo) => (/\.woff2?$/.test(arquivo) ? false : undefined),
    rollupOptions: {
      output: {
        manualChunks: {
          echarts: ["echarts"],
          cytoscape: ["cytoscape", "cytoscape-fcose"],
          react: ["react", "react-dom", "react-router-dom", "@tanstack/react-query"],
        },
      },
    },
  },
  test: {
    // Horário fixo: as datas em UTC são mostradas no horário local.
    env: { TZ: "America/Sao_Paulo" },
    setupFiles: ["src/test/setup.ts"],
    restoreMocks: true,
    // Node 22+ tem um localStorage/sessionStorage globais próprios (experimental, sem --localstorage-file
    // sempre undefined); o vitest não sobrescreve uma chave que já existe em global, então sem isto o jsdom
    // nunca entra e localStorage.clear() quebra em todo teste que usa @vitest-environment jsdom.
    poolOptions: { forks: { execArgv: ["--no-experimental-webstorage"] } },
  },
  server: {
    port: 5173,
    proxy: { "/api": "http://127.0.0.1:8765" },
  },
});
