import type { Page } from "@playwright/test";
import { assentar, expect, test, vigiar } from "./apoio";

// Dois casos sintéticos com chaves em comum (scripts/servidor_e2e.py, _casos_vizinhos). O servidor é dividido com os
// outros testes: decisão e chave ignorada são desfeitas no fim, e o "Caso E2E" fica fora da indexação.
const COMUM = "telefone:552781112222";
const foto = (page: Page, nome: string, inteira = false) =>
  page.screenshot({ path: test.info().outputPath(`${nome}.png`), fullPage: inteira, animations: "disabled" });
const semSobra = async (page: Page) =>
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), "largura que sobra para fora da tela").toBeLessThanOrEqual(0);

/** A página rola por dentro: estica a janela para a foto pegar tudo. */
async function fotoDaPagina(page: Page, nome: string) {
  const antes = page.viewportSize()!;
  const altura = await page
    .locator("main .overflow-y-auto")
    .first()
    .evaluate((e) => e.scrollHeight);
  await page.setViewportSize({ width: antes.width, height: Math.min(4000, altura + 200) });
  await foto(page, nome);
  await page.setViewportSize(antes);
}

test("cruzamento entre casos: lista, provas, abrir no caso, decidir, ignorar e estado vazio", async ({ page, context }) => {
  await page.goto("/entre-casos");
  await assentar(page);
  await expect(page.locator('[data-caso="vizinho-alfa"]')).toContainText("participa");
  await expect(page.locator('[data-caso="caso-e2e"]')).toContainText("sem autorização");
  const chave = page.locator(`[data-chave="${COMUM}"]`);
  await expect(chave).toContainText("conversou com");
  await expect(chave).toContainText("Vizinho Beta");
  await semSobra(page);
  await fotoDaPagina(page, "lista");

  await chave.getByRole("button", { name: "Ver provas" }).click();
  const janela = page.locator(".k-modal");
  await expect(janela.locator('[data-bloco="vizinho-alfa"]')).toContainText(/#\d+/);
  await expect(janela).toContainText("SHA-256");
  await expect(page).toHaveURL(/chave=telefone/);
  await foto(page, "detalhe");

  // Abrir no caso: aba nova no caso da prova, sem trocar o caso desta.
  const lembrado = await page.evaluate(() => localStorage.getItem("kinsight.caso"));
  const [aba] = await Promise.all([
    context.waitForEvent("page"),
    janela.locator('[data-bloco="vizinho-beta"]').getByRole("link", { name: "Abrir no caso" }).first().click(),
  ]);
  const problemas = vigiar(aba);
  await assentar(aba);
  await expect(aba).toHaveURL(/audio=\d+/);
  expect(await aba.evaluate(() => [sessionStorage.getItem("kinsight.caso.aba"), localStorage.getItem("kinsight.caso")])).toEqual(["vizinho-beta", lembrado]);
  await expect(aba.getByText("o CPF é 529.982.247-25", { exact: false }).first()).toBeVisible();
  await foto(aba, "no-caso");
  expect(problemas).toEqual([]);
  await aba.close();

  const par = janela.locator('[data-par="vizinho-alfa,vizinho-beta"]');
  await par.getByRole("textbox").fill("Mesmo interlocutor nos dois");
  await par.getByRole("button", { name: "Confirmar" }).click();
  await expect(par).toContainText("Confirmado pelo analista: Mesmo interlocutor nos dois");
  await par.scrollIntoViewIfNeeded();
  await foto(page, "detalhe-decisao");
  await par.getByRole("button", { name: "Desfazer" }).click();
  await expect(par.getByRole("button", { name: "Confirmar" })).toBeVisible();

  await janela.getByRole("button", { name: "Ignorar em todos os casos" }).click();
  await janela.getByRole("textbox", { name: "Motivo para ignorar" }).fill("Número de teste do órgão");
  await janela.getByRole("button", { name: "Ignorar", exact: true }).click();
  await expect(janela).toContainText("Ignorada em todos os casos");
  await janela.getByRole("button", { name: "Fechar" }).click();
  await expect(chave).toHaveCount(0);

  await page.getByRole("button", { name: "Chaves ignoradas" }).click();
  await expect(janela).toContainText("Número de teste do órgão");
  await foto(page, "ignorados");
  await janela.getByRole("button", { name: "Deixar de ignorar" }).click();
  await expect(janela).toContainText("Nenhuma chave ignorada");
  await janela.getByRole("button", { name: "Fechar" }).click();
  await expect(chave).toBeVisible();

  await page.getByRole("textbox", { name: "Onde aparece" }).fill("529.982.247-25");
  await page.getByRole("button", { name: "Procurar" }).click();
  await expect(janela.locator('[data-detalhe="cpf:52998224725"]')).toContainText("citado em mensagem");
  await janela.getByRole("button", { name: "Fechar" }).click();

  await page.locator("#cruzar-vizinho-beta").uncheck();
  await expect(page.getByText("Ainda não há o que cruzar")).toBeVisible();
  await expect(page).toHaveURL(/fora=vizinho-beta/);
  await semSobra(page);
  await fotoDaPagina(page, "vazio");
  await page.locator("#cruzar-vizinho-beta").check();

  // Só os dois vizinhos: indexar o "Caso E2E" mudaria o que os outros testes esperam dele.
  for (const caixa of await page.locator("[data-caso]:not([data-caso^=vizinho]) input[type=checkbox]").all()) await caixa.uncheck();
  await page.getByRole("button", { name: "Atualizar índice (2)" }).click();
  await expect(page.getByText("Índice atualizado.")).toBeVisible({ timeout: 30_000 });
  await assentar(page);
  await expect(chave).toBeVisible();
});

test("link para um caso sem acesso mostra o aviso e fica no caso anterior", async ({ page }) => {
  await page.goto("/entre-casos?caso=nao-existe");
  await assentar(page);
  await expect(page.getByRole("alert")).toContainText("não existe ou você não tem acesso");
  await expect(page).not.toHaveURL(/caso=/);
  await expect(page.locator('[data-caso="vizinho-alfa"]')).toBeVisible();
});
