import { assentar, celular, expect, test } from "./apoio";

// Num arquivo à parte, com nome no fim do alfabeto: tirar um áudio recalcula "voz × remetente" do caso inteiro, que
// o caso sintético grava à mão e a comparação do portátil (portatil.e2e.ts, antes na fila) confere.

test("Vozes: o áudio tirado por engano aparece em Retirados desta voz e volta pelo Devolver", async ({ page }) => {
  await page.goto("/vozes");
  await assentar(page);
  await page.getByRole("button", { name: /Pessoa E2E/ }).click();
  const naoE = page.getByTitle("Não é esta voz");
  await expect(naoE).toHaveCount(2);
  await naoE.first().click();
  const retirados = page.getByRole("region", { name: "Retirados desta voz" });
  await expect(retirados.getByText("Retirados desta voz (1)")).toBeVisible();
  await expect(retirados.getByText(/tirado por/)).toBeVisible();
  await expect(naoE).toHaveCount(1);
  await retirados.getByRole("button", { name: "Devolver" }).click();
  await expect(retirados).toHaveCount(0);
  await expect(naoE).toHaveCount(2);

  // O mesmo pelo Desfazer do aviso (o último: o aviso da primeira retirada ainda pode estar na tela).
  await naoE.first().click();
  await expect(retirados).toBeVisible();
  await page.getByRole("button", { name: "Desfazer" }).last().click();
  await expect(retirados).toHaveCount(0);
  await expect(naoE).toHaveCount(2);
});

test("Vozes: o ▶ da lista toca o áudio sem abrir o painel do item", async ({ page }) => {
  await page.goto("/vozes");
  await assentar(page);
  await page.getByRole("button", { name: /Pessoa E2E/ }).click();
  const ouvir = page.getByRole("button", { name: "Ouvir", exact: true });
  await expect(ouvir).toHaveCount(2);
  const arquivo = page.waitForRequest(/\/api\/audios\/\d+\/arquivo/);
  await ouvir.first().click();
  await arquivo;
  expect(new URL(page.url()).searchParams.get("audio")).toBeNull();
});

test("Conversas: as vozes ficam ao lado das mensagens (no celular, embaixo) sem tirar a altura delas", async ({ page }) => {
  await page.goto("/vozes");
  await assentar(page);
  await page.getByRole("button", { name: /Pessoa E2E/ }).click();
  await page.locator('a[href^="/conversas/"][href*="voz="]:not([href*="diverge"])').first().click();
  await assentar(page);

  const painel = page.getByRole("complementary", { name: "Quem fala nesta conversa (pela voz)" });
  await expect(painel).toBeVisible();
  await expect(page.getByText(/falados por Pessoa E2E/)).toBeVisible();
  const mensagens = page.locator(".k-conv-corpo > div").last();
  const p = (await painel.boundingBox())!;
  const m = (await mensagens.boundingBox())!;
  const janela = page.viewportSize()!;
  if (celular(page)) {
    expect(p.y).toBeGreaterThanOrEqual(m.y + m.height - 1); // folha embaixo das mensagens
    expect(p.width).toBeGreaterThan(janela.width * 0.9);
    expect(m.height).toBeGreaterThan(150);
  } else {
    expect(p.x + p.width).toBeLessThanOrEqual(m.x + 1); // vozes à esquerda, áudios à direita
    expect(m.height).toBeGreaterThan(janela.height * 0.6);
  }

  // Janela sem largura para os dois lado a lado: a coluna desce, como no celular.
  if (!celular(page)) {
    await page.setViewportSize({ width: 1100, height: 800 });
    await expect(page.locator(".k-conv-corpo")).toHaveAttribute("data-estreita", "true");
    const baixo = (await painel.boundingBox())!;
    const cima = (await mensagens.boundingBox())!;
    expect(baixo.y).toBeGreaterThanOrEqual(cima.y + cima.height - 1);
    expect(baixo.width).toBeGreaterThan(cima.width * 0.9);
  }

  await painel.getByTitle("Fechar o painel de vozes").click();
  await expect(painel).toHaveCount(0);
});
