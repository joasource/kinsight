import { assentar, expect, test } from "./apoio";

// Caso à parte (``_caso_cadastral`` no servidor de teste): três ofícios, um deles só de IMEI.
test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("kinsight.caso", "caso-cadastral"));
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
  await expect(tabela.locator("tbody tr")).toHaveCount(3);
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

test("Integridade: carta, anexo e zip de cada ofício", async ({ page }) => {
  await page.goto("/");
  await assentar(page);
  await page.getByRole("tab", { name: "Integridade e custódia" }).click();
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
