import type { Locator, Page } from "@playwright/test";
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

const FOTO = `arquivo:${"CD".repeat(32)}`;
const carregada = (imagem: Locator) => expect.poll(() => imagem.evaluate((e: HTMLImageElement) => e.naturalWidth)).toBeGreaterThan(0);

/** Nas provas da foto em comum: a miniatura de cada caso carrega, amplia e Escape fecha só a janela de cima. */
async function ampliarFoto(page: Page, bloco: Locator) {
  await carregada(bloco.getByRole("button", { name: "Ampliar foto.jpg" }).locator("img"));
  const originais: string[] = [];
  page.on("request", (r) => {
    if (/\/api\/anexos\/\d+\/arquivo/.test(r.url())) originais.push(r.url());
  });
  expect(originais).toEqual([]);
  await bloco.getByRole("button", { name: "Ampliar foto.jpg" }).click();
  const janela = page.locator(".k-modal").filter({ hasText: /foto\.jpg · #\d+ · Vizinho Beta/ });
  await carregada(janela.getByRole("img", { name: "foto.jpg" }));
  expect(originais).toEqual([expect.stringContaining("caso=vizinho-beta")]);
  await semSobra(page);
  await foto(page, "ampliada");
  // Zoom até o fim: a imagem passa da janela, rola nos dois sentidos, o começo segue alcançável e nada é pedido de novo.
  const barra = janela.getByRole("toolbar", { name: "Zoom da imagem" });
  const area = janela.getByRole("group", { name: "Imagem ampliada" });
  await expect(barra.getByRole("button", { name: "Largura" })).toHaveAttribute("aria-pressed", "true");
  await barra.getByRole("button", { name: "Aumentar" }).click();
  for (let i = 0; i < 16; i++) await page.keyboard.press("+");
  await expect(barra.getByRole("status")).toHaveText("400%");
  const sobra = await area.evaluate((e) => {
    e.scrollTo(0, 0);
    const [a, i] = [e.getBoundingClientRect(), e.querySelector("img")!.getBoundingClientRect()];
    return { x: e.scrollWidth - e.clientWidth, y: e.scrollHeight - e.clientHeight, esquerda: i.left - a.left, topo: i.top - a.top };
  });
  expect(Math.min(sobra.x, sobra.y)).toBeGreaterThan(0);
  expect(Math.min(sobra.esquerda, sobra.topo)).toBeGreaterThanOrEqual(0);
  await semSobra(page);
  await foto(page, "ampliada-zoom");
  await barra.getByRole("button", { name: "Inteira" }).click();
  expect(await area.evaluate((e) => [e.scrollWidth - e.clientWidth, e.scrollHeight - e.clientHeight])).toEqual([0, 0]);
  expect(originais).toHaveLength(1);
  await page.keyboard.press("Escape");
  await expect(janela).toHaveCount(0);
}

const noCelular = () => test.info().project.name === "celular";

/** Uma aba da mesa (as do dockview não são botões). */
const abaDaMesa = (page: Page, nome: string) => page.locator(".k-aba", { hasText: new RegExp(`^${nome}$`) });

/** O arranjo da mesa fica no servidor, que é dividido: cada teste deixa o padrão para o seguinte. */
test.afterEach(async ({ page }) => {
  if (noCelular()) return;
  // fecha a página antes, para uma gravação atrasada do arranjo não vir depois da limpeza
  await page.goto("about:blank");
  const prefs = (await (await page.request.get("/api/preferencias")).json()) as { pc: Record<string, unknown> };
  const dados = Object.fromEntries(Object.entries(prefs.pc).filter(([k]) => !k.startsWith("entre_casos.")));
  expect((await page.request.put("/api/preferencias/pc", { data: { dados }, headers: { "X-Kinsight": "1" } })).ok()).toBe(true);
});

/** Foto nos temas claro, escuro e de alto contraste, trocando só a classe da página (a preferência fica no servidor, que é dividido). */
async function fotoNosTemas(page: Page, nome: string) {
  for (const tema of ["light", "dark", "contraste"]) {
    await page.evaluate((t) => {
      document.documentElement.classList.toggle("light", t === "light");
      document.documentElement.classList.toggle("dark", t !== "light");
      document.documentElement.classList.toggle("contraste", t === "contraste");
    }, tema);
    await foto(page, `${nome}-${tema}`);
  }
}

test("mesa no computador: seletor, filtros, provas, abrir no caso, decidir, descartar e ignorar", async ({ page, context }) => {
  test.skip(noCelular(), "a mesa é só do computador");
  const provas: string[] = [];
  page.on("request", (r) => {
    if (new URL(r.url()).pathname === "/api/entre-casos/chave") provas.push(r.url());
  });
  await page.goto("/entre-casos");
  await assentar(page);
  const seletor = page.getByRole("button", { name: /^Casos: / });
  await expect(seletor).toHaveText("Casos: todos (2)");
  const chave = page.locator(`[data-chave="${COMUM}"]`);
  await expect(chave).toContainText("conversou com");
  await expect(page.getByRole("columnheader", { name: "Vizinho Beta" })).toBeVisible();
  await semSobra(page);
  // A página não rola: cada painel rola por dentro.
  expect(await page.evaluate(() => document.documentElement.scrollHeight - window.innerHeight)).toBeLessThanOrEqual(0);

  await seletor.click();
  await expect(page.locator('[data-caso="caso-e2e"]')).toContainText("sem autorização");
  await expect(page.locator('[data-caso="caso-e2e"]').getByRole("option")).toBeDisabled();
  await foto(page, "seletor");
  await page.getByRole("button", { name: "Só Vizinho Beta" }).click();
  await expect(seletor).toContainText("Casos: 1 de 2");
  await expect(page).toHaveURL(/casos=vizinho-beta/);
  await expect(page.getByText("entre Vizinho Beta e os outros")).toBeVisible();
  await expect(chave).toBeVisible();
  await seletor.click();
  await page.getByRole("option", { name: "Todos os casos" }).click();
  await page.keyboard.press("Escape");
  await expect(page).not.toHaveURL(/casos=/);

  const filtros = page.locator(".dv-groupview").getByRole("group", { name: /^(Tipo de dado|Força|Decisão)$/ });
  const tipo = page.getByRole("group", { name: "Tipo de dado" });
  await expect(filtros).toHaveCount(3);
  await tipo.getByRole("button", { name: /CPF/ }).click();
  await expect(page).toHaveURL(/tipos=cpf/);
  await expect(chave).toHaveCount(0);
  await expect(page.locator('[data-chave="cpf:52998224725"]')).toBeVisible();
  await page.getByRole("button", { name: "Limpar filtro" }).click();
  await expect(page).not.toHaveURL(/tipos=/);
  await page.getByRole("columnheader", { name: "Dado em comum" }).getByRole("button").click();
  await expect(page.getByRole("columnheader", { name: "Dado em comum" })).toHaveAttribute("aria-sort", "ascending");
  await assentar(page);

  // Só o clique (ou Enter) lê provas: as setas não.
  const faixa = page.getByRole("region", { name: "Provas lado a lado" });
  await expect(faixa).toHaveText("Clique numa linha para ver as provas de cada caso");
  await foto(page, "mesa-sem-chave");
  await page.locator("[data-chave]").first().focus();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("ArrowUp");
  expect(provas).toEqual([]);
  await chave.click();
  const painel = page.getByRole("region", { name: "Provas lado a lado" });
  await expect(painel.locator('[data-bloco="vizinho-alfa"]')).toContainText(/#\d+/);
  await expect(painel).toContainText("SHA-256");
  await expect(page).toHaveURL(/chave=telefone/);
  await assentar(page);
  await expect(chave).toBeInViewport();
  // Com dois casos, as duas colunas de provas e a da decisão cabem sem rolar para o lado.
  expect(
    await painel
      .locator("[data-bloco]")
      .first()
      .evaluate((e) => e.parentElement!.scrollWidth - e.parentElement!.clientWidth),
  ).toBeLessThanOrEqual(0);
  await fotoNosTemas(page, "mesa");

  const lembrado = await page.evaluate(() => localStorage.getItem("kinsight.caso"));
  for (const [destino, rota] of [
    ["Conversa", /\/conversas\/\d+\?.*audio=\d+/],
    ["Explorador", /\/explorar/],
    ["Análise", /\/analise/],
  ] as const) {
    const [aba] = await Promise.all([
      context.waitForEvent("page"),
      painel
        .locator('[data-bloco="vizinho-beta"]')
        .getByRole("link", { name: `Abrir em ${destino}` })
        .first()
        .click(),
    ]);
    const problemas = vigiar(aba);
    await assentar(aba);
    await expect(aba).toHaveURL(rota);
    await expect(aba.getByText("529.982.247-25", { exact: false }).first()).toBeVisible();
    if (destino === "Conversa")
      expect(await aba.evaluate(() => [sessionStorage.getItem("kinsight.caso.aba"), localStorage.getItem("kinsight.caso")])).toEqual([
        "vizinho-beta",
        lembrado,
      ]);
    expect(problemas).toEqual([]);
    await aba.close();
  }

  const par = painel.locator('[data-par="vizinho-alfa,vizinho-beta"]');
  await par.getByRole("textbox").fill("Mesmo interlocutor nos dois");
  await par.getByRole("button", { name: "Confirmar" }).click();
  await expect(par).toContainText("Confirmado pelo analista: Mesmo interlocutor nos dois");
  await expect(chave).toContainText("confirmado");
  await foto(page, "mesa-decisao");
  await par.getByRole("button", { name: "Desfazer" }).click();
  await expect(par.getByRole("button", { name: "Confirmar" })).toBeVisible();

  await par.getByRole("textbox").fill("Homônimo");
  await par.getByRole("button", { name: "Descartar" }).click();
  await expect(par).toContainText("Descartado pelo analista");
  await expect(chave).toHaveCount(0);
  await painel.getByRole("button", { name: "Fechar as provas" }).click();
  await page.getByRole("button", { name: "Descartados" }).click();
  const janela = page.locator(".k-modal");
  const descartado = janela.locator("[data-descartado^=telefone]");
  await expect(descartado).toContainText("Nota: Homônimo");
  await descartado.getByRole("button", { name: "Ver provas" }).click();
  await expect(janela).toHaveCount(0);
  await expect(par).toContainText("Descartado pelo analista");
  await page.getByRole("button", { name: "Descartados" }).click();
  await descartado.getByRole("button", { name: "Desfazer" }).click();
  await expect(janela).toContainText("Nada descartado");
  await janela.getByRole("button", { name: "Fechar" }).click();
  await expect(chave).toBeVisible();

  await painel.getByRole("button", { name: "Ignorar em todos os casos" }).click();
  await painel.getByRole("textbox", { name: "Motivo para ignorar" }).fill("Número de teste do órgão");
  await painel.getByRole("button", { name: "Ignorar", exact: true }).click();
  await expect(painel).toContainText("Ignorada em todos os casos");
  await expect(chave).toHaveCount(0);
  await page.getByRole("button", { name: "Chaves ignoradas" }).click();
  await expect(janela).toContainText("Número de teste do órgão");
  await janela.getByRole("button", { name: "Deixar de ignorar" }).click();
  await expect(janela).toContainText("Nenhuma chave ignorada");
  await janela.getByRole("button", { name: "Fechar" }).click();
  await expect(chave).toBeVisible();

  await page.getByRole("textbox", { name: "Onde aparece" }).fill("529.982.247-25");
  await page.getByRole("button", { name: "Procurar" }).click();
  await expect(painel.locator('[data-detalhe="cpf:52998224725"]')).toContainText("citado em mensagem");

  // Só os dois vizinhos: indexar o "Caso E2E" mudaria o que os outros testes esperam dele.
  for (const nome of ["Vizinho Alfa", "Vizinho Beta"]) {
    await seletor.click();
    await page.getByRole("button", { name: `Só ${nome}` }).click();
    await seletor.click();
    await page.getByRole("button", { name: "Atualizar índices (1)" }).click();
    await expect(page.getByText("Índice atualizado.").first()).toBeVisible({ timeout: 30_000 });
    await expect(page.getByText("Índice atualizado.")).toHaveCount(0, { timeout: 15_000 });
    await page.keyboard.press("Escape");
  }
  await assentar(page);
  await expect(chave).toBeVisible();
});

test("mesa no computador: matriz, ligações e linha do tempo", async ({ page }) => {
  test.skip(noCelular(), "a mesa é só do computador");
  const cruzamentos: string[] = [];
  page.on("request", (r) => {
    if (new URL(r.url()).pathname === "/api/entre-casos") cruzamentos.push(r.url());
  });
  await page.goto("/entre-casos");
  await assentar(page);
  const estado = page.getByRole("status").filter({ hasText: /em comum/ });
  const total = await estado.textContent();
  expect(cruzamentos).toHaveLength(1);

  await abaDaMesa(page, "Matriz").click();
  await expect(page).toHaveURL(/ver=matriz/);
  const matriz = page.getByRole("table", { name: "Matriz de casos" });
  const numeros = matriz.locator('[data-par="vizinho-alfa,vizinho-beta"]');
  await expect(numeros).toHaveCount(2); // simétrica
  await expect(page.getByRole("table", { name: "Por tipo de dado" })).toBeVisible();
  // o painel das provas continua à vista, sem ler nada
  await expect(page.getByRole("region", { name: "Provas lado a lado" })).toHaveText("Clique numa linha para ver as provas de cada caso");
  await semSobra(page);
  await fotoNosTemas(page, "matriz");
  const n = Number(await numeros.first().textContent());
  expect(total).toContain(`${n} chave`);
  await numeros.first().click();
  await expect(page).not.toHaveURL(/ver=|casos=/);
  await expect(estado).toHaveText(total!);
  await expect(page.locator("[data-chave]")).toHaveCount(n);

  await abaDaMesa(page, "Ligações").click();
  await expect(page).toHaveURL(/ver=ligacoes/);
  await expect(page.locator("[data-no]")).toHaveCount(2);
  const ligacao = page.locator('[data-par="vizinho-alfa,vizinho-beta"]');
  await expect(ligacao).toHaveText(String(n));
  await expect(page.getByRole("region", { name: "Provas lado a lado" })).toHaveText("Clique numa linha para ver as provas de cada caso");
  await semSobra(page);
  await fotoNosTemas(page, "ligacoes");
  await ligacao.click();
  await expect(page).not.toHaveURL(/ver=|casos=/);
  await expect(estado).toHaveText(total!);

  await abaDaMesa(page, "Linha do tempo").click();
  await expect(page).toHaveURL(/ver=tempo/);
  const linha = page.locator(`[data-chave="${COMUM}"]`);
  await expect(linha.locator('[data-barra="vizinho-alfa"]')).toHaveAttribute("aria-label", /Vizinho Alfa: .*\d{2}\/\d{2}\/\d{4}/);
  await expect(linha.locator("[data-barra]")).toHaveCount(2);
  expect((await linha.locator('[data-barra="vizinho-alfa"] span').first().boundingBox())!.width).toBeGreaterThanOrEqual(5);
  await expect(page.locator("[data-marca]").first()).toBeVisible();
  // Trocar de visão não cruza (nem registra na auditoria) de novo.
  expect(cruzamentos).toHaveLength(1);
  await linha.click();
  const painel = page.getByRole("region", { name: "Provas lado a lado" });
  await expect(painel.locator('[data-bloco="vizinho-alfa"]')).toContainText(/#\d+/);
  await assentar(page);
  await semSobra(page);
  expect(await page.evaluate(() => document.documentElement.scrollHeight - window.innerHeight)).toBeLessThanOrEqual(0);
  await fotoNosTemas(page, "tempo");
  await page.getByRole("combobox", { name: "Ordem" }).selectOption("primeira");
  await expect(page).toHaveURL(/ordenar=primeira/);
  await assentar(page);
  await expect(linha).toBeVisible();
});

test("mesa no computador: arrumar os painéis não consulta de novo, e o arranjo fica", async ({ page }) => {
  test.skip(noCelular(), "a mesa é só do computador");
  const consultas: string[] = [];
  page.on("request", (r) => {
    const caminho = new URL(r.url()).pathname;
    if (caminho === "/api/entre-casos" || caminho === "/api/entre-casos/chave") consultas.push(caminho);
  });
  await page.goto("/entre-casos");
  await assentar(page);
  // os filtros são linhas clicáveis, como as da Análise
  await expect(page.getByRole("group", { name: "Tipo de dado" }).getByRole("button").first()).toBeVisible();
  await expect(page.locator(".dv-groupview input[type=checkbox]")).toHaveCount(0);
  const chave = page.locator(`[data-chave="${COMUM}"]`);
  await chave.focus();
  await page.keyboard.press("Enter");
  const provas = page.getByRole("region", { name: "Provas lado a lado" });
  await expect(provas.locator('[data-bloco="vizinho-alfa"]')).toContainText(/#\d+/);
  // abrir as provas não tira o foco da linha
  await expect(chave).toBeFocused();
  await assentar(page);
  expect(consultas).toEqual(["/api/entre-casos", "/api/entre-casos/chave"]);

  const grupo = (nome: string) => page.locator(".dv-groupview").filter({ has: abaDaMesa(page, nome) });
  await grupo("Provas")
    .getByTitle(/^Minimizar/)
    .click();
  await expect(provas).toBeHidden();
  await page.getByRole("button", { name: "Provas", exact: true }).click();
  await expect(provas.locator('[data-bloco="vizinho-alfa"]')).toBeVisible();
  // com a tabela maximizada, abrir uma chave mostra as provas
  await grupo("Tabela")
    .getByTitle(/^Maximizar/)
    .click();
  await expect(provas).toBeHidden();
  await chave.click();
  await expect(provas.locator('[data-bloco="vizinho-alfa"]')).toBeVisible();

  await page.getByRole("button", { name: "Horizontal" }).click();
  await expect(page.getByRole("button", { name: "Vertical" })).toBeVisible();
  const [tabela, direita] = [(await grupo("Tabela").boundingBox())!, (await grupo("Provas").boundingBox())!];
  expect(direita.x).toBeGreaterThan(tabela.x + tabela.width - 2);
  // estreitas, as provas empilham os casos em vez de rolar para o lado
  await expect(provas.locator('[data-bloco="vizinho-alfa"]')).toBeVisible();
  const [alfa, beta] = [
    (await provas.locator('[data-bloco="vizinho-alfa"]').boundingBox())!,
    (await provas.locator('[data-bloco="vizinho-beta"]').boundingBox())!,
  ];
  expect(beta.y).toBeGreaterThan(alfa.y + alfa.height - 2);
  await semSobra(page);
  await foto(page, "mesa-vertical");

  await grupo("Provas")
    .getByTitle(/^Minimizar/)
    .click();
  await expect(page.getByText("Minimizados:")).toBeVisible();
  // a gravação espera uma pausa
  await page.waitForTimeout(1500);
  await page.reload();
  await assentar(page);
  await expect(page.getByText("Minimizados:")).toBeHidden(); // o link traz a chave: as provas aparecem
  await expect(page.getByRole("button", { name: "Vertical" })).toBeVisible();
  await page.getByRole("button", { name: "Fechar as provas" }).click();
  await grupo("Provas")
    .getByTitle(/^Minimizar/)
    .click();
  await page.waitForTimeout(1500);
  await page.reload();
  await assentar(page);
  await expect(page.getByText("Minimizados:")).toBeVisible();
  const depoisDeRecarregar = consultas.length;
  await page.getByRole("button", { name: "Provas", exact: true }).click();
  await page.getByRole("button", { name: "Restaurar" }).click();
  await page.getByRole("button", { name: "Vertical" }).click();
  await expect(page.getByRole("button", { name: "Horizontal" })).toBeVisible();
  await abaDaMesa(page, "Matriz").click();
  await abaDaMesa(page, "Tabela").click();
  await assentar(page);
  expect(consultas).toHaveLength(depoisDeRecarregar);
});

test("miniaturas do arquivo em comum: tabela, linha do tempo, provas e ampliada", async ({ page }) => {
  await page.goto("/entre-casos?fora=caso-e2e");
  await assentar(page);
  const linha = page.locator(`[data-chave="${FOTO}"]`);
  if (noCelular()) {
    await linha.getByRole("button", { name: "Ver provas" }).click();
    const janela = page.locator(".k-modal");
    const bloco = janela.locator('[data-bloco="vizinho-beta"]');
    await carregada(bloco.getByRole("button", { name: "Ampliar foto.jpg" }).locator("img"));
    await semSobra(page);
    await fotoNosTemas(page, "provas-foto");
    await ampliarFoto(page, bloco);
    // Escape fechou só a ampliada: as provas seguem abertas.
    await expect(bloco).toBeVisible();
  } else {
    await carregada(linha.locator("img"));
    await semSobra(page);
    await fotoNosTemas(page, "tabela-foto");
    await linha.click();
    const painel = page.getByRole("region", { name: "Provas lado a lado" });
    await carregada(painel.locator('[data-bloco="vizinho-alfa"]').getByRole("button", { name: "Ampliar foto.jpg" }).locator("img"));
    await assentar(page);
    await semSobra(page);
    await fotoNosTemas(page, "provas-foto");
    await ampliarFoto(page, painel.locator('[data-bloco="vizinho-beta"]'));
    await abaDaMesa(page, "Linha do tempo").click();
    await carregada(linha.locator("img"));
    await foto(page, "tempo-foto");
  }
});

test("cruzamento entre casos no telefone: lista, provas, abrir no caso, decidir, ignorar e estado vazio", async ({ page, context }) => {
  test.skip(!noCelular(), "a tela em coluna é a do telefone");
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
  await expect(janela.getByRole("link", { name: "Abrir em Análise" })).toHaveCount(0);
  const [outra] = await Promise.all([
    context.waitForEvent("page"),
    janela.locator('[data-bloco="vizinho-beta"]').getByRole("link", { name: "Abrir em Explorador" }).first().click(),
  ]);
  const erros = vigiar(outra);
  await assentar(outra);
  await expect(outra).toHaveURL(/\/explorar/);
  await expect(outra.getByText("529.982.247-25", { exact: false }).first()).toBeVisible();
  await foto(outra, "no-caso-explorador");
  expect(erros).toEqual([]);
  await outra.close();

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
  // a mesa (dockview) tem uma região de anúncios vazia, também com role="alert"
  await expect(page.getByRole("alert").filter({ hasText: /./ })).toContainText("não existe ou você não tem acesso");
  await expect(page).not.toHaveURL(/caso=/);
  if (noCelular()) await expect(page.locator('[data-caso="vizinho-alfa"]')).toBeVisible();
  else await expect(page.getByRole("button", { name: "Casos: todos (2)" })).toBeVisible();
});

test("mensagens em comum lado a lado e a planilha do cruzamento", async ({ page, context }) => {
  await page.goto("/entre-casos?fora=caso-e2e");
  await assentar(page);
  const pedidos: string[] = [];
  page.on("request", (r) => {
    const caminho = new URL(r.url()).pathname;
    if (caminho.startsWith("/api/entre-casos/mensagens")) pedidos.push(caminho);
  });
  // no computador é uma aba da mesa; no telefone, um botão
  await (noCelular() ? page.getByRole("button", { name: "Mensagens em comum" }) : abaDaMesa(page, "Mensagens em comum")).click();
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
