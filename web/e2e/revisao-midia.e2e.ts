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
    // A visão escolhida fica guardada na conta: volta à Tabela para não mudar o que os outros testes veem.
    const voltou = page.waitForResponse((r) => r.url().includes("/api/preferencias") && r.request().method() !== "GET");
    await page
      .getByRole("tab", { name: "Tabela" })
      .or(page.getByRole("button", { name: "Tabela" }))
      .first()
      .click();
    await voltou;
  } finally {
    if (gravados.size) await page.request.post("/api/audios/lote", { headers: CABECALHOS, data: { ids: [...gravados], relevancia: null, verificado: false } });
    await page.request.delete(`/api/marcadores/${encodeURIComponent(nome)}`, { headers: CABECALHOS }).catch(() => undefined);
  }
});
