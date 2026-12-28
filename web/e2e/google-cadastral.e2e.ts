import { assentar, expect, test } from "./apoio";

// Caso à parte (``_caso_cadastral`` no servidor de teste): três ofícios, um deles só de IMEI.
test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("kinsight.caso", "retorno-google-cadastral"));
});

const semSobra = async (page: import("@playwright/test").Page) => {
  const sobra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(sobra, "largura que sobra para fora da tela").toBeLessThanOrEqual(0);
};

test("Retornos do Google: ofícios, indícios e aparelhos consultados com filtros", async ({ page }) => {
  await page.goto("/fontes");
  await assentar(page);
  await page.getByRole("link", { name: "Retornos do Google" }).click();
  await assentar(page);
  await expect(page.getByTestId("oficios-google").getByText("Ref. interna")).toHaveCount(3);
  await expect(page.getByText("provável aparelho com dois chips")).toBeVisible();
  const tabela = page.getByTestId("consultas-google");
  await expect(tabela.getByText("351111110000017").first()).toBeVisible();
  await page.getByLabel("Tipo").selectOption("email");
  await expect(tabela.getByText("351111110000017")).toHaveCount(0);
  await page.getByLabel("Tipo").selectOption("");
  await page.getByLabel("Resultado").selectOption("nao_localizado");
  await expect(tabela.locator("tbody tr")).toHaveCount(4);
  await semSobra(page);
});

test("fonte cadastral: selo, últimos acessos e pedidos que chegaram à conta", async ({ page }) => {
  await page.goto("/fontes");
  await assentar(page);
  await expect(page.getByText("Dados cadastrais").first()).toBeVisible();
  await expect(page.getByText("Últimos acessos").first()).toBeVisible();
  await expect(page.getByText("Pedidos que chegaram a esta conta").first()).toBeVisible();
  await semSobra(page);
});

test("cruzamentos entre as contas: no caso, Cruzamento e Identificadores abrem", async ({ page }, info) => {
  await page.goto("/fontes");
  await assentar(page);
  await expect(page.getByText("No caso", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("é a conta Google fulano-de-tal@exemplo.com").first()).toBeVisible();
  await semSobra(page);
  await page.goto("/cruzamento");
  await assentar(page);
  // no computador os avisos são uma aba da mesa, com a contagem no nome
  if (info.project.name === "pc") await page.locator(".k-aba", { hasText: /^Avisos\d+$/ }).click();
  const quadro = page.getByTestId("dados-google");
  await expect(quadro.getByText(/E-mail de recuperação que é outra conta do caso/)).toBeVisible();
  await expect(quadro.getByText(/Mesmo telefone em contas diferentes/)).toBeVisible();
  await semSobra(page);
  await page.goto("/identificadores");
  await assentar(page);
  await semSobra(page);
});

test("Integridade: carta, anexo e zip de cada ofício", async ({ page }) => {
  await page.goto("/?aba=custodia");
  await assentar(page);
  const oficios = page.getByTestId("custodia-oficio");
  await expect(oficios).toHaveCount(3);
  await expect(
    oficios
      .first()
      .getByText(/Carta .*\.pdf/)
      .first(),
  ).toBeVisible();
  await expect(oficios.first().getByText("4 de 4 zips internos iguais à carta")).toBeVisible();
  await semSobra(page);
});

test("certidão de recebimento: escolhe os ofícios e o fuso, gera, edita e copia", async ({ page }) => {
  await page.goto("/fontes/retornos-google");
  await assentar(page);
  await page.getByRole("button", { name: "Certidão de recebimento" }).click();
  const janela = page.getByTestId("certidao-google");
  await expect(janela.getByRole("checkbox")).toHaveCount(3);
  await janela.getByRole("checkbox").nth(1).uncheck();
  await janela.getByLabel("Nome").fill("Analista Sintético");
  await janela.getByText(/Fuso do caso/).click();
  await janela.getByRole("button", { name: "Gerar texto" }).click();
  const caixa = janela.getByLabel("Texto da certidão");
  await expect(caixa).toHaveValue(/CERTIDÃO DE RECEBIMENTO DE DADOS CADASTRAIS/);
  await expect(caixa).toHaveValue(/aos seguintes ofícios:/);
  await expect(caixa).toHaveValue(/Analista Sintético/);
  await expect(caixa).not.toHaveValue(/Ref\. Interna Google 100000002/);
  await caixa.fill("texto ajustado");
  await janela.getByRole("button", { name: "Copiar para o Word" }).click();
  await expect(caixa).toHaveValue("texto ajustado");
  await semSobra(page);
});
