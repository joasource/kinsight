import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import "./index.css";
import "./lib/preferencias";
import { AuthProvider } from "./lib/auth";
import App from "./App";

const qc = new QueryClient({
  defaultOptions: {
    // networkMode "always": o servidor é local/túnel; o "offline" do navegador (navigator.onLine) oscila e,
    // no padrão "online", pausava as gravações sem enviar nada (botão preso em "salvando").
    queries: { staleTime: 30_000, refetchOnWindowFocus: false, retry: 1, networkMode: "always" },
    mutations: { networkMode: "always" },
  },
});

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <QueryClientProvider client={qc}>
      <BrowserRouter>
        <AuthProvider>
          <App />
        </AuthProvider>
      </BrowserRouter>
    </QueryClientProvider>
  </React.StrictMode>,
);

// App instalado (PWA): o service worker só mostra um aviso quando não há conexão; não guarda dados do caso.
// Só existe em HTTPS ou 127.0.0.1 (pelo IP da rede o navegador não oferece).
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => void navigator.serviceWorker.register("/sw.js").catch(() => undefined));
}

// Páginas sob demanda (App.tsx) e kinsight atualizado com a página aberta: o código carregado aponta para arquivos
// do build anterior, que não existem mais (cada build troca os nomes). Recarrega para pegar o build novo, no máximo
// uma vez a cada 30 s para não entrar em laço se o arquivo faltar de verdade (aí ConteudoDaRota mostra o aviso).
window.addEventListener("vite:preloadError", (e) => {
  try {
    const chave = "kinsight-recarregou-pagina";
    if (Date.now() - Number(sessionStorage.getItem(chave) || 0) < 30_000) return;
    sessionStorage.setItem(chave, String(Date.now()));
  } catch {
    return;
  }
  e.preventDefault();
  location.reload();
});
