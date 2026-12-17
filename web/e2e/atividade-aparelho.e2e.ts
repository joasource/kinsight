import { assentar, celular, expect, test } from "./apoio";

// Atividade do aparelho sobre o caso à parte com um UFDR sintético só de registros de atividade (``_caso_aparelho``): desligamento
// repetido por dois modelos (conta uma vez), usos de app em dois dias, uma janela de rede em roaming e um intervalo sem uso.
test("Atividade do aparelho: resumo, avisos, filtro por grupo e por app, rede e lacunas", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("kinsight.caso", "retorno-aparelho"));
  await page.goto("/atividade-aparelho");
  await assentar(page);
  const main = page.locator("main");
  await expect(main.getByRole("heading", { name: "Atividade do aparelho" })).toBeVisible();
  await expect(main.getByText("silêncio não prova que o aparelho estava parado")).toBeVisible();
  await expect(main.getByText("Aberturas de app")).toBeVisible();
  const linha = main.getByRole("region", { name: "Linha do tempo do aparelho" });
  await expect(linha.getByText(/10 de 10/)).toBeVisible();
  // o desligamento vem por dois caminhos no relatório e fica uma linha só
  await linha.getByRole("button", { name: /Ligar e desligar/ }).click();
  await expect(page).toHaveURL(/grupo=energia/);
  await expect(linha.getByText(/2 de 2/)).toBeVisible();
  await linha.getByRole("button", { name: "Tudo" }).click();
  await main.getByRole("button", { name: /exemplo\.mapa/ }).click();
  await expect(page).toHaveURL(/app=com\.exemplo\.mapa/);
  await expect(linha.getByText(/1 de 1/)).toBeVisible();
  await expect(main.getByText("roaming")).toBeVisible();
  await expect(main.getByText(/Nenhum intervalo desse tamanho|24,5 h|1 dias/).first()).toBeVisible();
  if (!celular(page)) await page.screenshot({ path: "test-results/atividade-aparelho.png", fullPage: true });
});

test("Atividade do aparelho: a página rola até o fim (Lacunas)", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("kinsight.caso", "retorno-aparelho"));
  await page.setViewportSize({ width: 1366, height: 500 });
  await page.goto("/atividade-aparelho");
  await assentar(page);
  const lacunas = page.locator("main").getByRole("heading", { name: "Lacunas" });
  // a página rola por dentro (o main corta o excesso): sem isso a parte de baixo ficava inalcançável
  const rolagem = page.getByTestId("atividade-aparelho");
  await rolagem.evaluate((el) => (el.scrollTop = el.scrollHeight));
  expect(await rolagem.evaluate((el) => el.scrollTop)).toBeGreaterThan(0);
  await expect(lacunas).toBeInViewport();
});
