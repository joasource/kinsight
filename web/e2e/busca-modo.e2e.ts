import type { Page } from "@playwright/test";
import { assentar, celular, expect, test } from "./apoio";

// O caso sintético não tem a busca por significado preparada (precisa do modelo local): aqui o /meta diz que tem, e a
// lista em modo Híbrida responde como o servidor com o Ollama desligado. O resto é o servidor de verdade.
async function comIndice(page: Page) {
  await page.route(/\/api\/meta(\?|$)/, async (rota) => {
    const r = await rota.fetch();
    await rota.fulfill({ response: r, json: { ...(await r.json()), busca_significado: true } });
  });
  await page.route(/\/api\/audios\?.*modo=hibrida/, (rota) => rota.fulfill({ status: 503, json: { detail: "Ollama indisponível" } }));
}

for (const [nome, caminho] of [
  ["Explorador", "/explorar"],
  ["Análise", "/analise"],
] as const) {
  test(`${nome}: com índice, a busca nova começa em Híbrida, dá a dica do OU e sai para Palavras se falhar`, async ({ page, problemas }) => {
    test.skip(celular(page) && nome === "Análise", "a Análise é do computador");
    await comIndice(page);
    await page.goto(caminho);
    await assentar(page);
    const caixa = page.getByPlaceholder(/Palavras-chave separadas por OU/);
    await caixa.fill("dinheiro");
    await expect(page).toHaveURL(/modo=hibrida/);
    const dica = page.getByText(/Dica: separe as palavras-chave por OU/);
    await expect(dica).toBeVisible();
    // a dica quebra em linhas: não pode alargar a página no celular
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
    await caixa.fill("dinheiro OU pix");
    await expect(dica).toHaveCount(0);
    await page.getByRole("button", { name: "Buscar só por palavras" }).click();
    await expect(page).toHaveURL(/modo=exata/);
    await expect(page.getByRole("radio", { name: "Palavras" })).toHaveAttribute("aria-checked", "true");
    await assentar(page);
    // o 503 acima é de propósito; qualquer outro problema continua reprovando
    const outros = problemas.filter((p) => p !== "HTTP 503 em /api/audios");
    problemas.splice(0, problemas.length, ...outros);
  });
}

test("Explorador: sem índice, a busca segue por palavras", async ({ page }) => {
  await page.goto("/explorar");
  await assentar(page);
  await page.getByPlaceholder(/Buscar na transcrição/).fill("dinheiro");
  await expect(page).toHaveURL(/q=dinheiro/);
  await expect(page).not.toHaveURL(/modo=/);
});

test("Personalizar: o modo inicial da busca se escolhe e fica gravado", async ({ page }) => {
  await page.goto("/personalizar");
  await assentar(page);
  const linha = page.locator("#listas");
  await expect(linha.getByText("Modo inicial da busca")).toBeVisible();
  const palavras = linha.getByRole("radio", { name: "Palavras", exact: true }).or(linha.getByRole("button", { name: "Palavras", exact: true }));
  const hibrida = linha.getByRole("radio", { name: "Híbrida", exact: true }).or(linha.getByRole("button", { name: "Híbrida", exact: true }));
  const gravou = () => page.waitForResponse((r) => r.url().includes("/api/preferencias/usuario") && r.request().method() === "PUT" && r.ok());
  let espera = gravou();
  await palavras.click();
  await espera;
  await comIndice(page);
  await page.goto("/explorar");
  await assentar(page);
  await page.getByPlaceholder(/Buscar na transcrição/).fill("dinheiro");
  await expect(page).toHaveURL(/q=dinheiro/);
  await expect(page).not.toHaveURL(/modo=/);
  // volta ao padrão: o usuário do teste é o mesmo dos outros
  await page.goto("/personalizar");
  await assentar(page);
  espera = gravou();
  await hibrida.click();
  await espera;
});
