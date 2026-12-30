import { assentar, celular, expect, filtros, test } from "./apoio";

// Os caminhos que o analista mais faz, do começo ao fim, com o caso sintético (UFDR "Celular 1" + CSV do IPED).

test("Explorador: a busca filtra a lista e o item abre com os dados de origem", async ({ page }) => {
  await page.goto("/explorar");
  await page.getByPlaceholder(/Buscar na transcrição/).fill("entregar");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/q=entregar/);
  await assentar(page);
  const principal = page.locator("main");
  await expect(principal.getByText("2 itens")).toBeVisible();
  await expect(principal.getByText("Vou entregar a encomenda amanhã")).toBeVisible(); // áudio do IPED, pela transcrição
  await expect(principal.getByText("Seu código é 1234")).toHaveCount(0);

  await principal.getByText("Vou entregar amanhã", { exact: true }).first().click();
  await expect(page).toHaveURL(/audio=\d+/);
  await assentar(page);
  // Todo resultado aponta para a origem no UFDR: banco, tabela e offset.
  await expect(page.getByText(/msgstore\.db · tabela message · offset 4096/)).toBeVisible();
  await expect(page.getByText("KEYTXT1")).toBeVisible();
  await expect(page.getByText("2024-03-10T12:01:00Z")).toBeVisible(); // UTC ao lado da hora local (09:01)
});

test("Explorador: o endereço com a busca abre já filtrado", async ({ page }) => {
  await page.goto("/explorar?q=pix");
  await assentar(page);
  await expect(page.getByPlaceholder(/Buscar na transcrição/)).toHaveValue("pix");
  await expect(page.locator("main").getByText("Pix feito")).toBeVisible();
  await expect(page.locator("main").getByText("Vou entregar amanhã")).toHaveCount(0);
});

test("Conversas: a conversa abre com as mensagens e o anexo", async ({ page }) => {
  await page.goto("/conversas");
  await assentar(page);
  await page.getByText("Grupo da obra").first().click();
  await expect(page).toHaveURL(/\/conversas\/\d+/);
  await assentar(page);
  await expect(page.getByText("reunião no galpão")).toBeVisible();
  await expect(page.getByText("segue o contrato")).toBeVisible();
  await expect(page.getByText("contrato.pdf")).toBeVisible();
});

test("Conversas: a busca da lista acha pelo conteúdo, mostra o trecho e abre no acerto", async ({ page }) => {
  await page.goto("/conversas");
  await assentar(page);
  const busca = page.getByPlaceholder(/Buscar conversa/);
  await busca.fill("galpao x");
  await expect(page.getByTestId("busca-ignorados")).toContainText("“x”");
  await expect(page.getByTestId("trecho-acerto").first()).toContainText("galpão");
  await expect(page.getByTestId("badge-acertos").first()).toBeVisible();
  await page.getByText("Grupo da obra").first().click();
  await expect(page).toHaveURL(/\/conversas\/\d+\?.*audio=\d+/);
  await assentar(page);
  await expect(page.locator(".k-md-detalhe").getByText("reunião no galpão").first()).toBeVisible();
});

test("Leitor: lista as conversas do caso e abre uma", async ({ page }) => {
  await page.goto("/leitor?caso=caso-e2e");
  await assentar(page);
  await expect(page.getByText("Seu código é 1234")).toBeVisible(); // prévia da conversa do SMS
  await page.getByText("Grupo da obra").first().click();
  await expect(page.getByText("reunião no galpão", { exact: true })).toBeVisible();
});

test("Leitor: a busca na conversa só destaca e navega, sem esconder mensagens nem faixa de ocultos", async ({ page }) => {
  test.skip(celular(page), "no celular a busca fica no rodapé (teste próprio)");
  await page.goto("/leitor?caso=caso-e2e");
  await assentar(page);
  await page.getByText("Grupo da obra").first().click();
  await expect(page.getByText("reunião no galpão", { exact: true })).toBeVisible();
  const antes = await page.locator("#msgs .bolha").count();
  const caixa = page.locator("#buscaMsg");
  await caixa.fill("galpao");
  await expect(page.locator("#buscaInfo")).toHaveText(/^1\/\d+$/);
  expect(await page.locator("#msgs .bolha").count()).toBe(antes); // nenhuma mensagem some
  await expect(page.locator("#msgs .bolha.acerto-atual")).toHaveCount(1);
  await expect(page.getByText(/ocultos? pelo filtro/)).toHaveCount(0);
  await caixa.press("Enter");
  await caixa.press("Shift+Enter");
  await caixa.press("Escape");
  await expect(caixa).toHaveValue("");
  await expect(page.locator("#msgs .bolha.acerto")).toHaveCount(0);
});

test("Leitor: o nível de relevância mostra N de M e some em Tudo, sem faixa de ocultos", async ({ page }) => {
  test.skip(celular(page), "no celular o seletor fica na folha de ajustes");
  await page.goto("/leitor?caso=caso-e2e");
  await assentar(page);
  await page.getByText("Grupo da obra").first().click();
  await expect(page.getByText("reunião no galpão", { exact: true })).toBeVisible();
  await filtros(page);
  await page.locator("#segRel button", { hasText: "Média+" }).click();
  await expect(page.locator("#relCont")).toHaveText(/^\d+ de \d+$/);
  await expect(page.getByText(/ocultos? pelo filtro/)).toHaveCount(0);
  await filtros(page);
  await page.locator("#segRel button", { hasText: "Tudo" }).click();
  await expect(page.locator("#relCont")).toHaveText("");
});

test("Leitor: com busca ativa as setas ★ andam só pelos relevantes entre os acertos", async ({ page }) => {
  test.skip(celular(page), "no celular a busca fica no rodapé (teste próprio)");
  await page.goto("/leitor?caso=caso-e2e");
  await assentar(page);
  await page.getByText("Grupo da obra").first().click();
  await expect(page.getByText("reunião no galpão", { exact: true })).toBeVisible();
  const caixa = page.locator("#buscaMsg");
  await caixa.fill("galpao");
  await expect(page.locator("#buscaInfo")).toHaveText(/^1\/\d+$/);
  await expect(page.locator("#navInfo")).toHaveText(/entre os acertos|nenhum acerto relevante/);
  const total = +((await page.locator("#buscaInfo").textContent()) || "0/0").split("/")[1];
  const m = (await page.locator("#navInfo").textContent())!.match(/^(\d+) relevantes/);
  if (m) expect(+m[1]).toBeLessThanOrEqual(total); // nunca passa do total de acertos
  await caixa.fill("");
  await expect(page.locator("#navInfo")).not.toContainText(/entre os acertos|nenhum acerto/);
});

test("Leitor: a busca da lista resume os acertos e leva o termo à conversa; sem busca a caixa vem limpa", async ({ page }) => {
  test.skip(celular(page), "no celular a busca fica no rodapé (teste próprio)");
  await page.goto("/leitor?caso=caso-e2e");
  await assentar(page);
  await page.locator("#buscaConv").fill("galpao");
  await expect(page.getByTestId("busca-resumo")).toHaveText(/^\d+ mensagens? em \d+ conversas?, em todos os níveis$/);
  // NÃO sem termo depois é avisado, como a palavra de uma letra.
  await page.locator("#buscaConv").fill("galpao NÃO");
  await expect(page.locator(".aviso-busca")).toContainText("“NÃO”");
  await page.locator("#buscaConv").fill("galpao");
  await page.locator("#lista .conv", { hasText: "Grupo da obra" }).click();
  await expect(page.locator("#buscaMsg")).toHaveValue("galpao");
  await expect(page.locator("#buscaInfo")).toHaveText(/^1\/\d+$/);
  await page.locator("#buscaConv").fill("");
  await page.locator("#lista .conv", { hasText: "Grupo da obra" }).click();
  await expect(page.locator("#buscaMsg")).toHaveValue("");
  await expect(page.locator("#msgs .bolha.acerto")).toHaveCount(0);
});

test("Leitor (celular): o rodapé da conversa tem busca com contador e setas dos acertos", async ({ page }) => {
  test.skip(!celular(page), "o rodapé iOS é só do celular");
  await page.goto("/leitor?caso=caso-e2e");
  await assentar(page);
  await page.getByText("Grupo da obra").first().click();
  await expect(page.getByText("reunião no galpão", { exact: true })).toBeVisible();
  const antes = await page.locator("#msgs .bolha").count();
  await page.locator("#buscaMsgM").fill("galpao");
  await expect(page.locator("#buscaInfoM")).toHaveText(/^1\/\d+$/);
  expect(await page.locator("#msgs .bolha").count()).toBe(antes);
  await page.locator(".ios-rodape [data-bnav='1']").click();
  await expect(page.locator("#msgs .bolha.acerto-atual")).toHaveCount(1);
  await page.locator("#buscaMsgM").fill("");
  await expect(page.locator(".ios-rodape .busca-nav")).toBeHidden();
});

test("Rede: o gráfico é desenhado", async ({ page }) => {
  await page.goto("/rede");
  await assentar(page);
  const tela = page.locator("main canvas").first();
  await expect(tela).toBeVisible();
  const caixa = await tela.boundingBox();
  expect(caixa && caixa.width > 200 && caixa.height > 200).toBeTruthy();
  // a camada Google (conta e aparelho dos retornos) vem desligada e liga sem erro
  const legenda = page.getByRole("button", { name: "Legenda e camadas" });
  if (await legenda.isVisible()) await legenda.click();
  const google = page.getByRole("checkbox", { name: /Conta e aparelho do Google/ });
  await expect(google).not.toBeChecked();
  await google.check();
  await expect(page.locator("main canvas").first()).toBeVisible();
});

// Barra lateral do Clássico: recolhe em trilho de ícones (só no computador), com o nome na dica e no aria-label, e lembra a escolha.
test("Menu lateral: recolhe em trilho de ícones, mantém os links por nome e lembra ao recarregar", async ({ page }) => {
  test.skip(celular(page), "no celular a barra é a gaveta; o trilho é do computador");
  await page.goto("/");
  await assentar(page);
  const barra = page.locator("aside.k-menu");
  await expect(barra).toHaveAttribute("data-retraido", "false");
  await expect(barra.getByText("Material sigiloso")).toBeVisible();
  const largura = (await barra.boundingBox())!.width;
  const gravou = page.waitForResponse((r) => r.url().includes("/api/preferencias/") && r.request().method() === "PUT"); // a gravação tem 500 ms de atraso
  await page.getByRole("button", { name: "Recolher o menu" }).click();
  await expect(barra).toHaveAttribute("data-retraido", "true");
  await expect(barra.getByText("Material sigiloso")).toHaveCount(0);
  await expect.poll(async () => (await barra.boundingBox())!.width).toBeLessThan(largura / 2);
  await barra.getByRole("link", { name: "Conversas", exact: true }).click(); // o link segue achável pelo nome
  await expect(page).toHaveURL(/\/conversas/);
  await assentar(page);
  await gravou;
  await page.reload();
  await assentar(page);
  await expect(barra).toHaveAttribute("data-retraido", "true"); // a escolha ficou guardada
  // Espera gravar antes de sair: sem isso o menu ficava recolhido para os testes seguintes.
  const reabriu = page.waitForResponse((r) => r.url().includes("/api/preferencias/") && r.request().method() === "PUT");
  await page.getByRole("button", { name: "Ir para item ou anexo" }).click(); // a lupa reabre o menu e foca o campo
  await expect(barra).toHaveAttribute("data-retraido", "false");
  await expect(page.getByPlaceholder("Ir para item ou anexo…")).toBeFocused();
  await reabriu;
});

// Seções do menu do Clássico: recolhem pelo título, a escolha fica e a seção da página aberta nunca some.
test("Menu lateral: seções na ordem, recolher lembra ao recarregar e a da página aberta aparece", async ({ page }) => {
  const barra = page.locator("aside.k-menu");
  const abrirGaveta = async () => {
    await assentar(page);
    if (celular(page)) await page.getByRole("button", { name: "Abrir o menu" }).click();
  };
  const gravacao = () => page.waitForResponse((r) => r.url().includes("/api/preferencias/") && r.request().method() === "PUT");
  await page.goto("/");
  await abrirGaveta();
  await expect(barra.locator("button.k-secao")).toHaveText([
    "Leitura",
    "Acervos",
    "Análise por IA",
    "Quem é quem",
    "Vínculos",
    "Entregas",
    "Preparação do caso",
    "Administração",
  ]);
  const acervos = barra.getByRole("button", { name: "Acervos" });
  const fotos = barra.getByRole("link", { name: "Fotos", exact: true });
  await expect(acervos).toHaveAttribute("aria-expanded", "true");
  let gravou = gravacao();
  await acervos.click();
  await expect(fotos).toHaveCount(0);
  await gravou;
  await page.reload();
  await abrirGaveta();
  await expect(acervos).toHaveAttribute("aria-expanded", "false");
  await expect(fotos).toHaveCount(0);

  await page.goto("/fotos");
  await abrirGaveta();
  await expect(acervos).toHaveAttribute("aria-expanded", "true");
  await expect(fotos).toBeVisible();

  // Fora da seção ela volta a fechada (o que foi salvo não mudou); reabre para deixar a preferência como estava.
  await page.goto("/");
  await abrirGaveta();
  await expect(acervos).toHaveAttribute("aria-expanded", "false");
  gravou = gravacao();
  await acervos.click();
  await expect(fotos).toBeVisible();
  await gravou;
});

// "Ordem padrão" desfaz só a reordenação: o favorito que a pessoa marcou continua.
test("Menu lateral: Ordem padrão desfaz a reordenação e mantém os favoritos", async ({ page }) => {
  test.skip(celular(page), "o editor é o mesmo no celular");
  const gravacao = () => page.waitForResponse((r) => r.url().includes("/api/preferencias/") && r.request().method() === "PUT");
  const barra = page.locator("aside.k-menu");
  const leitura = async () => (await barra.locator("nav a").allInnerTexts()).filter((t) => ["Análise", "Leitor", "Conversas", "Explorador"].includes(t));
  await page.goto("/");
  await assentar(page);
  expect(await leitura()).toEqual(["Análise", "Leitor", "Conversas", "Explorador"]);
  await barra.getByRole("button", { name: "Organizar o menu" }).click();
  const ordemPadrao = barra.getByRole("button", { name: "Ordem padrão" });
  await expect(ordemPadrao).toBeDisabled();
  let gravou = gravacao();
  await barra.getByRole("button", { name: "Descer Análise" }).click();
  await barra.getByRole("button", { name: "Favoritar Rede" }).click();
  await gravou;
  await barra.getByRole("button", { name: "Concluir a organização do menu" }).click();
  expect(await leitura()).toEqual(["Leitor", "Análise", "Conversas", "Explorador"]);
  await barra.getByRole("button", { name: "Organizar o menu" }).click();
  gravou = gravacao();
  await ordemPadrao.click();
  await gravou;
  await expect(ordemPadrao).toBeDisabled();
  await barra.getByRole("button", { name: "Concluir a organização do menu" }).click();
  expect(await leitura()).toEqual(["Análise", "Leitor", "Conversas", "Explorador"]);
  await expect(barra.locator("nav a").first()).toHaveText("Rede"); // o favorito ficou no alto
  await barra.getByRole("button", { name: "Organizar o menu" }).click(); // deixa como estava
  gravou = gravacao();
  await barra.getByRole("button", { name: "Tirar dos favoritos Rede" }).click();
  await gravou;
});

test("Leitor: conversa enorme desenha só uma janela e continua navegável (saltar, nível, ir ao fim)", async ({ page }) => {
  test.skip(celular(page), "a janela é a mesma no celular; o PC cobre o comportamento");
  test.slow();
  await page.goto("/leitor?caso=caso-e2e");
  await assentar(page);
  await page.getByText("Grupo da obra").first().click();
  await expect(page.getByText("reunião no galpão", { exact: true })).toBeVisible();
  // 20 mil mensagens sintéticas na conversa aberta (desenhada inteira, uma conversa assim levava muitos segundos para abrir)
  const r = await page.evaluate(async () => {
    const w = window as unknown as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
    const c = w.eval("CONV.get(S.conv)");
    const base = Date.parse("2024-03-01T12:00:00Z");
    c.itens = Array.from({ length: 20000 }, (_, i) => ({
      id: 900000 + i,
      tipo: "texto",
      texto: `mensagem sintética ${i}`,
      ts: new Date(base + i * 60000).toISOString(),
      de_titular: i % 3 === 0 ? 1 : 0,
      de: "Fulano",
      ia: { rel: i % 500 === 0 ? 3 : 0, triagem: "ok", cats: [] },
    }));
    const t = performance.now();
    w.eval("renderMensagens()");
    return { ms: performance.now() - t, bolhas: document.querySelectorAll("#msgs .bolha").length };
  });
  expect(r.bolhas).toBeLessThanOrEqual(600);
  expect(r.ms).toBeLessThan(3000);
  await expect(page.locator("#msgs [data-jan='fim']")).toBeVisible();
  // saltar para uma mensagem longe da janela a leva ao meio da tela
  await page.evaluate(() => (window as unknown as { eval: (s: string) => void }).eval("irPara(910000)"));
  await expect(page.locator("#i910000")).toBeVisible();
  await page.waitForTimeout(1000);
  const dy = await page.evaluate(() => {
    const a = document.getElementById("i910000")!.getBoundingClientRect(),
      b = document.getElementById("msgs")!.getBoundingClientRect();
    return Math.abs((a.top + a.bottom) / 2 - (b.top + b.bottom) / 2);
  });
  expect(dy).toBeLessThan(80);
  expect(await page.locator("#msgs .bolha").count()).toBeLessThanOrEqual(1600);
  // nível Alta: só os relevantes; voltar a Tudo não reabre a conversa inteira
  await filtros(page);
  await page.locator("#segRel button", { hasText: "Alta" }).click();
  await expect(page.locator("#relCont")).toHaveText("40 de 20000");
  await filtros(page);
  await page.locator("#segRel button", { hasText: "Tudo" }).click();
  expect(await page.locator("#msgs .bolha").count()).toBeLessThanOrEqual(1600);
  // ir ao fim (botão no fim da janela). Sem rolar até ele: com a janela aberta ao rolar, o clique "de verdade" faz o Playwright
  // rolar até o botão, o observador da ponta estende a janela e recria o botão, e assim por diante até o fim das 20 mil.
  await page.getByRole("button", { name: "Ir ao fim" }).dispatchEvent("click");
  await expect(page.locator("#i919999")).toBeVisible();
});

test("Leitor: Exibir separa transcrição, OCR, texto do documento e fala do vídeo em caixas próprias", async ({ page }) => {
  test.skip(celular(page), "o menu é o mesmo no celular; o PC cobre o comportamento");
  await page.goto("/leitor?caso=caso-e2e");
  await assentar(page);
  await page.getByText("Grupo da obra").first().click();
  await expect(page.getByText("reunião no galpão", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: /Exibir/ }).click();
  const menu = page.locator("#menuVer");
  for (const r of ["Transcrição do áudio", "Texto na imagem (OCR)", "Texto do documento (PDF…)", "Fala do vídeo"]) {
    await expect(menu.getByText(r, { exact: true })).toBeVisible();
  }
  await expect(menu.getByText("Textos extraídos", { exact: true })).toHaveCount(0);
  // cada caixa liga e desliga sozinha, e a escolha vale para a tela (as outras três seguem como estavam)
  const ocr = menu.locator("input[data-ver='extr_ocr']");
  await ocr.uncheck();
  expect(
    await page.evaluate(() =>
      (window as unknown as { eval: (s: string) => unknown }).eval("JSON.stringify([V('extr_ocr'), V('extr_audio'), V('extr_doc'), V('extr_fala')])"),
    ),
  ).toBe("[false,true,true,true]");
});

test("Leitor (celular): a folha de ajustes tem relevância e ações, e o filtro ligado avisa e sai num toque", async ({ page }) => {
  test.skip(!celular(page), "a folha de ajustes é só do celular");
  await page.goto("/leitor?caso=caso-e2e");
  await assentar(page);
  await page.getByText("Grupo da obra").first().click();
  await expect(page.getByText("reunião no galpão", { exact: true })).toBeVisible();
  const antes = await page.locator("#msgs .bolha").count();
  await page.locator("[data-ios-ajustes]").click();
  await expect(page.locator(".barra [data-copiar]")).toBeVisible();
  await expect(page.locator(".barra [data-pdf]")).toBeVisible();
  await page.locator("#segRel [data-relmin='3']").click();
  await page.locator(".barra [data-ios-fechar]").click();
  await expect(page.locator("#avisoFiltroM")).toContainText("Filtro:");
  await page.locator("#avisoFiltroM [data-tirar-rel]").click();
  await expect(page.locator("#avisoFiltroM")).toBeEmpty();
  await expect(page.locator("#msgs .bolha")).toHaveCount(antes);
});

test("Leitor: Exibir e Filtros não ficam abertos ao mesmo tempo", async ({ page }) => {
  test.skip(celular(page), "no celular os ajustes abrem numa folha");
  await page.goto("/leitor?caso=caso-e2e");
  await assentar(page);
  await page.getByText("Grupo da obra").first().click();
  await expect(page.getByText("reunião no galpão", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: /Exibir/ }).click();
  await expect(page.locator("#menuVer")).toBeVisible();
  await page.getByRole("button", { name: /Filtros/ }).click();
  await expect(page.locator("#menuFiltros")).toBeVisible();
  await expect(page.locator("#menuVer")).toBeHidden();
  await page.getByRole("button", { name: /Exibir/ }).click();
  await expect(page.locator("#menuVer")).toBeVisible();
  await expect(page.locator("#menuFiltros")).toBeHidden();
});

test("Leitor: a citação de uma resposta a foto mostra a miniatura à direita", async ({ page }) => {
  await page.goto("/leitor?caso=caso-e2e");
  await assentar(page);
  await page.getByText("Contato Um", { exact: true }).first().click();
  const mini = page.locator(".citacao .cit-mini");
  await expect(mini.first()).toBeVisible();
  const caixa = await page.locator(".citacao:has(.cit-mini)").first().boundingBox();
  const foto = await mini.first().boundingBox();
  // à direita do texto e dentro da caixa, sem estourar a largura (PC e celular)
  expect(foto!.x + foto!.width).toBeLessThanOrEqual(caixa!.x + caixa!.width + 1);
  expect(foto!.x).toBeGreaterThan(caixa!.x + caixa!.width / 2);
  await expect(page.locator(".citacao:has(.cit-mini) .cit-ic").first()).toBeHidden();
  // sem miniatura (imagem que não carrega) volta o ícone
  await page.evaluate(() => document.querySelector(".citacao .cit-mini")!.dispatchEvent(new Event("error")));
  await expect(page.locator(".citacao .cit-ic").first()).toBeVisible();
});

// Marcadores em Conversas e no Leitor ao vivo: os mesmos da página Análise (a API é uma só). Cada teste cria o seu marcador e o apaga
// no fim, para não mexer nos dados que os outros testes leem.
const apagarMarcador = (page: import("@playwright/test").Page, nome: string) =>
  page.request
    .delete(`/api/marcadores/${encodeURIComponent(nome)}`, { headers: { "X-Kinsight": "1", "X-Kinsight-Caso": "caso-e2e" }, timeout: 8000 })
    .catch(() => undefined); // a limpeza não pode esconder o erro de verdade do teste

test("Leitor: seleciona mensagens, cria o marcador pelo menu, vê o chip, tira pelo × e desfaz", async ({ page }) => {
  const nome = "teste e2e leitor";
  await apagarMarcador(page, nome); // sobra de uma rodada que parou no meio
  try {
    await page.goto("/leitor?caso=caso-e2e");
    await assentar(page);
    await page.getByText("Grupo da obra").first().click();
    const msg = page.locator("[data-sel]").filter({ hasText: "reunião no galpão" }).first();
    await expect(msg).toBeVisible();
    // Selecionar: no PC é um botão da barra; no celular, vem pelos ajustes do rodapé.
    if (celular(page)) await page.locator("[data-ios-ajustes]").click();
    await page.locator(".barra [data-selecionar]").click();
    await expect(page.locator("[data-menumarc]:visible")).toBeDisabled(); // sem mensagem selecionada não há o que marcar
    await msg.click();
    await page.locator("[data-menumarc]:visible").click();
    await page.locator("#novoMarc").fill(nome);
    await page.locator("#novoMarc").press("Enter");
    await expect(msg.locator(".marca", { hasText: nome })).toBeVisible();
    await expect(page.locator(".toast").last()).toContainText("posto na mensagem");

    // Tirar pelo × e desfazer pelo aviso.
    await msg.locator(`[data-tirar-marc="${nome}"]`).click();
    await expect(msg.locator(".marca", { hasText: nome })).toHaveCount(0);
    await page.locator(".toast button", { hasText: "Desfazer" }).last().click();
    await expect(msg.locator(".marca", { hasText: nome })).toBeVisible();

    // O que ficou gravado vale para as outras telas: a API e a lista de marcadores do leitor.
    const marcas = await (await page.request.get("/api/marcadores/marcas", { headers: { "X-Kinsight-Caso": "caso-e2e" } })).json();
    expect(Object.values(marcas.marcas).flat()).toContain(nome);
  } finally {
    await apagarMarcador(page, nome);
  }
});

test("Leitor: filtra as mensagens por marcador junto da relevância e gerencia (renomeia e apaga) o marcador", async ({ page }) => {
  test.skip(celular(page), "no celular os controles ficam na folha de ajustes; o PC cobre a lógica");
  const nome = "teste e2e filtro";
  const novo = "teste e2e filtro renomeado";
  await apagarMarcador(page, nome);
  await apagarMarcador(page, novo);
  try {
    await page.goto("/leitor?caso=caso-e2e");
    await assentar(page);
    await page.getByText("Grupo da obra").first().click();
    const msg = page.locator("[data-sel]").filter({ hasText: "reunião no galpão" }).first();
    await expect(msg).toBeVisible();
    const todas = await page.locator("[data-sel]").count();
    expect(todas).toBeGreaterThan(1);
    await page.locator(".barra [data-selecionar]").click();
    await msg.click();
    await page.locator("[data-menumarc]:visible").click();
    await page.locator("#novoMarc").fill(nome);
    await page.locator("#novoMarc").press("Enter");
    await expect(msg.locator(".marca", { hasText: nome })).toBeVisible();

    // Filtro por marcador: só a mensagem marcada fica, com o contador "1 de 1".
    await filtros(page);
    await page.locator("#btnFiltroMarc").click();
    await page.locator(`[data-fm-nome="${nome}"]`).click();
    await expect(page.locator("[data-sel]")).toHaveCount(1);
    await expect(page.locator("#contMarc")).toHaveText("1 de 1");
    await expect(page.locator("#btnFiltroMarc")).toContainText(nome);

    // Somado à relevância (E): nunca aparece mais do que o marcador sozinho, e o contador diz quantas sobram.
    await filtros(page);
    await page.locator("#segRel button", { hasText: "Alta" }).click();
    await expect(page.locator("#contMarc")).toHaveText(/^[01] de 1$/);
    const sobra = Number((await page.locator("#contMarc").textContent())!.split(" ")[0]);
    await expect(page.locator("[data-sel]")).toHaveCount(sobra);
    await filtros(page);
    await page.locator("#segRel button", { hasText: "Tudo" }).click();

    // "Nenhum marcador" mostra o resto; "Todas" volta tudo.
    await filtros(page);
    await page.locator("#btnFiltroMarc").click();
    await page.locator('[data-fm="sem"]').click();
    await expect(page.locator("[data-sel]")).toHaveCount(todas - 1);
    await page.locator('[data-fm="todos"]').click();
    await expect(page.locator("[data-sel]")).toHaveCount(todas);

    // Gerenciar: renomear (a mensagem acompanha) e apagar com confirmação (o chip some e o filtro volta a "todos").
    await page.locator(`[data-fm-nome="${nome}"]`).click();
    await page.locator("#menuFiltroMarc [data-gerenciar]").click();
    const linha = page.locator(`#gerMarc [data-gm="${nome}"]`);
    await linha.locator("[data-gm-nome]").fill(novo);
    await linha.locator("[data-gm-salvar]").click();
    await expect(page.locator(`#gerMarc [data-gm="${novo}"]`)).toBeVisible();
    await expect(msg.locator(".marca", { hasText: novo })).toBeVisible();
    await expect(page.locator("#btnFiltroMarc")).toContainText(novo);
    await page.locator(`#gerMarc [data-gm="${novo}"] [data-gm-apagar]`).click();
    await expect(page.locator("#gerMarc .gm-conf")).toContainText("Não dá para desfazer");
    await page.locator("#gerMarc [data-gm-apagar-ok]").click();
    await expect(page.locator(`#gerMarc [data-gm="${novo}"]`)).toHaveCount(0);
    await expect(msg.locator(".marca", { hasText: novo })).toHaveCount(0);
    await expect(page.locator("#btnFiltroMarc")).toContainText("todos");
    const marcas = await (await page.request.get("/api/marcadores/marcas", { headers: { "X-Kinsight-Caso": "caso-e2e" } })).json();
    expect(Object.values(marcas.marcas).flat()).not.toContain(novo);
    await page.keyboard.press("Escape");
    await expect(page.locator("#gerMarc")).toHaveCount(0);
  } finally {
    await apagarMarcador(page, nome);
    await apagarMarcador(page, novo);
  }
});

test("Leitor: leva as marcas em arquivo, traz de volta e desfaz", async ({ page }) => {
  test.skip(celular(page), "no celular os controles ficam na folha de ajustes; o PC cobre a lógica");
  const nome = "teste e2e levar";
  await apagarMarcador(page, nome);
  try {
    await page.goto("/leitor?caso=caso-e2e");
    await assentar(page);
    await page.getByText("Grupo da obra").first().click();
    const msg = page.locator("[data-sel]").filter({ hasText: "reunião no galpão" }).first();
    await page.locator(".barra [data-selecionar]").click();
    await msg.click();
    await page.locator("[data-menumarc]:visible").click();
    await page.locator("#novoMarc").fill(nome);
    await page.locator("#novoMarc").press("Enter");
    await expect(msg.locator(".marca", { hasText: nome })).toBeVisible();
    await page.locator("[data-menumarc]:visible").click();
    await page.locator("[data-gerenciar]:visible").click();
    const janela = page.getByRole("dialog", { name: "Gerenciar marcadores" });
    const baixando = page.waitForEvent("download");
    await janela.getByRole("link", { name: /Levar marcas/ }).click();
    const arquivo = await (await baixando).path();
    await apagarMarcador(page, nome);
    await janela.locator("#gmImportar").setInputFiles(arquivo);
    const previa = janela.getByRole("group", { name: "Trazer marcas" });
    await expect(previa.getByText(nome)).toBeVisible();
    await previa.getByRole("button", { name: "Trazer" }).click();
    await expect(msg.locator(".marca", { hasText: nome })).toBeVisible();
    // Há também o aviso (com Desfazer) de quando a mensagem foi marcada: vale o da importação.
    await page.locator(".toast", { hasText: "Marcas trazidas" }).getByRole("button", { name: "Desfazer" }).click();
    await expect(msg.locator(".marca", { hasText: nome })).toHaveCount(0);
  } finally {
    await apagarMarcador(page, nome);
  }
});

test("Leitor: o menu Tipo soma-se aos chips e as coleções do aparelho ficam num bloco recolhível", async ({ page }) => {
  await page.goto("/leitor?caso=caso-e2e");
  await assentar(page);
  const btn = page.locator("#filtroLista [data-tipo-btn]");
  await expect(btn).toContainText("Tipo: todos");
  // O caso sintético não tem conversa de status: o menu oferece só os tipos que existem.
  await btn.click();
  await expect(page.locator('#filtroLista [data-tipo="individual"]')).toBeVisible();
  await expect(page.locator('#filtroLista [data-tipo="status"]')).toHaveCount(0);
  await page.locator('#filtroLista [data-tipo="individual"]').click();
  await expect(btn).toContainText("Tipo: Individuais");
  await expect(page.locator(".lado .conv.colecao")).toHaveCount(0); // com um tipo escolhido, as coleções não passam
  await expect(page.locator(".lado .conv").first()).toBeVisible();
  // Volta a todos: o cabeçalho das coleções (se houver) alterna aberto/recolhido.
  await btn.click();
  await page.locator('#filtroLista [data-tipo=""]').click();
  const cab = page.locator('#lista [data-bloco="colecoes"]');
  if (await cab.count()) {
    const antes = await cab.getAttribute("aria-expanded");
    await cab.click();
    await expect(cab).toHaveAttribute("aria-expanded", antes === "true" ? "false" : "true");
  }
});

test("Leitor: o chip Com marcador… filtra a lista de conversas e a contagem acompanha o pôr e o tirar", async ({ page }) => {
  test.skip(celular(page), "a seleção por clique na mensagem é do computador; o filtro da lista é o mesmo nos dois");
  const nome = "teste e2e lista";
  await apagarMarcador(page, nome);
  try {
    await page.goto("/leitor?caso=caso-e2e");
    await assentar(page);
    const todas = await page.locator("#lista .conv, .lado .conv").count();
    expect(todas).toBeGreaterThan(1);
    await expect(page.locator('#filtroLista [data-k="marcador"]')).toHaveCount(0); // ninguém tem marcador ainda
    await page.getByText("Grupo da obra").first().click();
    const msg = page.locator("[data-sel]").filter({ hasText: "reunião no galpão" }).first();
    await expect(msg).toBeVisible();
    await page.locator(".barra [data-selecionar]").click();
    await msg.click();
    await page.locator("[data-menumarc]:visible").click();
    await page.locator("#novoMarc").fill(nome);
    await page.locator("#novoMarc").press("Enter");
    await expect(msg.locator(".marca", { hasText: nome })).toBeVisible();

    // O chip aparece sem recarregar; sem escolher marcador, vale qualquer um; escolhendo, só as conversas dele.
    await page.locator('#filtroLista [data-k="marcador"]').click();
    await expect(page.locator(".lado .conv")).toHaveCount(1);
    await expect(page.locator(".lado .conv")).toContainText("Grupo da obra");
    const chip = page.locator(`#filtroLista [data-marc="${nome}"]`);
    await expect(chip).toContainText("· 1");
    await chip.click();
    await expect(chip).toHaveClass(/on/);
    await expect(page.locator(".lado .conv")).toHaveCount(1);

    // Tirar o marcador da única mensagem: a conversa sai do filtro e o chip some (o filtro volta a "Todas").
    await msg.getByRole("button", { name: `Tirar o marcador ${nome}` }).click();
    await expect(page.locator('#filtroLista [data-k="marcador"]')).toHaveCount(0);
    await expect(page.locator(".lado .conv")).toHaveCount(todas);
  } finally {
    await apagarMarcador(page, nome);
  }
});

test("Conversas: Ctrl+clique seleciona, o menu Marcador cria e põe, o chip tem × e o filtro mostra só as marcadas", async ({ page }) => {
  test.skip(celular(page), "Ctrl+clique é do computador");
  const nome = "teste e2e conversas";
  await apagarMarcador(page, nome);
  try {
    await page.goto("/conversas");
    await assentar(page);
    await page.getByText("Grupo da obra").first().click();
    await assentar(page);
    const msg = page.locator('[id^="msg-"]').filter({ hasText: "reunião no galpão" }).first();
    await msg.click({ modifiers: ["Control"] });
    await expect(page.getByText("1 selecionada")).toBeVisible();
    await page.getByRole("button", { name: "Marcador", exact: true }).click();
    await page.getByLabel("Novo marcador").fill(nome);
    await page.getByRole("button", { name: "Pôr", exact: true }).click();
    await expect(msg.getByText(nome)).toBeVisible();

    await page.getByLabel("Filtrar por marcador").selectOption({ label: `${nome} (1)` });
    await expect(page.getByText("segue o contrato")).toHaveCount(0);
    await expect(msg).toBeVisible();
    await page.getByLabel("Filtrar por marcador").selectOption({ label: "Marcador: todos" });
    await expect(page.getByText("segue o contrato")).toBeVisible();

    await msg.getByRole("button", { name: `Tirar o marcador ${nome}` }).click();
    await expect(msg.getByText(nome)).toHaveCount(0);
  } finally {
    await apagarMarcador(page, nome);
  }
});

// Fase 6: importar no caso as marcas de um Caso portátil. O arquivo de outro caso é recusado na leitura, sem mudar nada.
test("Marcadores: Importar marcas… recusa o arquivo de outro caso", async ({ page }) => {
  test.skip(celular(page), "o gerenciador de marcadores é do computador");
  await page.goto("/explorar");
  await assentar(page);
  await page.getByTitle("Criar, editar e aplicar marcadores").click();
  await page.getByRole("button", { name: "Importar marcas…" }).click();
  const arquivo = { tipo: "kinsight-marcacoes-do-pacote", versao: 2, caso: "outro-caso", pacote: "p", marcadores: [], itens: {} };
  await page.getByLabel("Arquivo de marcas (.json)").evaluate((el, texto) => {
    const dt = new DataTransfer();
    dt.items.add(new File([texto], "marcas.json", { type: "application/json" }));
    (el as HTMLInputElement).files = dt.files;
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }, JSON.stringify(arquivo));
  await expect(page.getByRole("alert")).toContainText("outro caso");
});

test("Transcrição manual: o analista escreve, o selo e o filtro aparecem, e descartar volta a automática", async ({ page }) => {
  await page.goto("/explorar?q=pix");
  await assentar(page);
  await page.locator("main").getByText("Pix feito").first().click();
  await expect(page).toHaveURL(/audio=\d+/);
  await assentar(page);
  await expect(page.getByText("Transcrição automática").first()).toBeVisible();

  await page.getByRole("button", { name: /Transcrever manualmente/ }).click();
  await page.getByLabel("Texto do trecho 1").fill("Pix feito, dez mil para o Renan.");
  await page.getByRole("button", { name: "Salvar transcrição manual" }).click();
  await expect(page.getByText("Transcrição manual").first()).toBeVisible();

  // O filtro "Com transcrição manual" acha o item (e só ele).
  await page.goto("/explorar?transcricao_manual=true");
  await assentar(page);
  await expect(page.locator("main").getByText("Pix feito, dez mil para o Renan.")).toBeVisible();
  await expect(page.locator("main").getByText("Vou entregar amanhã")).toHaveCount(0);

  // Limpeza: o caso sintético é de todos os testes; descartar devolve a automática.
  await page.locator("main").getByText("Pix feito, dez mil para o Renan.").first().click();
  await assentar(page);
  await page.getByRole("button", { name: /Editar transcrição manual/ }).click();
  await page.getByRole("button", { name: "Descartar e voltar à automática" }).click();
  await expect(page.getByText("Transcrição automática").first()).toBeVisible();
});

// Importar transcrições escritas à mão num pacote: o arquivo de outro caso é recusado na leitura, sem mudar nada.
test("Processamento: Importar transcrições de um pacote recusa o arquivo de outro caso", async ({ page }) => {
  await page.goto("/processamento");
  await assentar(page);
  // fica no menu ⋯ do cartão da transcrição (recolhido ou não)
  await page.getByRole("button", { name: "Mais ações: Transcrição dos áudios" }).click();
  await page.getByRole("menuitem", { name: /Importar transcrições de um pacote/ }).click();
  const arquivo = { tipo: "kinsight-transcricoes-do-pacote", versao: 1, caso: "outro-caso", pacote: "p", itens: { "1": { texto: "x" } } };
  await page.getByLabel("Arquivo de transcrições (.json)").evaluate((el, texto) => {
    const dt = new DataTransfer();
    dt.items.add(new File([texto], "transcricoes.json", { type: "application/json" }));
    (el as HTMLInputElement).files = dt.files;
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }, JSON.stringify(arquivo));
  await expect(page.getByRole("alert")).toContainText("outro caso");
});

// A Central se lê de cima: a trilha leva ao cartão (e o abre, se estava recolhido); o menu ⋯ guarda o que não é o
// caminho principal; o chip do cabeçalho mostra os pré-requisitos (o servidor só lista os modelos do Ollama). Nada
// é posto na fila.
test("Central: trilha das etapas, menu ⋯ e pré-requisitos", async ({ page }) => {
  await page.goto("/processamento");
  await assentar(page);
  const trilha = page.getByRole("navigation", { name: "Etapas do processamento" });
  expect(await trilha.getByRole("listitem").count()).toBeGreaterThanOrEqual(5);
  await trilha.getByRole("button", { name: /^\d+\. Síntese/ }).click();
  const sintese = page.locator("#etapa-sintese");
  await expect(sintese.getByText(/Dossiê de cada conversa/)).toBeVisible();
  await expect(sintese).toBeInViewport();
  await page.getByRole("button", { name: "Mais ações: Transcrição dos áudios" }).click();
  await expect(page.getByRole("menuitem", { name: "Versões…" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("menu")).toHaveCount(0);
  await page.getByRole("button", { name: /Pré-requisitos ok|pré-requisitos? faltando/ }).click();
  await expect(page.getByText("Pré-requisitos das etapas")).toBeVisible();
  await expect(page.getByText("Whisper", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Fechar", exact: true }).first().click();
});

test("Relatório: a conclusão escrita na janela é gravada e volta ao reabrir", async ({ page }) => {
  const texto = `Conclusão E2E ${Date.now()}`;
  const abrir = async () => {
    await page.goto("/sintese");
    await assentar(page);
    await page.getByRole("button", { name: "Relatório", exact: true }).click();
    await assentar(page);
  };
  await abrir();
  const caixa = page.getByLabel(/^Conclusão/);
  await caixa.fill(texto);
  await expect(page.getByRole("button", { name: "Gerar relatório" })).toBeDisabled();
  await page.getByRole("button", { name: "Salvar conclusão" }).click();
  await expect(page.getByRole("button", { name: "Gerar relatório" })).toBeEnabled();
  await abrir();
  await expect(caixa).toHaveValue(texto);
});

test("Leitor: Selecionar e trocar a relevância não tiram a leitura do lugar", async ({ page }) => {
  await page.goto("/leitor?caso=caso-e2e");
  await assentar(page);
  await page.getByText("Grupo da obra").first().click();
  await expect(page.getByText("reunião no galpão", { exact: true })).toBeVisible();
  const js = <T>(s: string) => page.evaluate((x) => (window as unknown as { eval: (s: string) => unknown }).eval(x) as T, s);
  // textos longos (para um recuo requebrar linhas) e uma relevante a cada 10; lê-se no meio, longe do começo da janela
  await js(`{ const c = CONV.get(S.conv), base = Date.parse("2024-03-01T12:00:00Z");
    c.itens = Array.from({ length: 3000 }, (_, i) => ({ id: 900000 + i, tipo: "texto", texto: ("mensagem " + i + " ").repeat(12),
      ts: new Date(base + i * 60000).toISOString(), de_titular: i % 3 === 0 ? 1 : 0, de: "Fulano",
      ia: { rel: i % 10 === 0 ? 3 : 0, triagem: "ok", cats: [] } }));
    S.jan = null; renderMensagens(); irPara(901500); }`);
  await page.waitForTimeout(1200);
  const y = () => js<number>(`Math.round(document.getElementById("i901500").getBoundingClientRect().top)`);
  const antes = await y();
  const perto = async () => expect(Math.abs((await y()) - antes)).toBeLessThan(4);
  const selecionar = async () => {
    // no celular o botão está na folha de ajustes
    if (celular(page)) await page.locator("[data-ios-ajustes]").click();
    await page.locator(".barra [data-selecionar]").click();
  };
  await selecionar();
  await expect(page.locator("#msgs")).toHaveClass(/selecionando/);
  await perto();
  if (celular(page)) await page.locator("[data-ios-selfim]").click();
  else await selecionar();
  await perto();
  if (celular(page)) return; // a relevância do celular usa o mesmo caminho
  // 901500 é relevante: continua na tela em "Alta" e ao voltar a "Tudo" (que a deixaria fora da janela desenhada)
  for (const nivel of ["Alta", "Tudo"]) {
    await filtros(page);
    await page.locator("#segRel button", { hasText: nivel }).click();
    await perto();
  }
});

test("Leitor: marca pela etiqueta do balão e pela tecla sem Selecionar; Ctrl+clique seleciona", async ({ page }) => {
  test.skip(celular(page), "etiqueta, teclas e Ctrl+clique são do computador; no celular o caminho é o toque longo");
  const nome = "teste e2e etiqueta";
  await apagarMarcador(page, nome);
  try {
    // marcador com tecla (um recém-criado não tem)
    await page.request.post("/api/marcadores", { headers: { "X-Kinsight": "1", "X-Kinsight-Caso": "caso-e2e" }, data: { nome, tecla: "9" } });
    await page.goto("/leitor?caso=caso-e2e");
    await assentar(page);
    await page.getByText("Grupo da obra").first().click();
    const msg = page.locator("#msgs .linha").filter({ hasText: "reunião no galpão" }).first();
    await msg.hover();
    await msg.locator("[data-marc-item]").click();
    await page.locator(`#menuMarc [data-marcar="${nome}"]`).click();
    await expect(msg.locator(".marca", { hasText: nome })).toBeVisible();
    // o menu de uma mensagem fica aberto para pôr ou tirar mais
    await page.locator(`#menuMarc [data-marcar="${nome}"]`).click();
    await expect(msg.locator(".marca", { hasText: nome })).toHaveCount(0);
    await expect(page.locator("#menuMarc")).toBeVisible();
    await page.locator(`#menuMarc [data-marcar="${nome}"]`).click();
    await expect(msg.locator(".marca", { hasText: nome })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.locator("#menuMarc")).toHaveCount(0);
    // tecla com o mouse sobre a mensagem (Shift tira)
    await msg.locator(".bolha").hover();
    await page.keyboard.press(`Shift+Digit9`);
    await expect(msg.locator(".marca", { hasText: nome })).toHaveCount(0);
    await page.keyboard.press(`Digit9`);
    await expect(msg.locator(".marca", { hasText: nome })).toBeVisible();
    // Ctrl+clique seleciona sem entrar no modo; Esc desfaz
    await msg.locator(".bolha").click({ modifiers: ["Control"] });
    await expect(msg).toHaveClass(/marcado/);
    await expect(page.locator("#msgs")).not.toHaveClass(/selecionando/);
    await expect(page.locator(".barra [data-menumarc]")).toBeEnabled();
    await page.keyboard.press("Escape");
    await expect(msg).not.toHaveClass(/marcado/);
  } finally {
    await apagarMarcador(page, nome);
  }
});

test("Leitor no celular: toque longo → Marcadores… abre a lista da mensagem e fecha o menu de ações", async ({ page }) => {
  test.skip(!celular(page), "no computador o caminho é a etiqueta do balão");
  await page.goto("/leitor?caso=caso-e2e");
  await assentar(page);
  await page.getByText("Grupo da obra").first().click();
  await page.locator("#msgs [data-sel] .bolha").filter({ hasText: "reunião no galpão" }).first().dispatchEvent("contextmenu");
  await page.locator("[data-ios-marc]").click();
  await expect(page.locator("#menuMarc")).toContainText("Marcadores da mensagem");
  await expect(page.locator("#iosFolha")).not.toHaveClass(/\bon\b/);
  await expect(page.locator("#iosVeu")).not.toHaveClass(/\bon\b/);
});

test("Análise: a borda do cabeçalho alarga a coluna e a largura fica depois de recarregar", async ({ page }) => {
  test.skip(celular(page), "A Análise é feita para a tela do computador");
  await page.goto("/analise");
  await assentar(page);
  const cabecalho = page.getByRole("columnheader").filter({ hasText: "conversa" });
  const largura = async () => (await cabecalho.boundingBox())!.width;
  const antes = await largura();
  const alca = page.getByRole("separator", { name: "Largura da coluna conversa" });
  const caixa = (await alca.boundingBox())!;
  const [x, y] = [caixa.x + caixa.width / 2, caixa.y + caixa.height / 2];
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + 150, y, { steps: 5 });
  const gravou = page.waitForResponse((r) => r.url().includes("/api/preferencias") && r.request().method() !== "GET");
  await page.mouse.up();
  await expect.poll(largura).toBeGreaterThan(antes + 140);
  await gravou;

  await page.reload();
  await assentar(page);
  await expect.poll(largura).toBeGreaterThan(antes + 140);
  // Volta ao padrão para não mudar o que os outros testes veem.
  const voltou = page.waitForResponse((r) => r.url().includes("/api/preferencias") && r.request().method() !== "GET");
  await alca.dblclick();
  await voltou;
});

test("Hash colado: vira filtro nas buscas e abre o item no campo da barra lateral", async ({ page }) => {
  // O documento do caso sintético: o hash vem da própria API.
  const lista = await (await page.request.get("/api/audios?itens=documento&caso=caso-e2e")).json();
  let id = 0;
  let hash = "";
  for (const i of lista.itens) {
    const d = await (await page.request.get(`/api/audios/${i.id}?caso=caso-e2e`)).json();
    const sha = d.sha256 ?? d.anexos?.find((a: { sha256?: string }) => a.sha256)?.sha256;
    if (sha) [id, hash] = [i.id, sha];
    if (hash) break;
  }
  expect(hash).toHaveLength(64);

  for (const rota of celular(page) ? ["/explorar"] : ["/explorar", "/analise"]) {
    await page.goto(rota);
    await assentar(page);
    await page.locator('[data-atalho="busca"]').fill(hash);
    await expect(page).toHaveURL(new RegExp(`sha256=${hash}`, "i"));
    await assentar(page);
    await expect(page.locator('[data-atalho="busca"]')).toHaveValue("");
    await expect(page.getByRole("button", { name: "Tirar o filtro Hash" })).toBeVisible();
    await expect(page.locator("main").getByText("segue o contrato").first()).toBeVisible();
  }

  await page.goto("/explorar");
  await assentar(page);
  await page.locator('[data-atalho="busca"]').fill("0".repeat(64));
  await expect(page.getByText(/Nenhum item das fontes ativas tem esse hash/)).toBeVisible();

  if (celular(page)) return;
  await page.goto("/");
  await assentar(page);
  const campo = page.getByPlaceholder("Ir para item ou anexo…");
  await campo.fill(hash);
  await campo.press("Enter");
  await expect(page).toHaveURL(new RegExp(`/explorar\\?(audio=${id}|sha256=${hash})`, "i"));
});
