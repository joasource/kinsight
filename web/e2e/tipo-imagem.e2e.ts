import { assentar, celular, expect, test } from "./apoio";

// O caso sintético tem uma imagem que a IA de visão classificou como comprovante e captura de tela (servidor_e2e.py).
const FILTRADO = /tipo_imagem=captura_de_tela/;
const LINHA = "Tipo de imagem (sugestão da IA): comprovante · captura de tela";

test("Explorador: filtrar por captura de tela e ver o tipo no item", async ({ page }) => {
  await page.goto("/explorar");
  await assentar(page);
  await page.getByRole("button", { name: "Filtros", exact: true }).click();
  const opcao = page.getByRole("button", { name: /^captura de tela/ });
  if (!(await opcao.isVisible())) await page.getByRole("button", { name: "Análise da IA" }).click();
  await opcao.click();
  await expect(page).toHaveURL(FILTRADO);
  await expect(page.getByRole("button", { name: "Tirar o filtro Tipo de imagem" })).toBeVisible();
  await assentar(page);
  await expect(page.locator("main").getByText(/^1 itens?$/)).toBeVisible();

  // Link direto para o item: abre a gaveta com a linha do tipo.
  const resposta = await page.request.get("/api/audios?tipo_imagem=captura_de_tela", { headers: { "X-Kinsight-Caso": "caso-e2e" } });
  const [item] = (await resposta.json()).itens;
  await page.goto(`/explorar?tipo_imagem=captura_de_tela&audio=${item.id}`);
  await assentar(page);
  await expect(page.getByText(LINHA)).toBeVisible();

  // O mesmo item está também no outro tipo.
  await page.goto("/explorar?tipo_imagem=comprovante");
  await assentar(page);
  await expect(page.locator("main").getByText(/^1 itens?$/)).toBeVisible();
});

test("Análise: a lista Tipo de imagem filtra e a aba do item mostra o tipo", async ({ page }) => {
  test.skip(celular(page), "a Análise é do computador");
  await page.goto("/analise");
  await assentar(page);
  const lista = page.getByText("Tipo de imagem (sugestão da IA)", { exact: true });
  if (!(await lista.isVisible())) await page.getByText("IA", { exact: true }).first().click();
  await expect(lista).toBeVisible();
  await page
    .getByRole("listitem")
    .filter({ hasText: /^captura de tela/ })
    .getByText("captura de tela")
    .click();
  await expect(page).toHaveURL(FILTRADO);
  await assentar(page);
  await page.getByText("foto do local", { exact: true }).click(); // a linha do único resultado
  await assentar(page);
  await page.getByRole("tab", { name: "IA do item" }).click();
  const chips = page.getByTitle("Tipo de imagem: sugestão da IA, confira com a imagem");
  await expect(chips.filter({ hasText: "comprovante" }).first()).toBeVisible();
  await expect(chips.filter({ hasText: "captura de tela" }).first()).toBeVisible();
});

test("Análise: exigir e excluir um tipo de imagem", async ({ page }) => {
  test.skip(celular(page), "a Análise é do computador");
  await page.goto("/analise");
  await assentar(page);
  const lista = page.getByText("Tipo de imagem (sugestão da IA)", { exact: true });
  if (!(await lista.isVisible())) await page.getByText("IA", { exact: true }).first().click();
  await expect(lista).toBeVisible();
  const linha = page.locator("main").getByText("foto do local", { exact: true });

  // A única imagem descrita é comprovante e captura de tela.
  // Na coluna estreita os botões só ocupam lugar com o mouse na linha.
  const opcao = (rotulo: RegExp) => page.getByRole("listitem").filter({ hasText: rotulo });
  await opcao(/^captura de tela/).hover();
  await page.getByRole("button", { name: "Exigir captura de tela" }).click();
  await expect(page).toHaveURL(/e_tipo_imagem=captura_de_tela/);
  await assentar(page);
  await expect(linha).toBeVisible();

  await opcao(/^comprovante/).hover();
  await page.getByRole("button", { name: "Excluir comprovante" }).click();
  await expect(page).toHaveURL(/nao_tipo_imagem=comprovante/);
  await assentar(page);
  await expect(linha).toHaveCount(0);
  await expect(lista).toBeVisible();
});
