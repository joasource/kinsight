import "./persistencia/inicial"; // antes de tudo: o localStorage da interface passa a ser o do pacote
import React from "react";
import ReactDOM from "react-dom/client";
import { HashRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import "../index.css";
import "../lib/preferencias";
import { AuthProvider } from "../lib/auth";
import { instalarAdaptador } from "./adaptador";
import { detectarAoVivo } from "./aoVivo";
import { armazemDoPacote } from "./persistencia/armazem";
import { hidratarMarcas } from "./persistencia/marcasArmazenadas";
import { hidratarTranscricoes } from "./persistencia/transcricoesArmazenadas";
import { lerManifesto } from "./manifesto";
import { reidratarMarcas } from "./servidor/revisaoLocal";
import AppPortatil from "./AppPortatil";

instalarAdaptador();

// Pacote com senha: o cofre (app/cofre.js) pede a senha e decifra os dados antes de a interface abrir.

const qc = new QueryClient({
  defaultOptions: { queries: { staleTime: Infinity, refetchOnWindowFocus: false, retry: 0, networkMode: "always" }, mutations: { networkMode: "always" } },
});

// O Leitor (outra aba do mesmo pacote) grava as mesmas marcações, adoção de marcador do analista inclusive: ao voltar para esta aba, relê o que
// foi guardado; senão a próxima marcação aqui gravaria o estado velho por cima.
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible")
    void reidratarMarcas()
      .then((mudou) => {
        if (mudou) void qc.invalidateQueries();
      })
      .catch(() => undefined);
});

(window.Cofre?.pronto ?? Promise.resolve())
  // o que a pessoa escolheu nas visitas anteriores: as escolhas da interface e, à parte, as marcações
  .then(() => detectarAoVivo())
  .then(() => armazemDoPacote()?.hidratar(lerManifesto()?.pacote_id ?? "sem-id"))
  .then(() => hidratarMarcas(lerManifesto()?.pacote_id ?? "sem-id", lerManifesto()?.caso_uid ?? null))
  .then(() => hidratarTranscricoes(lerManifesto()?.pacote_id ?? "sem-id", lerManifesto()?.caso_uid ?? null))
  .then(() =>
    ReactDOM.createRoot(document.getElementById("root")!).render(
      <React.StrictMode>
        <QueryClientProvider client={qc}>
          <HashRouter>
            <AuthProvider>
              <AppPortatil />
            </AuthProvider>
          </HashRouter>
        </QueryClientProvider>
      </React.StrictMode>,
    ),
  );
