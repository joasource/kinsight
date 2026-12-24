import { assentar, celular, expect, test } from "./apoio";

const CABECALHOS = { "X-Kinsight": "1", "X-Kinsight-Caso": "caso-e2e" };

// Revisar sem sair da mídia aberta. O que o teste grava é desfeito no fim: o caso sintético é um só para todos.
test("Análise: revisar pela mídia aberta mantém o item que saiu do filtro e cria marcador pelo teclado", async ({ page }) => {
  test.skip(celular(page), "A Análise não abre no celular");
  const nome = "teste e2e midia";
  const gravados = new Set<number>();
  page.on("request", (r) => {
    if (r.method() === "POST" && /\/api\/(audios\/lote|marcadores\/aplicar)$/.test(r.url())) (r.postDataJSON().ids as number[]).forEach((i) => gravados.add(i));
  });
  // A Galeria não pode ficar guardada na conta (os outros testes abrem a Análise na Tabela): aqui nada é gravado.
  await page.route("**/api/preferencias/**", (rota) => (rota.request().method() === "PUT" ? rota.fulfill({ json: {} }) : rota.continue()));
  try {
    await page.goto("/analise?verificado=false");
    await assentar(page);
    await page
      .getByRole("tab", { name: "Galeria" })
      .or(page.getByRole("button", { name: "Galeria" }))
      .first()
      .click();
    await page.locator("img[src*='/api/anexos/']:visible").first().dblclick();
    const tela = page.getByRole("dialog", { name: /Mídia do item/ });
    await expect(tela).toBeVisible();
    const aberto = await tela.getAttribute("aria-label");
    const barra = tela.getByTestId("revisao-midia");
    // As setas são da mídia aberta, mesmo aberta pela galeria, que também anda com elas.
    await page.keyboard.press("ArrowRight");
    await expect(tela).not.toHaveAttribute("aria-label", aberto!);
    await page.keyboard.press("ArrowLeft");
    await expect(tela).toHaveAttribute("aria-label", aberto!);

    await page.keyboard.press("3");
    await expect(barra.getByRole("button", { name: "Alta" })).toHaveAttribute("aria-pressed", "true");
    await page.keyboard.press("v");
    await expect(tela.getByText(/saiu do filtro/)).toBeVisible();
    await expect(tela).toHaveAttribute("aria-label", aberto!);

    await page.keyboard.press("n");
    const campo = page.getByRole("textbox", { name: "Novo marcador" });
    await expect(campo).toBeFocused();
    await campo.fill(nome);
    await campo.press("Enter");
    await expect(barra.getByText(nome)).toBeVisible();

    await page.keyboard.press("t");
    await expect(page.getByRole("menuitemcheckbox", { name: nome })).toHaveAttribute("aria-checked", "true");
    await page.keyboard.press("Escape");
    await expect(page.getByRole("menu")).toHaveCount(0);

    // → leva ao item seguinte, que veio para o lugar do que saiu.
    await page.keyboard.press("ArrowRight");
    await expect(tela).not.toHaveAttribute("aria-label", aberto!);
    await expect(tela.getByText(/saiu do filtro/)).toHaveCount(0);
    await page.keyboard.press("Escape");
    await expect(tela).toHaveCount(0);
  } finally {
    if (gravados.size) await page.request.post("/api/audios/lote", { headers: CABECALHOS, data: { ids: [...gravados], relevancia: null, verificado: false } });
    await page.request.delete(`/api/marcadores/${encodeURIComponent(nome)}`, { headers: CABECALHOS }).catch(() => undefined);
  }
});

// Com o programa inteiro montado (o menu lateral junto), que os testes de componente não montam: por isso a tecla do
// marcador passava neles e não fazia nada na tela.
test("Análise: a tecla do marcador põe no item destacado e na mídia aberta", async ({ page }) => {
  test.skip(celular(page), "A Análise não abre no celular");
  const nome = "teste e2e tecla";
  const enviados: { ids: number[]; remover: boolean }[] = [];
  page.on("request", (r) => {
    if (r.method() === "POST" && r.url().endsWith("/api/marcadores/aplicar")) enviados.push(r.postDataJSON());
  });
  try {
    expect((await page.request.post("/api/marcadores", { headers: CABECALHOS, data: { nome, tecla: "6" } })).ok()).toBe(true);
    await page.goto("/analise?itens=imagem");
    await assentar(page);
    // Numa célula de texto: o meio da linha cai no ícone "Ir para a mensagem na conversa", conforme a largura do menu.
    await page.locator("[data-item]").first().getByText("imagem", { exact: true }).click();
    await page.keyboard.press("6");
    await expect.poll(() => enviados.map((e) => e.remover)).toEqual([false]);
    await page.keyboard.press("Alt+6");
    await expect.poll(() => enviados.map((e) => e.remover)).toEqual([false, true]);
    await page.keyboard.press("Enter");
    const tela = page.getByRole("dialog", { name: /Mídia do item/ });
    await expect(tela).toBeVisible();
    await page.keyboard.press("6");
    await expect(tela.getByTestId("revisao-midia").getByText(nome)).toBeVisible();
  } finally {
    await page.request.delete(`/api/marcadores/${encodeURIComponent(nome)}`, { headers: CABECALHOS }).catch(() => undefined);
  }
});
