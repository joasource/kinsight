import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { fileURLToPath, URL } from "node:url";

// Caso portátil: o mesmo React da interface, mas num bundle ÚNICO e CLÁSSICO (IIFE) que abre por file://, sem servidor.
// Navegador não carrega módulo ES (nem faz fetch) de um arquivo local; por isso um só .js, sem import dinâmico em
// pedaços, e a tag sem type="module"/crossorigin (plugin abaixo).
function scriptClassico() {
  return {
    name: "portatil-script-classico",
    enforce: "post",
    // O esbuild deixa auxiliares `var` fora do IIFE do Rollup e eles viravam globais (um colidiu com window.K).
    generateBundle(_opcoes, pacote) {
      for (const arq of Object.values(pacote)) if (arq.type === "chunk" && arq.isEntry) arq.code = `(()=>{${arq.code}\n})();`;
    },
    transformIndexHtml(html) {
      return html.replace(/<script type="module" crossorigin/g, "<script defer").replace(/<link rel="stylesheet" crossorigin/g, '<link rel="stylesheet"');
    },
  };
}

export default defineConfig({
  base: "./",
  publicDir: false, // ícones e manifesto do app instalável não fazem parte do pacote
  plugins: [react(), tailwindcss(), scriptClassico()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  build: {
    // Dentro do pacote Python (como api/static, fora do git): o exportador copia daqui o visualizador para cada pacote.
    outDir: process.env.PORTATIL_SAIDA ?? "../src/kinsight/export/portatil/web",
    emptyOutDir: true,
    chunkSizeWarningLimit: 5000,
    modulePreload: false,
    assetsInlineLimit: (arquivo) => (/\.woff2?$/.test(arquivo) ? false : undefined),
    rollupOptions: {
      input: fileURLToPath(new URL("./portatil.html", import.meta.url)),
      output: {
        format: "iife",
        inlineDynamicImports: true,
        entryFileNames: "app/portatil.js",
        assetFileNames: "app/[name][extname]",
      },
    },
  },
});
