import { assentar, celular, expect, test } from "./apoio";

// Página Arquivos sobre o caso à parte com o Gmail, que também tem Drive e backup do Google One (``_caso_gmail``).
test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("kinsight.caso", "caso-gmail"));
});

test("Arquivos: raiz, pasta, trilha, busca e arquivo aberto na URL", async ({ page }) => {
  await page.goto("/arquivos");
  await assentar(page);
  const main = page.locator("main");
  const lista = main.getByRole("listbox", { name: "Arquivos" });
  await expect(lista.getByRole("option", { name: /contrato\.pdf/ }).first()).toBeVisible();
  await expect(page).toHaveURL(/raiz=google_drive/);
  if (celular(page)) {
    await main.getByRole("button", { name: "Pastas" }).click();
    await expect(page.getByRole("navigation", { name: "Pastas" }).getByText(/Google Drive/)).toBeVisible();
    await page.getByRole("button", { name: "Fechar as pastas" }).click();
  } else {
    await expect(main.getByRole("navigation", { name: "Pastas" }).getByText(/Google Drive/)).toBeVisible();
  }
  // entrar na pasta pela lista: o caminho vai para a URL e a trilha mostra onde estamos
  await lista.locator('[data-pasta="Obra"]').click();
  await expect(page).toHaveURL(/caminho=Obra/);
  await expect(main.getByRole("navigation", { name: "Caminho" })).toContainText("Obra");
  // o botão Voltar volta uma pasta
  await page.goBack();
  await expect(page).not.toHaveURL(/caminho=Obra/);
  await expect(lista.getByRole("option", { name: /contrato\.pdf/ }).first()).toBeVisible();
  // busca pelo nome em toda a raiz: o acerto traz a pasta dele
  await main.getByRole("textbox", { name: "Buscar arquivos" }).fill("foto");
  await expect(lista.getByRole("option", { name: /foto\.jpg/ })).toBeVisible();
  await expect(lista.getByRole("option", { name: /Obra\/Fotos/ })).toBeVisible();
  // abrir o arquivo põe o item na URL e abre o visualizador da Análise (não o painel de mensagem/áudio)
  await lista.getByRole("option", { name: /foto\.jpg/ }).click();
  await expect(page).toHaveURL(/item=\d+/);
  const visualizador = page.getByRole("dialog", { name: /Mídia do item \d+/ });
  await expect(visualizador).toBeVisible();
  await expect(visualizador.getByRole("link", { name: /Abrir na Análise/ })).toHaveAttribute("href", /\/analise\?conteudo=arquivos&audio=\d+/);
  await expect(page.getByText(/Arquivo de áudio não localizado|Sem transcrição|Contexto na conversa/)).toHaveCount(0);
  // Informações: o painel do arquivo (nome, tamanho, hashes), não o da mensagem
  await visualizador.getByRole("button", { name: /Informações/ }).click();
  await expect(visualizador.getByLabel("Informações da mídia")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(visualizador).toHaveCount(0);
});

test("Arquivos: o documento abre no visualizador, com as setas e o texto extraído, sem sobrar para o painel de áudio", async ({ page }) => {
  await page.goto("/arquivos");
  await assentar(page);
  const main = page.locator("main");
  const lista = main.getByRole("listbox", { name: "Arquivos" });
  await lista
    .getByRole("option", { name: /contrato\.pdf/ })
    .first()
    .click();
  const visualizador = page.getByRole("dialog", { name: /Mídia do item \d+/ });
  await expect(visualizador).toBeVisible();
  await expect(visualizador.getByRole("link", { name: /Abrir o arquivo numa aba nova/ })).toHaveAttribute("href", /\/api\/anexos\/\d+\/arquivo/);
  await expect(visualizador.getByTestId("documento-texto")).toBeVisible();
  await expect(page.getByText(/Arquivo de áudio não localizado|Sem transcrição|Contexto na conversa/)).toHaveCount(0);
  // ← → passam para o arquivo ao lado da pasta (a URL acompanha)
  const antes = new URL(page.url()).searchParams.get("item");
  await page.keyboard.press("ArrowRight");
  await expect.poll(() => new URL(page.url()).searchParams.get("item")).not.toBe(antes);
  await page.keyboard.press("ArrowLeft");
  await expect.poll(() => new URL(page.url()).searchParams.get("item")).toBe(antes);
  await visualizador.getByRole("button", { name: "Fechar" }).click();
  await expect(visualizador).toHaveCount(0);
});

test("Arquivos: com a lista estreita o nome não é espremido nem coberto pelas outras colunas", async ({ page }) => {
  test.skip(celular(page), "o PC tem colunas; o celular tem a lista simples");
  await page.setViewportSize({ width: 1050, height: 800 });
  await page.goto("/arquivos");
  await assentar(page);
  const lista = page.locator("main").getByRole("listbox", { name: "Arquivos" });
  const linha = lista.getByRole("option", { name: /contrato\.pdf/ }).first();
  await expect(linha).toBeVisible();
  const nome = linha.locator("span[title]").first();
  const caixaLista = await lista.boundingBox();
  // o nome inteiro cabe (sem reticências) com a lista estreita
  expect(await nome.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
  // nada da linha passa da largura da lista (selos e menu de marcadores não transbordam por cima de outras colunas)
  const larguraLinha = await linha.evaluate((el) => el.scrollWidth - el.clientWidth);
  expect(larguraLinha).toBeLessThanOrEqual(1);
  expect(caixaLista!.width).toBeLessThan(576);
  await expect(page.locator("main").getByRole("button", { name: "Ordenar por Tipo" })).toBeHidden(); // some quando estreito: o ícone já diz o tipo
});
