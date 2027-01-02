import { assentar, celular, expect, filtros, test } from "./apoio";

// "Salvar em PDF" do leitor: o navegador imprime um documento próprio (barra do topo com a foto, balões, rodapé numerado). Aqui o print()
// é interceptado e o mesmo documento vira PDF pelo Playwright (o texto do PDF foi conferido com o pdftotext na criação do recurso).

test("Leitor: Salvar em PDF gera a barra do topo e as mensagens da conversa", async ({ page }) => {
  test.skip(celular(page), "o botão fica na barra do PC");
  await page.goto("/leitor?caso=caso-e2e");
  await assentar(page);
  await page.getByText("Grupo da obra").first().click();
  await expect(page.getByText("reunião no galpão", { exact: true })).toBeVisible();
  // O documento fica num iframe invisível; intercepta o print() dele assim que nasce.
  await page.evaluate(() => {
    const obs = new MutationObserver(() => {
      const q = document.querySelector("iframe[srcdoc]") as HTMLIFrameElement | null;
      if (q?.contentWindow && !(q.contentWindow as unknown as { __x?: boolean }).__x) {
        (q.contentWindow as unknown as { __x: boolean }).__x = true;
        q.contentWindow.print = () => {
          (window as unknown as { __pdf: boolean }).__pdf = true;
        };
      }
    });
    obs.observe(document.body, { childList: true });
  });
  await page.locator("[data-menumais]").click(); // no PC, Word, PDF e Exportar ficam no menu ⋯
  await page.getByRole("button", { name: "Salvar em PDF" }).click();
  await expect(page.locator("iframe[srcdoc]")).toHaveCount(1);
  const html = await page.locator("iframe[srcdoc]").getAttribute("srcdoc");
  expect(html).toContain("reunião no galpão");
  expect(html).toContain('class="barra"'); // foto de contato (ou iniciais) só na barra da 1ª página
  expect(html).toContain("@page :first");
  expect(html).toContain('class="barra"'); // foto de contato (ou iniciais) só na barra da 1ª página
  expect(html).toContain("@page :first");
  expect(html).toContain("sem revisão humana e podem conter erros");
  expect(html).not.toContain("SHA-256 do texto");

  // Mesmo documento em outra aba, para gerar o PDF (page.pdf só existe no Chromium, que é o que o e2e usa).
  const aba = await page.context().newPage();
  await aba.setContent(html!);
  const pdf = await aba.pdf({ format: "A4", preferCSSPageSize: true, printBackground: true, displayHeaderFooter: false });
  expect(pdf.subarray(0, 5).toString()).toBe("%PDF-");
  expect(pdf.length).toBeGreaterThan(5000);
  await aba.close();
});

test("Leitor: PDF e cópia para o Word levam a miniatura na citação da resposta a uma foto", async ({ page }) => {
  test.skip(celular(page), "o botão do PDF fica na barra do PC");
  await page.goto("/leitor?caso=caso-e2e");
  await assentar(page);
  await page.getByText("Contato Um", { exact: true }).first().click();
  await expect(page.locator(".citacao .cit-mini").first()).toBeVisible();
  // Word: o HTML da cópia (a função é a mesma do botão)
  const word = await page.evaluate(async () => {
    const r = await (window as unknown as { eval: (s: string) => Promise<unknown> }).eval("montarCopia(CONV.get(S.conv))");
    return typeof r === "string" ? r : ((r as { html?: string }).html ?? JSON.stringify(r));
  });
  expect(word).toMatch(/<img src="data:image\/jpeg;base64,[^"]+" width="36" height="36"/);
  // PDF: documento de impressão com o mesmo recorte
  await page.evaluate(() => {
    const obs = new MutationObserver(() => {
      const q = document.querySelector("iframe[srcdoc]") as HTMLIFrameElement | null;
      if (q?.contentWindow) q.contentWindow.print = () => {};
    });
    obs.observe(document.body, { childList: true });
  });
  await page.locator("[data-menumais]").click(); // no PC, Word, PDF e Exportar ficam no menu ⋯
  await page.getByRole("button", { name: "Salvar em PDF" }).click();
  await expect(page.locator("iframe[srcdoc]")).toHaveCount(1);
  const html = await page.locator("iframe[srcdoc]").getAttribute("srcdoc");
  expect(html).toMatch(/class="resp com-mini"[^>]*>.*<img src="data:image\/jpeg;base64,/s);
});

test("Leitor: o botão ⋯ junta Copiar para o Word, Salvar em PDF e Exportar; Esc e clique fora fecham", async ({ page }) => {
  await page.goto("/leitor?caso=caso-e2e");
  await assentar(page);
  await page.getByText("Grupo da obra").first().click();
  await expect(page.getByText("reunião no galpão", { exact: true })).toBeVisible();
  const mais = page.locator("[data-menumais]");
  const menu = page.locator("#menuMais");
  if (celular(page)) {
    // No celular os três seguem soltos na folha de Ajustes: o ⋯ não existe.
    await expect(mais).toBeHidden();
    return;
  }
  await expect(menu).toBeHidden();
  await mais.click();
  await expect(menu).toBeVisible();
  await expect(menu.getByRole("button", { name: "Copiar para o Word" })).toBeVisible();
  await expect(menu.getByRole("button", { name: "Salvar em PDF" })).toBeVisible();
  await expect(menu.getByRole("button", { name: /^Exportar/ })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(menu).toBeHidden();
  await mais.click();
  await expect(menu).toBeVisible();
  await page.locator("#msgs").click({ position: { x: 5, y: 5 } });
  await expect(menu).toBeHidden();
  // O rótulo da análise da IA mudou de nome (e só existe com a camada da IA).
  await expect(page.locator(".barra label.b-obs")).toHaveText("Análise da IA");
});

test("Leitor: Filtros ▾ guarda relevância, marcador e Análise da IA; o filtro ligado vira etiqueta com ✕ e o Marcador ▾ só vem com a seleção", async ({
  page,
}) => {
  test.skip(celular(page), "no celular os controles seguem na folha de Ajustes");
  await page.goto("/leitor?caso=caso-e2e");
  await assentar(page);
  await page.getByText("Grupo da obra").first().click();
  await expect(page.getByText("reunião no galpão", { exact: true })).toBeVisible();
  const botao = page.locator("[data-menufiltros]");
  const painel = page.locator("#menuFiltros");
  await expect(botao).toHaveText(/^Filtros ▾$/);
  await expect(painel).toBeHidden();
  await expect(page.locator(".barra [data-menumarc]")).toBeHidden(); // sem seleção, o Marcador ▾ não ocupa a barra
  await botao.click();
  await expect(painel.locator("#segRel")).toBeVisible();
  await expect(painel.locator("#segObs")).toBeVisible();
  await painel.locator("#segRel button", { hasText: "Alta" }).click();
  await expect(painel).toBeVisible(); // escolher dentro do painel não o fecha
  await expect(botao).toHaveText("Filtros · 1 ▾");
  const chip = page.locator("#chipsFiltro .chip-filtro");
  await expect(chip).toHaveText("Alta ✕");
  await page.keyboard.press("Escape");
  await expect(painel).toBeHidden();
  await chip.click(); // o ✕ da etiqueta volta o nível para Tudo
  await expect(chip).toHaveCount(0);
  await expect(botao).toHaveText("Filtros ▾");
  await page.locator(".barra [data-selecionar]").click();
  await expect(page.locator(".barra [data-menumarc]")).toBeVisible();
  await filtros(page);
  await expect(painel).toBeVisible();
});

test("Leitor: Word, texto copiado e PDF dizem quando a transcrição é do analista", async ({ page }) => {
  await page.goto("/leitor?caso=caso-e2e");
  await assentar(page);
  const r = await page.evaluate(() => {
    const ver = (window as unknown as { eval: (s: string) => unknown }).eval;
    const it = '{ id: 1, tipo: "audio", transcricao: "fala de teste", transcricao_manual: 1, conf: null }';
    const auto = '{ id: 2, tipo: "audio", transcricao: "fala de teste", conf: 0.8 }';
    return [ver(`rotuloTransc(${it})`), ver(`rotuloTransc(${auto})`), ver(`textoPlano(${it})`)] as string[];
  });
  expect(r[0]).toBe("Transcrição manual");
  expect(r[1]).toBe("Transcrição (confiança 80%)");
  expect(r[2]).toContain("(transcrição manual) fala de teste");
});

test("Leitor ao vivo: o balão diz que a transcrição é manual e o editor desfaz", async ({ page }) => {
  test.skip(celular(page), "grava no caso: uma vez basta");
  await page.goto("/leitor?caso=caso-e2e");
  await assentar(page);
  await page.getByRole("button", { name: /90000-0002.*Fala, parceiro/ }).click();
  const balao = page.locator(".transc").filter({ hasText: "Fala, parceiro" }).first();
  await balao.locator("[data-tm]").click();
  const editor = page.getByRole("dialog");
  await editor.locator("textarea").fill("texto escrito pelo analista");
  await editor.getByRole("button", { name: "Salvar" }).click();
  const manual = page.locator(".transc.manual").filter({ hasText: "texto escrito pelo analista" });
  await expect(manual).toContainText("Transcrição manual");
  await manual.locator("[data-tm]").click();
  await editor.getByRole("button", { name: "Desfazer transcrição manual" }).click();
  await expect(manual).toHaveCount(0);
  await expect(balao).toContainText("Transcrição automática");
});
