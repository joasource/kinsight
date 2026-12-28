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

  // Abrir na conversa: aba nova no caso da prova, sem trocar o caso desta.
  const lembrado = await page.evaluate(() => localStorage.getItem("kinsight.caso"));
  const [aba] = await Promise.all([
    context.waitForEvent("page"),
    janela.locator('[data-bloco="vizinho-beta"]').getByRole("link", { name: "Abrir em Conversa" }).first().click(),
  ]);
  const problemas = vigiar(aba);
  await assentar(aba);
  await expect(aba).toHaveURL(/\/conversas\/\d+\?.*audio=\d+/);
  expect(await aba.evaluate(() => [sessionStorage.getItem("kinsight.caso.aba"), localStorage.getItem("kinsight.caso")])).toEqual(["vizinho-beta", lembrado]);
  await expect(aba.getByText("o CPF é 529.982.247-25", { exact: false }).first()).toBeVisible();
  await foto(aba, "no-caso");
  expect(problemas).toEqual([]);
  await aba.close();

  // A Análise é só do computador: no celular o link dela não existe.
  const analise = janela.getByRole("link", { name: "Abrir em Análise" });
  if (test.info().project.name === "celular") await expect(analise).toHaveCount(0);
  for (const [destino, rota] of [
    ["Explorador", /\/explorar/],
    ...(test.info().project.name === "celular" ? [] : ([["Análise", /\/analise/]] as const)),
  ] as readonly (readonly [string, RegExp])[]) {
    const [outra] = await Promise.all([
      context.waitForEvent("page"),
      janela
        .locator('[data-bloco="vizinho-beta"]')
        .getByRole("link", { name: `Abrir em ${destino}` })
        .first()
        .click(),
    ]);
    const erros = vigiar(outra);
    await assentar(outra);
    await expect(outra).toHaveURL(rota);
    await expect(outra.getByText("529.982.247-25", { exact: false }).first()).toBeVisible();
    await foto(outra, `no-caso-${destino === "Análise" ? "analise" : "explorador"}`);
    expect(erros).toEqual([]);
    await outra.close();
  }

  const par = janela.locator('[data-par="vizinho-alfa,vizinho-beta"]');
  await par.getByRole("textbox").fill("Mesmo interlocutor nos dois");
  await par.getByRole("button", { name: "Confirmar" }).click();
  await expect(par).toContainText("Confirmado pelo analista: Mesmo interlocutor nos dois");
  await par.scrollIntoViewIfNeeded();
  await foto(page, "detalhe-decisao");
  await par.getByRole("button", { name: "Desfazer" }).click();
  await expect(par.getByRole("button", { name: "Confirmar" })).toBeVisible();

  // Descartar tira da lista; a janela Descartados mostra a nota, leva às provas e devolve.
  await par.getByRole("textbox").fill("Homônimo");
  await par.getByRole("button", { name: "Descartar" }).click();
  await expect(par).toContainText("Descartado pelo analista");
  await janela.getByRole("button", { name: "Fechar" }).click();
  await expect(chave).toHaveCount(0);
  await page.getByRole("button", { name: "Descartados" }).click();
  const descartado = janela.locator("[data-descartado^=telefone]");
  await expect(descartado).toContainText("Vizinho Alfa e Vizinho Beta");
  await expect(descartado).toContainText("Nota: Homônimo");
  await semSobra(page);
  await foto(page, "descartados");
  await descartado.getByRole("button", { name: "Ver provas" }).click();
  await expect(par).toContainText("Descartado pelo analista");
  await janela.getByRole("button", { name: "Fechar" }).click();
  await page.getByRole("button", { name: "Descartados" }).click();
  await descartado.getByRole("button", { name: "Desfazer" }).click();
  await expect(janela).toContainText("Nada descartado");
  await janela.getByRole("button", { name: "Fechar" }).click();
  await chave.getByRole("button", { name: "Ver provas" }).click();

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

test("mensagens em comum lado a lado e a planilha do cruzamento", async ({ page, context }) => {
  await page.goto("/entre-casos?fora=caso-e2e");
  await assentar(page);
  const pedidos: string[] = [];
  page.on("request", (r) => {
    const caminho = new URL(r.url()).pathname;
    if (caminho.startsWith("/api/entre-casos/mensagens")) pedidos.push(caminho);
  });
  await page.getByRole("button", { name: "Mensagens em comum" }).click();
  // Só os dois vizinhos participam: vêm preenchidos, mas a consulta (que vai para a auditoria) espera o pedido.
  await expect(page.getByLabel("Primeiro caso")).toHaveValue("vizinho-alfa");
  await expect(page.getByLabel("Segundo caso")).toHaveValue("vizinho-beta");
  expect(pedidos).toEqual([]);
  await page.getByRole("button", { name: "Comparar mensagens" }).click();
  await expect(page.getByText("4 mensagens em 1 conversa")).toBeVisible();
  const conversa = page.locator("[data-conversa]");
  await expect(conversa).toContainText("1 apagada num lado só");
  await conversa.getByRole("button").first().click();
  await expect(conversa).toContainText("apagada em Vizinho Beta, conservada em Vizinho Alfa");
  await expect(conversa).toContainText("transcrição só em Vizinho Alfa");
  await expect(conversa).toContainText("levo o envelope amanhã");
  await assentar(page);
  await semSobra(page);
  await fotoDaPagina(page, "mensagens");

  await page.getByRole("button", { name: /Apagada num lado só/ }).click();
  await expect(page.getByText("1 mensagem em 1 conversa")).toBeVisible();
  await conversa.getByRole("button").first().click();
  const lado = conversa.locator('[data-lado="vizinho-beta"]');
  await expect(lado).toContainText("apagada");
  const [aba] = await Promise.all([context.waitForEvent("page"), lado.getByRole("link", { name: "Abrir em Conversa" }).click()]);
  const problemas = vigiar(aba);
  await assentar(aba);
  await expect(aba).toHaveURL(/\/conversas\/\d+\?.*audio=\d+/);
  expect(await aba.evaluate(() => sessionStorage.getItem("kinsight.caso.aba"))).toBe("vizinho-beta");
  expect(problemas).toEqual([]);
  await aba.close();

  await page.getByRole("button", { name: "Baixar planilha" }).click();
  const janela = page.locator(".k-modal");
  await expect(janela).toContainText("nunca entra no relatório");
  await janela.getByRole("checkbox", { name: "Incluir as mensagens em comum" }).check();
  await janela.getByRole("checkbox", { name: /ainda não foi conferido/ }).check();
  await foto(page, "planilha");
  const [download] = await Promise.all([page.waitForEvent("download"), janela.getByRole("button", { name: "Baixar planilha" }).click()]);
  expect(download.suggestedFilename()).toBe("cruzamento-entre-casos.xlsx");
  await expect(janela).toContainText("Planilha baixada.");
});
