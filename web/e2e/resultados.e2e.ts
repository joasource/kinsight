import { assentar, celular, expect, test } from "./apoio";

// Levar resultados entre computadores, do começo ao fim: exportar daqui, a prévia de um pacote de outro computador
// (gerado pelo servidor_e2e, com um conflito e um vetor de voz novo) e a importação.
const PACOTE = "e2e/.sessao/resultados.zip"; // relativo à pasta web/, onde o servidor roda

async function abrirJanela(page: import("@playwright/test").Page) {
  await page.goto("/fontes");
  await assentar(page);
  await page.getByRole("button", { name: /Levar resultados/ }).click();
  await expect(page.getByText("Levar resultados entre computadores", { exact: true })).toBeVisible();
}

async function emCaixa(page: import("@playwright/test").Page, alvo: import("@playwright/test").Locator) {
  // nada fica cortado ou vaza para o lado: a janela cabe na largura da tela (PC e 500 px)
  const largura = page.viewportSize()!.width;
  const caixa = await alvo.boundingBox();
  expect(caixa).not.toBeNull();
  expect(caixa!.x).toBeGreaterThanOrEqual(0);
  expect(caixa!.x + caixa!.width).toBeLessThanOrEqual(largura + 1);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
}

test("Central: a base do IPED abre pela etapa de transcrição", async ({ page }) => {
  await page.goto("/processamento");
  await assentar(page);
  await page.getByRole("button", { name: "Mais ações: Transcrição dos áudios" }).click();
  await page.getByRole("menuitem", { name: "Base do IPED…" }).click();
  await emCaixa(page, page.getByTestId("campo-base-iped"));
  await expect(page.getByTestId("previa-base-iped")).toContainText("Escolha o arquivo");
});

test("Resultados: exportar daqui gera o pacote", async ({ page }) => {
  await abrirJanela(page);
  await page.getByRole("button", { name: "Exportar", exact: true }).click();
  await expect(page).toHaveURL(/\/tarefas\/\d+/);
  await expect(
    page
      .getByText(/Exportar resultados da análise/)
      .filter({ visible: true })
      .first(),
  ).toBeVisible();
  await expect(
    page
      .getByText(/resultados-caso-e2e-.*\.zip/)
      .filter({ visible: true })
      .first(),
  ).toBeVisible({ timeout: 30_000 });
});

test("Resultados: a prévia mostra os conflitos com o alvo e o título dos domínios", async ({ page }) => {
  await abrirJanela(page);
  await page.getByRole("button", { name: /Importar para cá/ }).click();
  await page.getByTestId("campo-pacote").getByRole("textbox").fill(PACOTE);
  const previa = page.getByTestId("previa-resultados");
  const exemplos = page.getByTestId("conflitos-exemplos");
  await expect(exemplos).toBeVisible({ timeout: 30_000 });
  await expect(exemplos).toContainText(/Transcrições: item .* — versão whisper:large-v3/);
  await expect(previa).toContainText("Conflito = ");
  await expect(previa).not.toContainText("mesma versão existe aqui com texto diferente");
  await expect(previa.getByText("Transcrições:", { exact: false }).first()).toBeVisible(); // título, não a chave
  await expect(previa).not.toContainText(/\btranscricoes\b/);
  await emCaixa(page, previa);
  await previa.screenshot({ path: `e2e/.resultados/previa-resultados-${celular(page) ? "celular" : "pc"}.png` });
});

test("Resultados: importar mescla o pacote e avisa o que rodar depois", async ({ page }) => {
  test.skip(celular(page), "grava no caso; uma vez basta (o celular só repetiria a importação)");
  await abrirJanela(page);
  await page.getByRole("button", { name: /Importar para cá/ }).click();
  await page.getByTestId("campo-pacote").getByRole("textbox").fill(PACOTE);
  await expect(page.getByTestId("conflitos-exemplos")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("aviso-agrupar")).toContainText("Agrupar vozes");
  await page.locator(".k-modal").getByRole("button", { name: "Importar", exact: true }).click();
  await expect(page).toHaveURL(/\/tarefas\/\d+/);
  await expect(
    page
      .getByText(/Importar resultados da análise/)
      .filter({ visible: true })
      .first(),
  ).toBeVisible();
  await expect(
    page
      .getByText(/Agrupar vozes/)
      .filter({ visible: true })
      .first(),
  ).toBeVisible({ timeout: 30_000 });
});
