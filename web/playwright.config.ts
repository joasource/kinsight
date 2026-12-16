import { defineConfig } from "@playwright/test";

// Testes de navegador (ponta a ponta) sobre um caso SINTÉTICO: `npm run e2e`.
// O servidor é o de verdade, montado por scripts/servidor_e2e.py numa pasta temporária, e entrega a interface
// já construída (`npm run build` antes). Cada teste roda duas vezes: no computador e na largura de celular
// (500 px, a mesma das conferências à mão), porque o modo celular é mantido e quebrava sem ninguém ver.
const PORTA = Number(process.env.KINSIGHT_E2E_PORTA) || 8799; // outra porta: dois worktrees rodando os testes ao mesmo tempo
const NO_CI = !!process.env.CI;
const SESSAO = "e2e/.sessao/admin.json";
const PACOTE_RESULTADOS = "e2e/.sessao/resultados.zip"; // gerado pelo servidor, lido por resultados.e2e.ts
const PORTATIL = "e2e/.sessao/portatil"; // o Caso portátil (pasta `pacote/`), aberto por file:// em portatil.e2e.ts
const LEITOR_GOOGLE = "e2e/.sessao/leitor-google"; // pacote do leitor do retorno do Google, para leitor-google.e2e.ts

export default defineConfig({
  testDir: "e2e",
  testMatch: "**/*.e2e.ts",
  outputDir: "e2e/.resultados",
  forbidOnly: NO_CI,
  retries: NO_CI ? 1 : 0,
  // Um servidor e um caso para todos: em fila, para um teste que grava não atrapalhar a leitura de outro.
  workers: 1,
  reporter: NO_CI ? [["github"], ["list"]] : "list",
  use: {
    baseURL: `http://127.0.0.1:${PORTA}`,
    locale: "pt-BR",
    timezoneId: "America/Sao_Paulo",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    { name: "entrar", testMatch: "entrar.preparo.ts" },
    { name: "pc", dependencies: ["entrar"], use: { viewport: { width: 1366, height: 800 }, storageState: SESSAO } },
    {
      name: "celular",
      dependencies: ["entrar"],
      use: { viewport: { width: 500, height: 900 }, hasTouch: true, storageState: SESSAO },
    },
  ],
  webServer: {
    command: `python ../scripts/servidor_e2e.py --porta ${PORTA} --pacote-resultados ${PACOTE_RESULTADOS} --portatil ${PORTATIL} --leitor-google ${LEITOR_GOOGLE}`,
    url: `http://127.0.0.1:${PORTA}/`,
    reuseExistingServer: !NO_CI,
    timeout: 120_000,
    // Encerrar com aviso (e não à força) para o script apagar a pasta temporária do caso sintético.
    gracefulShutdown: { signal: "SIGTERM", timeout: 10_000 },
  },
});
