import { expect, test as base, type Page } from "@playwright/test";
import { API } from "../src/portatil/paridade/mapa";

// Caso portátil aberto do DISCO (file://), sem servidor: a casca, o leitor com a conversa carregada sob demanda, a
// busca global pelo índice e a volta. Qualquer requisição que não seja do próprio pacote (file:, data:, blob:) é falha.
const test = base.extend<{ problemas: string[] }>({
  problemas: [
    async ({ page }, usar) => {
      const problemas: string[] = [];
      page.on("pageerror", (e) => problemas.push(`erro de JavaScript: ${e.message}`));
      page.on("console", (m) => m.type() === "error" && problemas.push(`console: ${m.text().slice(0, 300)}`));
      page.on("request", (r) => {
        if (!/^(file|data|blob):/.test(r.url())) problemas.push(`requisição de fora do pacote: ${r.url()}`);
      });
      await usar(problemas);
      expect(problemas, "problemas registrados pela página").toEqual([]);
    },
    { auto: true },
  ],
});

// rootDir é a pasta dos testes (web/e2e) + o pacote que o servidor_e2e gerou (--portatil).
const url = (arquivo: string) => `file:///${test.info().config.rootDir.replace(/\\/g, "/").replace(/^\//, "")}/.sessao/portatil/pacote/${arquivo}`;

// No PC, relevância e marcador ficam no painel "Filtros ▾" da barra do leitor (abre se ainda não estiver aberto; no celular não existe).
const filtros = async (page: Page) => {
  const botao = page.locator("[data-menufiltros]");
  if ((await botao.isVisible()) && (await botao.getAttribute("aria-expanded")) !== "true") await botao.click();
};

const celular = (page: Page) => (page.viewportSize()?.width ?? 0) < 768;

// Menu retrátil e tema da casca do pacote: trilho de ícones no computador (links achados pelo nome), tema trocado e lembrado entre visitas.
test("Casca: o menu recolhe em trilho de ícones e o tema troca e fica lembrado", async ({ page }) => {
  test.skip(celular(page), "no celular a casca é uma faixa no topo; o trilho é do computador");
  await page.goto(url("index.html"));
  const barra = page.locator("aside[data-retraido]");
  await expect(barra).toHaveAttribute("data-retraido", "false");
  const largura = (await barra.boundingBox())!.width;
  await page.getByRole("button", { name: "Recolher o menu" }).click();
  await expect(barra).toHaveAttribute("data-retraido", "true");
  await expect.poll(async () => (await barra.boundingBox())!.width).toBeLessThan(largura / 2);
  await expect(barra.getByRole("link", { name: "Integridade e custódia" })).toBeVisible(); // só o ícone, o nome segue achável
  await page.getByRole("button", { name: "Tema claro" }).click();
  await expect(page.locator("html")).toHaveClass(/light/);
  await page.getByRole("button", { name: "Tema escuro" }).click();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await page.getByRole("button", { name: "Tema claro" }).click();
  await page.reload();
  await expect(page.locator("aside[data-retraido]")).toHaveAttribute("data-retraido", "true");
  await expect(page.locator("html")).toHaveClass(/light/);
  await page.getByRole("button", { name: "Expandir o menu" }).click();
  await expect(page.getByText("somente leitura").first()).toBeVisible();
});

test("Casca: início, menu e integridade", async ({ page }) => {
  await page.goto(url("index.html"));
  await expect(page.getByRole("heading", { name: "Caso E2E" })).toBeVisible();
  await expect(page.getByText("somente leitura").first()).toBeVisible();
  await expect(page.getByText("Conversas", { exact: true }).first()).toBeVisible();
  await expect(page.getByRole("link", { name: "Vozes e rostos", exact: true })).toBeVisible(); // o último módulo da F4
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);

  await page.getByRole("link", { name: "Integridade e custódia" }).click();
  await expect(page.getByRole("heading", { name: "Integridade e custódia" })).toBeVisible();
  await expect(page.getByText("Como conferir que nada mudou")).toHaveCount(0);
  await expect(page.getByText(/SHA-256 do arquivo de origem/).first()).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
});

test("Menu: só os módulos escolhidos aparecem, sem item esmaecido, e todo ícone fica visível", async ({ page }) => {
  await page.goto(urlDe("pacote-enxuto", "index.html"));
  const menu = page.getByRole("navigation", { name: "Módulos do pacote" });
  for (const nome of ["Início", "Conversas e mídias", "Integridade e custódia", "Painel"]) await expect(menu.getByRole("link", { name: nome })).toBeVisible();
  for (const nome of ["Pessoas", "Financeiro e PIX", "Síntese da IA", "Contatos, ligações e apagados", "Rede de vínculos", "Vozes e rostos"])
    await expect(menu.getByText(nome)).toHaveCount(0);
  await expect(page.getByText(/módulos não foram incluídos neste pacote/)).toBeVisible();
  await expect(page.getByText("não incluído neste pacote", { exact: true })).toHaveCount(0);
  // pacote completo: nenhum ícone encolhe a zero (título longo quebra de linha em vez de esmagar o ícone)
  await page.goto(url("index.html"));
  const larguras = await page.locator("nav[aria-label='Módulos do pacote'] svg").evaluateAll((l) => l.map((e) => e.getBoundingClientRect().width));
  expect(larguras.length).toBeGreaterThan(8);
  for (const w of larguras) expect(w).toBeGreaterThanOrEqual(15);
});

test("Conversas: abre do disco, carrega a conversa sob demanda, busca em todo o caso e volta", async ({ page }) => {
  await page.goto(url("index.html"));
  await page.getByRole("link", { name: "Abrir as conversas" }).click();
  await expect(page).toHaveURL(/conversas\.html$/);
  const lista = page.locator("#lista .conv");
  await expect(lista.first()).toBeVisible();
  const n = await lista.count();
  expect(n).toBeGreaterThan(1);

  // nada da conversa estava na página: abrir uma carrega os arquivos de dados dela
  const pedidos: string[] = [];
  page.on("request", (r) => /dados\/conversas\//.test(r.url()) && pedidos.push(r.url()));
  await lista.first().click();
  await expect(page.locator("#msgs .bolha").first()).toBeVisible();
  expect(pedidos.length).toBeGreaterThanOrEqual(2); // cabeçalho + ao menos um bloco

  // busca global: pelo índice (palavra no texto das mensagens, não só no nome da conversa)
  if (celular(page)) await page.locator("[data-voltar]").first().click();
  await page.locator("#buscaConv").fill("tudo");
  await expect(page.locator("#lista .conv .prev", { hasText: "Encontrado na mensagem" }).first()).toBeVisible();
  await page.locator("#lista .conv", { hasText: "Encontrado na mensagem" }).first().click();
  await expect(page.locator("#msgs .bolha").first()).toBeVisible();
  if (celular(page)) await page.locator("[data-voltar]").first().click();
  // palavra de uma letra é ignorada, e a lista avisa
  await page.locator("#buscaConv").fill("tudo x");
  await expect(page.locator("#lista .aviso-busca")).toContainText("“x”");
  await page.locator("#buscaConv").fill("palavraqueNaoexiste");
  await expect(page.getByText("Nenhuma conversa encontrada.")).toBeVisible();

  // de volta ao caso (no celular a lista já está na tela)
  await page.locator("#voltarApp").click();
  await expect(page).toHaveURL(/index\.html$/);
  await expect(page.getByRole("heading", { name: "Caso E2E" })).toBeVisible();
});

// Pedidos de dados sem resposta no pacote (adaptador): nenhuma página do pacote pode ter pedido o que não foi gravado.
const faltas = (page: Page) => page.evaluate(() => (window as unknown as { K?: { faltas?: string[] } }).K?.faltas ?? []);

test("Painel: abas do pacote, sem pedidos sem resposta, e links para o leitor ou 'não incluído'", async ({ page }) => {
  await page.goto(url("index.html"));
  await page.getByRole("link", { name: "Painel", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Painel", exact: true })).toBeVisible();
  // só o que o pacote leva: Pessoas e alvos (aba), Andamento e Custódia não existem
  for (const aba of ["Visão geral", "Tempo e comportamento", "Comunicação", "Conteúdo e achados", "Dinheiro"])
    await expect(page.getByRole("tab", { name: aba })).toBeVisible();
  for (const aba of ["Pessoas e alvos", "Andamento", "Integridade e custódia"]) await expect(page.getByRole("tab", { name: aba })).toHaveCount(0);
  await expect(page.getByText("Volume por tipo")).toBeVisible();
  await expect(page.getByText("Fios para acompanhar")).toHaveCount(0); // bloco do caso inteiro: fora
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);

  await page.getByRole("tab", { name: "Tempo e comportamento" }).click();
  await expect(page.getByText("Período do dia")).toBeVisible();
  await page.getByRole("tab", { name: "Conteúdo e achados" }).click();
  await expect(page.getByText("Categorias", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("Temas", { exact: true })).toHaveCount(0);
  await page.getByRole("tab", { name: "Dinheiro" }).click();
  await expect(page.getByText("Valores citados por mês")).toBeVisible();
  await expect(page.getByText("Contas ligadas às chaves PIX")).toHaveCount(0);

  // um link do Painel para uma página que o pacote não tem
  await page.getByRole("tab", { name: "Visão geral" }).click();
  await page.getByRole("button", { name: /Apagados no aparelho/ }).click();
  await expect(page.getByRole("heading", { name: "Não incluído neste pacote" })).toBeVisible();
  expect(await faltas(page)).toEqual([]);

  // a conversa da lista de Comunicação abre no leitor, pelo endereço com hash
  await page.getByRole("link", { name: "Painel", exact: true }).click();
  await page.getByRole("tab", { name: "Comunicação" }).click();
  await page.locator("main button.w-full").first().click();
  await expect(page).toHaveURL(/conversas\.html#conversa=\d+/);
  await expect(page.locator("#msgs .bolha").first()).toBeVisible();
});

test("Pessoas: lista, perfil carregado sob demanda, busca local e conversa no leitor", async ({ page }) => {
  const pedidos: string[] = [];
  page.on("request", (r) => /dados\/pessoas\//.test(r.url()) && pedidos.push(r.url()));
  await page.goto(url("index.html"));
  await page.getByRole("link", { name: "Pessoas", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Pessoas", exact: true })).toBeVisible();
  await expect(page.getByText("Pessoa E2E").first()).toBeVisible();
  await expect(page.getByText("Conversas (").or(page.getByText("Conversas")).first()).toBeVisible();
  expect(pedidos.length).toBeGreaterThanOrEqual(1); // o perfil veio de um arquivo à parte, na hora
  // nada de ações de escrita no pacote
  await expect(page.getByRole("button", { name: /Cadastrar|Mesclar|Excluir/ })).toHaveCount(0);
  // busca local por nome e sem resultado
  await page.getByPlaceholder("Nome, apelido ou telefone").fill("e2e");
  await expect(page.getByText("Pessoa E2E").first()).toBeVisible();
  await page.getByPlaceholder("Nome, apelido ou telefone").fill("zzzinexistente");
  await expect(page.getByText("Ninguém cadastrado ainda")).toBeVisible();
  expect(await faltas(page)).toEqual([]);
});

test("Identificadores: lista do pacote, filtros no navegador e zero pedidos sem resposta", async ({ page }) => {
  await page.goto(url("index.html"));
  await page.getByRole("link", { name: "Identificadores citados", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Identificadores citados" })).toBeVisible();
  await page.getByRole("button", { name: "Todos" }).first().click(); // com mais de uma fonte, o padrão é "Em 2+ aparelhos"
  await expect(page.getByText("123.456.789-09")).toBeVisible(); // o CPF que o teste pôs em dois itens
  await page.getByPlaceholder("Procurar valor…").fill("123456");
  await expect(page.getByText("123.456.789-09")).toBeVisible();
  await expect(page.getByRole("button", { name: /Cadastrar|Confirmar|Descartar/ })).toHaveCount(0);
  await page.getByPlaceholder("Procurar valor…").fill("zzzinexistente");
  await expect(page.getByText("Nada com esses filtros neste pacote.")).toBeVisible();
  expect(await faltas(page)).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
});

test("Financeiro: chaves PIX do cadastro e zero pedidos sem resposta", async ({ page }) => {
  await page.goto(url("index.html"));
  await page.getByRole("link", { name: "Financeiro e PIX", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Financeiro e PIX" })).toBeVisible();
  await expect(page.getByText("chave-pix-e2e@exemplo.com")).toBeVisible();
  await expect(page.getByText("Titular PIX E2E").first()).toBeVisible();
  expect(await faltas(page)).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
});

test("Síntese da IA: fatos e linha do tempo do pacote, filtros no navegador e zero pedidos sem resposta", async ({ page }) => {
  await page.goto(url("index.html"));
  await page.getByRole("link", { name: "Síntese da IA", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Síntese da IA" })).toBeVisible();
  await page.getByRole("button", { name: "Fatos", exact: true }).click(); // a primeira aba é a de dossiês
  await expect(page.getByText("Fato E2E de pagamento")).toBeVisible();
  await expect(page.getByRole("button", { name: /Confirmar|Descartar/ })).toHaveCount(0); // só leitura
  await page.getByPlaceholder("Descrição, parte, valor…").fill("zzzinexistente");
  await expect(page.getByText("Fato E2E de pagamento")).toHaveCount(0);
  await page.getByPlaceholder("Descrição, parte, valor…").fill("pagamento");
  await expect(page.getByText("Fato E2E de pagamento")).toBeVisible();
  await page.getByRole("button", { name: "Linha do tempo" }).click();
  await expect(page.getByText("Fato E2E de pagamento")).toBeVisible();
  expect(await faltas(page)).toEqual([]);
  // a referência #N do fato leva ao leitor, na conversa e NA mensagem (endereço com &item=)
  await page.getByRole("button", { name: "Fatos", exact: true }).click();
  const ref = page.getByRole("button", { name: /^#\d+$/ }).first();
  const item = (await ref.textContent())!.slice(1);
  await ref.click();
  await expect(page).toHaveURL(new RegExp(`conversas\\.html#conversa=\\d+&item=${item}$`));
  await expect(page.locator(`#i${item}`)).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
});

test("Síntese da IA: dossiês, temas e fios do pacote do caso inteiro, abertos no navegador e zero pedidos sem resposta", async ({ page }) => {
  await page.goto(url("index.html"));
  await page.getByRole("link", { name: "Síntese da IA", exact: true }).click();
  // no celular lista e detalhe são telas separadas: toca no primeiro da lista para abrir o detalhe
  const abrirDetalhe = async () => celular(page) && (await page.locator(".k-md-lista button").first().click());
  // a primeira aba é a de dossiês, como na interface; o dossiê lê o arquivo da conversa quando a aba abre
  await abrirDetalhe();
  await expect(page.getByText("Dossiê E2E da conversa")).toBeVisible();
  await expect(page.getByRole("button", { name: /Redigir|Atualizar|Marcar como revisado/ })).toHaveCount(0); // só leitura
  await page.getByRole("button", { name: "Temas", exact: true }).click();
  await expect(page.getByText("Descrição do tema").first()).toBeVisible();
  await abrirDetalhe();
  await expect(page.getByText("Resumo E2E do item")).toBeVisible();
  await expect(page.getByRole("button", { name: /Renomear/ })).toHaveCount(0);
  await page.getByRole("button", { name: "Fios abertos", exact: true }).click();
  await expect(page.getByText("Fio E2E pendente")).toBeVisible();
  await expect(page.getByRole("combobox")).toHaveCount(1); // só o filtro por decisão: sem o seletor de decisão do fio
  await page.getByRole("button", { name: "Encerrados pela IA" }).click();
  await expect(page.getByText("Fio E2E pendente")).toHaveCount(0);
  expect(await faltas(page)).toEqual([]);
  // um item do tema abre o leitor na conversa, no item
  await page.getByRole("button", { name: "Temas", exact: true }).click();
  await abrirDetalhe();
  await page.getByText("Resumo E2E do item").click();
  await expect(page).toHaveURL(/conversas\.html#conversa=\d+&item=\d+$/);
});

test("Contatos, ligações e apagados: três listas do pacote, filtros no navegador e links para o leitor", async ({ page }) => {
  await page.goto(url("index.html"));
  await page.getByRole("link", { name: "Contatos, ligações e apagados", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Contatos, ligações e apagados" })).toBeVisible();
  await expect(page.getByText("Contato Um").first()).toBeVisible();
  await page.getByPlaceholder("Procurar…").fill("zzzinexistente");
  await expect(page.getByText("Nenhum contato")).toBeVisible();
  await page.getByPlaceholder("Procurar…").fill("contato um");
  await expect(page.getByText("Contato Um").first()).toBeVisible();
  await page.getByRole("button", { name: /^Ligações/ }).click();
  await expect(page.getByText("Ligação feita (atendida)")).toBeVisible();
  await page.getByRole("button", { name: "Recebidas" }).click();
  await expect(page.getByText("Ligação feita (atendida)")).toHaveCount(0);
  await expect(page.getByText("Ligação recebida (perdida)")).toBeVisible();
  await page.getByRole("button", { name: "Todas" }).click();
  await page.getByRole("button", { name: /^Apagados/ }).click();
  await expect(page.getByTestId("lista-virtual")).toBeVisible();
  expect(await faltas(page)).toEqual([]);
  // a ligação abre o leitor na conversa e na mensagem
  await page.getByRole("button", { name: /^Ligações/ }).click();
  await page.getByText("Ligação feita (atendida)").click();
  await expect(page).toHaveURL(/conversas\.html#conversa=\d+&item=\d+$/);
});

/** O número de itens do resultado, como a tela o mostra (o mesmo texto em PC e celular). */
test("Rede: o grafo do recorte e as visões salvas abrem do disco, sem filtros nem pedidos sem resposta", async ({ page }) => {
  await page.goto(url("index.html"));
  await page.getByRole("link", { name: "Rede de vínculos", exact: true }).click();
  await expect(page.getByPlaceholder("Procurar nome ou telefone")).toBeVisible(); // (no celular o título da página sai)
  await expect(page.getByText(/\d+ nós · \d+ ligações/)).toBeAttached(); // (no celular a legenda fica recolhida)
  // o que pediria uma rede nova ao servidor não existe no pacote
  await expect(page.getByRole("button", { name: /Aparelhos/ })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /Intermediários/ })).toBeVisible(); // só com a camada de IA, que este pacote leva
  // o caminho entre duas pessoas é calculado no navegador, sobre a rede gravada
  await page.getByRole("button", { name: /Caminho/ }).click();
  await expect(page.getByText("Caminho entre duas pessoas")).toBeVisible();
  const busca = page.getByPlaceholder("Nome ou telefone", { exact: true });
  await busca.first().fill("a");
  await page.locator("button:has(span.rounded-full)").first().click();
  await busca.first().fill("a");
  await page.locator("button:has(span.rounded-full)").nth(1).click();
  await expect(page.getByText(/Mais curto/)).toBeVisible();
  await expect(page.getByText(/\d+ passos?/).first()).toBeVisible();
  await page.getByTitle("Fechar").last().click(); // fecha a gaveta
  // a prova de uma ligação: as conversas que a sustentam, com link para o leitor (sem itens copiados nem pedidos ao servidor)
  await page.getByPlaceholder("Procurar nome ou telefone").fill("Amigo");
  await page.getByPlaceholder("Procurar nome ou telefone").press("Enter");
  await expect(page.getByText(/^Vínculos \(\d+\)/)).toBeVisible();
  await page
    .getByRole("button", { name: /^Aparelho 2/ })
    .first()
    .click();
  await expect(page.getByText(/^Conversas?( \(\d+\))?$/).first()).toBeVisible();
  await expect(page.getByText(/Itens que sustentam/)).toHaveCount(0);
  await expect(page.locator('a[href*="conversas/"]').first()).toBeVisible();
  // o relacionamento que a IA descreveu, só leitura (sem pedir nova geração nem revisar)
  await expect(page.getByText("Relação E2E descrita pela IA")).toBeVisible();
  await expect(page.getByRole("button", { name: /Descrever com IA|Confirmar/ })).toHaveCount(0);
  await page.getByTitle("Fechar").last().click();
  // intermediários (por regra) e a lista do que a IA já descreveu
  await page.getByRole("button", { name: /Intermediários/ }).click();
  await expect(page.getByText(/Pessoas que ocupam posição de ligação na rede/)).toBeVisible();
  await page.getByTitle("Fechar").last().click();
  await page.getByRole("button", { name: /^IA$/ }).click();
  await expect(page.getByText("Relacionamentos (1)")).toBeVisible();
  await expect(page.getByText("Escolher pessoas")).toHaveCount(0);
  await page.getByTitle("Fechar").last().click();
  await page.getByRole("button", { name: /Exportar/ }).click();
  await expect(page.getByText("GraphML")).toHaveCount(0);
  await expect(page.getByText("Figura PNG")).toBeVisible();
  // as visões salvas: sem salvar nem apagar, e cada uma abre a rede gravada para ela
  await page.getByRole("button", { name: /Visões/ }).click();
  await expect(page.getByText("Visão E2E do período")).toBeVisible();
  await expect(page.getByText("Visão E2E inteira")).toBeVisible();
  await expect(page.getByText("Salvar a figura atual")).toHaveCount(0);
  for (const i of [0, 1]) {
    // a visão com filtro de período tem a rede própria; a outra repete a do recorte
    if (!(await page.getByText("Visões salvas", { exact: true }).isVisible())) await page.getByRole("button", { name: /Visões/ }).click();
    await page
      .getByRole("button", { name: /^Abrir/ })
      .nth(i)
      .click();
    await expect(page.locator("canvas").first()).toBeVisible();
    await page.waitForTimeout(300);
  }
  await expect(page.getByText(/\d+ nós · \d+ ligações/)).toBeAttached(); // (no celular a legenda fica recolhida)
  expect(await faltas(page)).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
});

test("Cruzamento: a página abre do disco (duas fontes), os momentos fora do padrão vão no pacote inteiro e sem pedidos sem resposta", async ({ page }) => {
  await page.goto(url("index.html"));
  await page.getByRole("link", { name: "Cruzamento e no mesmo momento", exact: true }).click();
  await expect(page.getByText("Entre os aparelhos").first()).toBeVisible(); // o caso sintético tem dois aparelhos (UFDR e IPED)
  await expect(page.getByText("Números em comum").first()).toBeVisible();
  // no computador a mesa: os momentos são uma aba e a linha do tempo fica no detalhe do número
  if (!celular(page)) {
    await page.getByRole("table", { name: "Números em comum" }).locator("tbody tr").first().click();
    await expect(page.locator('section[aria-label="Detalhe"]').getByRole("group").first()).toBeVisible();
    await page.locator(".k-aba", { hasText: /^Momentos$/ }).click();
  }
  await expect(page.getByText("linha do tempo", { exact: true })).toHaveCount(0); // pediria o servidor
  await expect(page.getByText("Momentos fora do padrão")).toBeVisible(); // pacote do caso inteiro
  await expect(page.getByText("Picos juntos")).toBeVisible();
  expect(await faltas(page)).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
});

test("Vozes e rostos: a pessoa confirmada, o recorte do rosto abre do disco e os itens levam ao leitor", async ({ page }) => {
  await page.goto(url("index.html"));
  await page.getByRole("link", { name: "Vozes e rostos", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Vozes e rostos" })).toBeVisible();
  await expect(page.getByText(/pista para orientar a análise/).first()).toBeVisible();
  await expect(page.getByRole("heading", { name: "Pessoa E2E" })).toBeVisible();
  await expect(page.getByText(/1 rosto em 1 arquivo/)).toBeVisible();
  await expect(page.getByText(/2 áudios/)).toBeVisible();
  // o recorte é um arquivo do pacote (rostos/…jpg), aberto por file://
  const img = page.getByAltText("Recorte do rosto de Pessoa E2E");
  await expect(img).toBeVisible();
  // visível não quer dizer carregada: o arquivo do disco pode chegar depois
  await expect.poll(() => img.evaluate((e: HTMLImageElement) => e.naturalWidth)).toBeGreaterThan(0);
  expect(await faltas(page)).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
  // um item da lista abre o leitor naquele ponto
  await page
    .getByRole("button", { name: /item #\d+/ })
    .first()
    .click();
  await expect(page).toHaveURL(/conversas\.html#conversa=\d+&item=\d+$/);
});

// O pacote com a camada dos grupos de rosto e de voz: as páginas Rostos e Vozes da interface rodam sobre os dados do pacote.
const urlGrupos = (arquivo: string) => url(`../pacote-grupos/${arquivo}`);

test("Rostos e Vozes do pacote: grupos, detalhe e recorte abrem do disco, sem busca nem ação e sem pedidos sem resposta", async ({ page }) => {
  await page.goto(urlGrupos("index.html"));
  await page.getByRole("link", { name: "Grupos de rostos", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Rostos", exact: true })).toBeVisible();
  await expect(page.getByText(/pista, não perícia/).first()).toBeVisible();
  await expect(page.getByText("Rosto 1").first()).toBeVisible();
  // sem o motor e sem o registro de buscas: nenhuma aba de busca, nenhum botão de agrupar
  await expect(page.getByRole("button", { name: /Buscar|Buscas feitas|Agrupar rostos/ })).toHaveCount(0);
  await page.getByText("Rosto 1").first().click();
  const img = page.locator('img[src*="rostos/"]:visible').first();
  await expect(img).toBeVisible();
  await expect.poll(() => img.evaluate((e: HTMLImageElement) => e.naturalWidth)).toBeGreaterThan(0);
  expect(await faltas(page)).toEqual([]);
  await page.getByRole("link", { name: "Grupos de vozes", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Vozes", exact: true })).toBeVisible();
  await expect(page.getByText("Voz 1").first()).toBeVisible();
  await expect(page.getByText("Voz 2").first()).toBeVisible();
  await page.getByText("Voz 1").first().click();
  await expect(page.getByText(/Não incluído neste pacote/)).toHaveCount(0);
  expect(await faltas(page)).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
});

// O mesmo caso com senha (AES-GCM): a página pede a senha, decifra na memória e a chave passa para o leitor na mesma aba.
const urlSenha = (arquivo: string) => url(`../pacote-senha/${arquivo}`);

test("Pacote com senha: senha errada não abre, a certa abre a casca, a Análise e o leitor sem pedir de novo", async ({ page }) => {
  await page.goto(urlSenha("index.html"));
  const caixa = page.getByRole("dialog", { name: "Senha do pacote" });
  await expect(caixa).toBeVisible();
  await expect(page.getByRole("heading", { name: "Caso E2E" })).toHaveCount(0); // nada do caso antes da senha
  await caixa.getByLabel("Senha").fill("senha-errada");
  await caixa.getByRole("button", { name: "Abrir" }).click();
  await expect(caixa.getByText("Senha incorreta.")).toBeVisible();
  await caixa.getByLabel("Senha").fill("senha-e2e");
  await caixa.getByRole("button", { name: "Abrir" }).click();
  await expect(page.getByRole("heading", { name: "Caso E2E" })).toBeVisible({ timeout: 30_000 });
  // dados lidos sob demanda (cifrados à parte) também abrem
  if (!celular(page)) {
    await page.getByRole("link", { name: "Explorador e Análise", exact: true }).click();
    await expect(page.getByText(/^\d+ itens$/)).toBeVisible({ timeout: 30_000 });
  } else {
    await page.getByRole("link", { name: "Cruzamento e no mesmo momento", exact: true }).click();
    await expect(page.getByText("Entre os aparelhos").first()).toBeVisible();
  }
  expect(await faltas(page)).toEqual([]);
  // o leitor abre na mesma aba sem pedir a senha de novo, e a conversa carrega (cifrada) sob demanda
  await page.getByRole("link", { name: "Conversas e mídias" }).first().click();
  const lista = page.locator("#lista .conv");
  await expect(lista.first()).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole("dialog", { name: "Senha do pacote" })).toHaveCount(0);
  await lista.first().click();
  await expect(page.locator("#msgs .bolha").first()).toBeVisible();
});

// As marcações de quem abre o pacote (feitas na Análise, guardadas em kinsight.marcas.<pacote_id>) aparecem no leitor com chip tracejado
// e têm caixa própria no Exibir, que liga e desliga.
// O pacote traz `marcas` em cada conversa (só com a camada Marcadores, contando o que o recorte levou): o chip filtra a lista, sem servidor.
test("Leitor: o chip Com marcador… filtra a lista do pacote pelo marcador do analista", async ({ page }) => {
  await page.goto(url("conversas.html"));
  const lista = page.locator("#lista .conv");
  await expect(lista.first()).toBeVisible({ timeout: 30_000 });
  const todas = await lista.count();
  await page.locator('#filtroLista [data-k="marcador"]').click();
  const chip = page.locator('#filtroLista [data-marc="Marcador E2E"]');
  await expect(chip).toBeVisible();
  const comMarca = await lista.count();
  expect(comMarca).toBeGreaterThan(0);
  expect(comMarca).toBeLessThanOrEqual(todas);
  await chip.click();
  await expect(chip).toHaveClass(/on/);
  await expect(lista).toHaveCount(comMarca);
  await page.locator('#filtroLista [data-k="todas"]').click();
  await expect(lista).toHaveCount(todas);
});

test("Leitor: as marcações próprias aparecem com chip tracejado e a caixa 'Minhas marcas' do Exibir as liga e desliga", async ({ page }) => {
  await page.goto(url("conversas.html"));
  const lista = page.locator("#lista .conv");
  await expect(lista.first()).toBeVisible({ timeout: 30_000 });
  await lista.first().click();
  const bolha = page.locator("#msgs [data-sel]").first();
  await expect(bolha).toBeVisible();
  const id = await bolha.getAttribute("data-sel");
  const pacote = await page.evaluate(() => (window as unknown as { LEITOR: { pacote_id: string } }).LEITOR.pacote_id);
  const arquivo = {
    tipo: "kinsight-marcacoes-do-pacote",
    versao: 2,
    caso: null,
    pacote,
    marcadores: [{ nome: "Meu marcador", cor: "#2F7DF6" }],
    itens: { [id!]: ["Meu marcador"] },
  };
  await page.evaluate(([k, v]) => localStorage.setItem(k, v), [`kinsight.marcas.${pacote}`, JSON.stringify(arquivo)]);
  try {
    await page.reload();
    await expect(lista.first()).toBeVisible({ timeout: 30_000 });
    await lista.first().click();
    const chip = page.locator("#msgs .marca-local", { hasText: "Meu marcador" });
    await expect(chip).toBeVisible();
    await expect(chip).toHaveCSS("border-top-style", "dashed");
    if (celular(page)) return; // no celular o Exibir é uma folha de baixo, com outro caminho; o chip é o mesmo
    await page.locator("[data-menuver]").first().click();
    const caixa = page.locator('[data-ver="minhas_marcas"]');
    await expect(caixa).toBeChecked();
    await caixa.uncheck();
    await expect(page.locator("#msgs .marca-local")).toHaveCount(0);
    await caixa.check();
    await expect(page.locator("#msgs .marca-local")).toHaveCount(1);
  } finally {
    await page.evaluate((k) => localStorage.removeItem(k), `kinsight.marcas.${pacote}`);
    await page.evaluate(() => localStorage.removeItem("leitor:ver"));
  }
});

// Fase 4: o leitor do pacote marca. Grava em kinsight.marcas.<pacote_id> (o mesmo arquivo v2 que a Análise lê), sem servidor.
test("Leitor: Selecionar + Marcador ▾ cria e põe um marcador próprio, o × tira, Desfazer repõe e o navegador guarda", async ({ page }) => {
  const nome = "teste e2e leitor portatil";
  await page.goto(url("conversas.html"));
  const lista = page.locator("#lista .conv");
  await expect(lista.first()).toBeVisible({ timeout: 30_000 });
  await lista.first().click();
  const bolha = page.locator("#msgs [data-sel]").first();
  await expect(bolha).toBeVisible();
  const id = await bolha.getAttribute("data-sel");
  const pacote = await page.evaluate(() => (window as unknown as { LEITOR: { pacote_id: string } }).LEITOR.pacote_id);
  try {
    if (celular(page)) await page.locator("[data-ios-ajustes]").click();
    await page.locator(".barra [data-selecionar]").click();
    await expect(page.locator("[data-menumarc]:visible")).toBeDisabled();
    await bolha.click();
    await page.locator("[data-menumarc]:visible").click();
    await page.locator("#novoMarc").fill(nome);
    await page.locator("#novoMarc").press("Enter");
    const chip = bolha.locator(".marca-local", { hasText: nome });
    await expect(chip).toBeVisible();
    const guardado = async () => JSON.parse((await page.evaluate((k) => localStorage.getItem(k), `kinsight.marcas.${pacote}`)) ?? "{}");
    expect((await guardado()).itens[id!]).toEqual([nome]);

    await bolha.locator(`[data-tirar-local="${nome}"]`).click();
    await expect(chip).toHaveCount(0);
    expect((await guardado()).itens[id!]).toBeUndefined();
    await page.locator(".toast button", { hasText: "Desfazer" }).last().click();
    await expect(chip).toBeVisible();
    expect((await guardado()).itens[id!]).toEqual([nome]);
  } finally {
    await page.evaluate((k) => localStorage.removeItem(k), `kinsight.marcas.${pacote}`);
  }
});

// Transcrição manual no leitor do pacote (etapa 4): escreve, vale no lugar da automática, o navegador guarda e dá para descartar.
test("Leitor: Transcrever à mão num áudio guarda no navegador, rotula 'Transcrição manual' e Descartar volta", async ({ page }) => {
  const texto = "texto escrito pelo analista no e2e";
  await page.goto(url("conversas.html"));
  const lista = page.locator("#lista .conv");
  await expect(lista.first()).toBeVisible({ timeout: 30_000 });
  const pacote = await page.evaluate(() => (window as unknown as { LEITOR: { pacote_id: string } }).LEITOR.pacote_id);
  try {
    const n = await lista.count();
    let botao = page.locator("#msgs [data-tm]").first();
    for (let i = 0; i < n && !(await botao.isVisible()); i++) {
      await lista.nth(i).click();
      await page.waitForTimeout(300);
      botao = page.locator("#msgs [data-tm]").first();
    }
    await expect(botao, "o pacote sintético tem de levar um áudio com transcrição editável").toBeVisible();
    const id = await botao.getAttribute("data-tm");
    await botao.click();
    await page.locator(".tm-texto").fill(texto);
    await page.locator(".tm-salvar").click();
    const bloco = page.locator(`#msgs [data-sel="${id}"]`);
    await expect(bloco.locator(".transc.manual")).toContainText(texto);
    await expect(bloco.locator(".transc.manual .rot")).toContainText("Transcrição manual");
    const guardado = JSON.parse((await page.evaluate((k) => localStorage.getItem(k), `kinsight.transcricoes.${pacote}`)) ?? "{}");
    expect(guardado.itens[id!].texto).toBe(texto);
    await bloco.locator("[data-tm]").click();
    await page.locator(".tm-descartar").click();
    await expect(bloco.locator(".transc.manual")).toHaveCount(0);
    expect(await page.evaluate((k) => JSON.parse(localStorage.getItem(k) ?? "{}").itens, `kinsight.transcricoes.${pacote}`)).toEqual({});
  } finally {
    await page.evaluate((k) => localStorage.removeItem(k), `kinsight.transcricoes.${pacote}`);
  }
});

// Filtrar por marcador e gerenciar (renomear, apagar) os marcadores próprios no leitor do pacote, só no navegador.
test("Leitor: filtra pelo marcador próprio e renomeia e apaga pelo Gerenciar marcadores", async ({ page }) => {
  test.skip(celular(page), "no celular os controles ficam na folha de ajustes; o PC cobre a lógica");
  const nome = "teste e2e filtro portatil";
  const novo = "teste e2e filtro renomeado";
  await page.goto(url("conversas.html"));
  const lista = page.locator("#lista .conv");
  await expect(lista.first()).toBeVisible({ timeout: 30_000 });
  await lista.first().click();
  const bolha = page.locator("#msgs [data-sel]").first();
  await expect(bolha).toBeVisible();
  const id = await bolha.getAttribute("data-sel");
  const pacote = await page.evaluate(() => (window as unknown as { LEITOR: { pacote_id: string } }).LEITOR.pacote_id);
  try {
    await page.locator(".barra [data-selecionar]").click();
    await bolha.click();
    await page.locator("[data-menumarc]:visible").click();
    await page.locator("#novoMarc").fill(nome);
    await page.locator("#novoMarc").press("Enter");
    await expect(bolha.locator(".marca-local", { hasText: nome })).toBeVisible();

    await filtros(page);
    await page.locator("#btnFiltroMarc").click();
    await page.locator(`[data-fm-nome="${nome}"]`).click();
    await expect(page.locator("#msgs [data-sel]")).toHaveCount(1);
    await expect(page.locator("#contMarc")).toHaveText("1 de 1");

    await page.locator("#menuFiltroMarc [data-gerenciar]").click();
    await page.locator(`#gerMarc [data-gm="${nome}"] [data-gm-nome]`).fill(novo);
    await page.locator(`#gerMarc [data-gm="${nome}"] [data-gm-salvar]`).click();
    await expect(page.locator(`#gerMarc [data-gm="${novo}"]`)).toBeVisible();
    const guardado = async () => JSON.parse((await page.evaluate((k) => localStorage.getItem(k), `kinsight.marcas.${pacote}`)) ?? "{}");
    expect((await guardado()).itens[id!]).toEqual([novo]);
    await expect(page.locator("#btnFiltroMarc")).toContainText(novo);

    await page.locator(`#gerMarc [data-gm="${novo}"] [data-gm-apagar]`).click();
    await page.locator("#gerMarc [data-gm-apagar-ok]").click();
    await expect(page.locator(`#gerMarc [data-gm="${novo}"]`)).toHaveCount(0);
    expect((await guardado()).itens?.[id!]).toBeUndefined();
    await expect(page.locator("#btnFiltroMarc")).toContainText("todos");
  } finally {
    await page.evaluate((k) => localStorage.removeItem(k), `kinsight.marcas.${pacote}`);
  }
});

// Marcador do analista editável no pacote: pôr, tirar, renomear, cor e apagar ADOTAM o marcador (cópia sua, `origem`, e o original some
// da leitura via `adotados`), só neste navegador; o pacote não muda e Restaurar devolve os originais.
const guardadoDe = (page: Page, pacote: string) => async () =>
  JSON.parse((await page.evaluate((k) => localStorage.getItem(k), `kinsight.marcas.${pacote}`)) ?? "{}");
const pacoteId = (page: Page) => page.evaluate(() => (window as unknown as { LEITOR: { pacote_id: string } }).LEITOR.pacote_id);

test("Leitor: o × no chip do analista adota o marcador (chip tracejado), o navegador guarda adotados e origem e a Análise concorda", async ({ page }) => {
  await page.goto(url("conversas.html"));
  const lista = page.locator("#lista .conv");
  await expect(lista.first()).toBeVisible({ timeout: 30_000 });
  await page.locator('#filtroLista [data-k="marcador"]').click();
  await lista.first().click();
  const doAnalista = page.locator("#msgs .marca:not(.marca-local)", { hasText: "Marcador E2E" });
  await expect(doAnalista.first()).toBeVisible();
  const n0 = await doAnalista.count();
  const pacote = await pacoteId(page);
  const guardado = guardadoDe(page, pacote);
  try {
    const primeiro = doAnalista.first();
    await primeiro.hover();
    await primeiro.locator("[data-tirar-marc], [data-tirar-local]").click();
    // o original sai da leitura e a cópia (tracejada) fica nas outras mensagens
    await expect(doAnalista).toHaveCount(0);
    const copias = page.locator("#msgs .marca-local", { hasText: "Marcador E2E" });
    await expect(copias).toHaveCount(n0 - 1);
    if (n0 > 1) await expect(copias.first()).toHaveCSS("border-top-style", "dashed");
    const g = await guardado();
    expect(g.adotados).toEqual(["marcador e2e"]);
    expect(g.marcadores).toContainEqual({ nome: "Marcador E2E", cor: "#C80000", origem: "Marcador E2E" });
    expect(Object.values(g.itens as Record<string, string[]>).filter((ns) => ns.includes("Marcador E2E"))).toHaveLength(1); // o outro item do caso
    // a página reabre igual (lê do navegador)
    await page.reload();
    await expect(lista.first()).toBeVisible({ timeout: 30_000 });
    await expect(page.locator("details.painel-marc")).toHaveCount(0); // sem marcador do analista visível
    // e a Análise do pacote vê a mesma coisa: um item só com o marcador
    await page.goto(url("index.html") + "#/analise?tag=Marcador%20E2E");
    await expect(page.getByText("1 itens", { exact: true })).toBeVisible({ timeout: 15000 });
  } finally {
    await page.evaluate((k) => localStorage.removeItem(k), `kinsight.marcas.${pacote}`);
  }
});

test("Leitor: apagar o marcador do analista no Gerenciar o esconde do painel e do filtro, e Restaurar traz de volta", async ({ page }) => {
  test.skip(celular(page), "no celular os controles ficam na folha de ajustes; o PC cobre a lógica");
  await page.goto(url("conversas.html"));
  const lista = page.locator("#lista .conv");
  await expect(lista.first()).toBeVisible({ timeout: 30_000 });
  await lista.first().click();
  await expect(page.locator("details.painel-marc")).toHaveCount(1);
  const pacote = await pacoteId(page);
  const guardado = guardadoDe(page, pacote);
  try {
    // a barra é redesenhada logo após o clique na conversa; o helper só clica no Filtros se ele já estiver na tela, então espera por ele
    await expect(page.locator("[data-menufiltros]")).toBeVisible();
    await filtros(page);
    await page.locator("#btnFiltroMarc").click();
    await page.locator("#menuFiltroMarc [data-gerenciar]").click();
    const linha = page.locator('#gerMarc [data-gm="Marcador E2E"]');
    await expect(linha).toContainText("do analista");
    await linha.locator("[data-gm-apagar]").click();
    await expect(page.locator("#gerMarc")).toContainText("só neste navegador");
    await page.locator("#gerMarc [data-gm-apagar-ok]").click();
    await expect(page.locator('#gerMarc [data-gm="Marcador E2E"]')).toHaveCount(0);
    await expect(page.locator("details.painel-marc")).toHaveCount(0);
    expect((await guardado()).adotados).toEqual(["marcador e2e"]);
    expect((await guardado()).marcadores ?? []).toEqual([]); // apagar não cria cópia

    await page.locator("#gerMarc [data-gm-restaurar]").click();
    await page.locator("#gerMarc [data-gm-restaurar-ok]").click();
    await expect(page.locator('#gerMarc [data-gm="Marcador E2E"]')).toContainText("do analista");
    await expect(page.locator("details.painel-marc")).toHaveCount(1);
    expect((await guardado()).adotados ?? []).toEqual([]);
  } finally {
    await page.evaluate((k) => localStorage.removeItem(k), `kinsight.marcas.${pacote}`);
  }
});

// Fase 7: a página "Meus marcadores" lista os marcadores próprios com as mensagens, lendo a tabela só quando abre; cada linha leva à mensagem.
test("Meus marcadores: lista os marcadores próprios com as mensagens e cada linha abre na conversa", async ({ page }) => {
  await page.goto(url("index.html") + "#/marcadores");
  await expect(page.getByText("Você ainda não criou marcadores neste pacote.")).toBeVisible({ timeout: 15000 });
  // o pacote_id vem do arquivo das escolhas (o mesmo manifesto)
  await page.goto(url("conversas.html"));
  const lista = page.locator("#lista .conv");
  await expect(lista.first()).toBeVisible({ timeout: 30_000 });
  await lista.first().click();
  const bolha = page.locator("#msgs [data-sel]").first();
  await expect(bolha).toBeVisible();
  const id = await bolha.getAttribute("data-sel");
  const pacote = await page.evaluate(() => (window as unknown as { LEITOR: { pacote_id: string } }).LEITOR.pacote_id);
  const arquivo = {
    tipo: "kinsight-marcacoes-do-pacote",
    versao: 2,
    caso: null,
    pacote,
    marcadores: [{ nome: "teste e2e painel", cor: "#2F7DF6" }],
    itens: { [id!]: ["teste e2e painel"] },
  };
  await page.evaluate(([k, v]) => localStorage.setItem(k, v), [`kinsight.marcas.${pacote}`, JSON.stringify(arquivo)]);
  try {
    await page.goto(url("index.html") + "#/marcadores");
    await page.reload();
    await expect(page.getByRole("heading", { name: "Meus marcadores" })).toBeVisible();
    const grupo = page.locator("details", { hasText: "teste e2e painel" });
    await expect(grupo).toContainText("1 item");
    // com um marcador só, ele já vem aberto
    const linha = grupo.locator("a").first();
    await expect(linha).toHaveAttribute("href", new RegExp(`item=${id}$`));
    await linha.click();
    await expect(page.locator("#msgs .bolha").first()).toBeVisible({ timeout: 30_000 });
  } finally {
    await page.evaluate((k) => localStorage.removeItem(k), `kinsight.marcas.${pacote}`);
  }
});

test("Pacote com senha: em outra aba a senha é pedida de novo (a chave não fica no disco)", async ({ page }) => {
  await page.goto(urlSenha("index.html"));
  await expect(page.getByRole("dialog", { name: "Senha do pacote" })).toBeVisible();
  await page.goto(urlSenha("conversas.html"));
  await expect(page.getByRole("dialog", { name: "Senha do pacote" })).toBeVisible();
});

// Modo de mídia e tipos (pacote-miniaturas: só miniaturas; pacote-sem-imagem: tipo imagem desmarcado).
const urlDe = (pacote: string, arquivo: string) => url(`../${pacote}/${arquivo}`);

// Abre, uma a uma, as conversas do leitor até uma ter `seletor`; devolve o seletor dessa conversa.
async function conversaCom(page: Page, pacote: string, seletor: string) {
  await page.goto(urlDe(pacote, "conversas.html"));
  const lista = page.locator("#lista .conv");
  await expect(lista.first()).toBeVisible();
  for (let i = 0; i < (await lista.count()); i++) {
    if (celular(page) && i > 0) await page.locator("[data-voltar]").first().click();
    await lista.nth(i).click();
    await expect(page.locator("#msgs .bolha").first()).toBeVisible();
    if ((await page.locator(`#msgs ${seletor}`).count()) > 0) return page.locator(`#msgs ${seletor}`).first();
  }
  throw new Error(`nenhuma conversa do pacote ${pacote} tem ${seletor}`);
}

test("Só miniaturas: o leitor mostra a imagem reduzida com o selo, e o áudio fica como não incluído", async ({ page }) => {
  const selo = await conversaCom(page, "pacote-miniaturas", ".selo-mini");
  await expect(selo).toHaveText(/só miniatura, o original está no caso/);
  const img = page.locator("#msgs img.midia-img").first();
  expect(await img.getAttribute("src")).toMatch(/\.mini\.jpg$/);
  expect(await img.evaluate((e: HTMLImageElement) => e.naturalWidth)).toBeGreaterThan(0); // a miniatura abre do disco
  expect(await img.evaluate((e: HTMLImageElement) => Math.max(e.naturalWidth, e.naturalHeight))).toBeLessThanOrEqual(256);
  expect(await page.locator("#msgs audio").count()).toBe(0); // nenhum áudio tocável: não há original nem miniatura de áudio
});

test("Tipo desmarcado: a imagem vira 'não incluída' (sem link quebrado) e os outros tipos seguem", async ({ page }) => {
  const nota = await conversaCom(page, "pacote-sem-imagem", ".nota-mini:has-text('o tipo não foi escolhido')");
  await expect(nota).toBeVisible();
  expect(await page.locator("#msgs img.midia-img").count()).toBe(0);
});

// Roteador em file:// (22.2, conferência da seção 22): a página Análise ao vivo guarda os filtros em `?chave=valor` da URL e o
// pacote usa HashRouter; os parâmetros depois do `#/…?` têm de sobreviver a recarregar, a mudar de página e a voltar.
test("Roteador por file://: parâmetros da rota sobrevivem a recarregar e a voltar", async ({ page }) => {
  // Página que não mexe na URL (o Explorador a limpa depois de ler): o que se confere é o HashRouter, não a página.
  const integridade = page.getByRole("heading", { name: /Integridade/ }).first();
  await page.goto(url("index.html") + "#/integridade?tipos=texto&q=a%20b&combinado=%5B1%5D");
  await expect(integridade).toBeVisible();
  await page.reload();
  await expect(integridade).toBeVisible();
  const esperado = "#/integridade?tipos=texto&q=a%20b&combinado=%5B1%5D";
  expect(new URL(page.url()).hash).toBe(esperado);
  await page.getByRole("link", { name: "Painel", exact: true }).click();
  await expect(page.getByRole("heading", { name: /Painel/ }).first()).toBeVisible();
  await page.goBack();
  await expect(integridade).toBeVisible();
  expect(new URL(page.url()).hash).toBe(esperado);
  expect(await faltas(page)).toEqual([]);
});

// A própria página Análise rodando no pacote (seção 22, etapa 1): `#/analise` monta pages/Analise.tsx sobre o servidor emulado.
// Faltas esperadas: só pontos da API que o mapa de paridade ainda marca para etapa posterior (a lista encolhe a cada etapa).
const ETAPA_ATUAL = 8;
test("Análise do pacote (#/analise): a página da interface lê a tabela pelo servidor emulado", async ({ page }) => {
  await page.goto(url("index.html") + "#/analise");
  // No celular a Análise ao vivo manda para o Explorador (a regra dela, que o pacote herda), que lê a mesma tabela.
  if (test.info().project.name === "celular") return void (await expect(page.getByText("Seu código é 1234").first()).toBeVisible({ timeout: 15000 }));
  await expect(page.getByText("Pix de R$ 500").or(page.getByText("Seu código é 1234")).first()).toBeVisible({ timeout: 15000 });
  const pendentes = (await faltas(page)).map((f) => "GET " + f.split("?")[0].replace(/\/\d+/g, "/{}"));
  const esperadas = new Set(
    Object.entries(API)
      .filter(([, v]) => v.etapa === null || v.etapa > ETAPA_ATUAL)
      .map(([k]) => k),
  );
  expect(pendentes.filter((p) => !esperadas.has(p))).toEqual([]);
});

// O servidor emulado contra o real: o mesmo caso sintético ao vivo (API) e no pacote (adaptador) responde igual nos campos que
// o pacote leva. Diferenças conhecidas e fora da comparação (etapa 8, dados que faltam): `conversa_nome` (o pacote grava o nome que aparece na tela, com o número quando não há nome), `remetente_nome` (o pacote grava o rótulo
// "Nome (telefone)"/"titular da conta" do exportador, não o nome do contato), `status_msg` e `de_titular` nulo (colunas de um valor só
// são omitidas; o titular vira 0/1). Cada lado em duas ordens (data crescente e decrescente) e a página de 5.
test("Servidor emulado × servidor real: /audios devolve os mesmos itens, na mesma ordem", async ({ page }) => {
  test.skip(test.info().project.name === "celular", "mesma resposta; o PC basta");
  await page.goto(url("index.html") + "#/analise");
  await expect(page.getByText("Seu código é 1234").first()).toBeVisible({ timeout: 15000 });
  const CAMPOS = ["id", "ts_local", "item_tipo", "conversa_id", "relevancia", "verificado", "tags", "deleted", "llm_relevancia"] as const;
  for (const consulta of [
    "",
    "?direcao=desc",
    "?ordem=id&direcao=desc&limit=7&offset=3",
    "?ordem=tipo",
    "?ordem=conversa&direcao=desc",
    "?ordem=relevancia&direcao=desc",
    "?ordem=fonte",
    "?ordem=duracao&direcao=desc",
    "?ordem=llm",
  ]) {
    const vivo = await (
      await page.request.get(`/api/audios${consulta}${consulta ? "&" : "?"}duplicatas=todas`, { headers: { "X-Kinsight-Caso": "caso-e2e" } })
    ).json();
    const pacote = await page.evaluate(async (c) => (await fetch(`api/audios${c}`)).json(), consulta);
    expect(pacote.total, consulta).toBe(vivo.total);
    expect(
      pacote.itens.map((i: { id: number }) => i.id),
      consulta,
    ).toEqual(vivo.itens.map((i: { id: number }) => i.id));
    const pegar = (x: Record<string, unknown>) => Object.fromEntries(CAMPOS.map((c) => [c, x[c]]));
    expect(pacote.itens.map(pegar), consulta).toEqual(vivo.itens.map(pegar));
  }
});

// Filtros, ids, posição e facetas (etapa 2): o servidor emulado contra o real, no mesmo caso, para cada filtro da URL. Os valores
// de `remetentes` (chave bruta × rótulo), `categoria` (a tabela llm_item_categorias do caso sintético está vazia ao vivo), `com_midia` (ao
// vivo é o campo `midia` do item; no pacote, ter texto extraído) e `com_remetente=false` (o pacote grava o rótulo do remetente, e a mensagem
// de sistema fica sem remetente) diferem por construção e ficam fora. Também fica fora a faceta booleana cujo próprio filtro é `=false`: ao
// vivo, o caminho de contagem em passada única trata `false` como "sem filtro" e não o tira da conta (o das demais, `true`, tira).
const bloco = (f: Record<string, string>, n = 0) => ({ f, ...(n ? { n } : {}) });
const comb = (no: unknown) => `combinado=${encodeURIComponent(JSON.stringify(no))}`;
const COMBINADOS = [
  comb({ o: "ou", i: [bloco({ itens: "audio" }), bloco({ tag: "Marcador E2E" })] }),
  comb({ o: "e", i: [bloco({ itens: "texto" }), bloco({ llm_rel_min: "1" }, 1)] }),
  comb({ o: "ou", i: [bloco({ apagado: "true" }), { o: "e", i: [bloco({ itens: "imagem,texto" }), bloco({ verificado: "false" })] }] }),
  comb(bloco({ dia_semana: "0,6" }, 1)),
  `${comb({ o: "ou", i: [bloco({ itens: "audio" }), bloco({ hora_de: "9", hora_ate: "9" })] })}&tag=Marcador E2E`,
  `${comb({ o: "e", i: [bloco({ itens: "audio" }), bloco({ analisado: "true" })] })}&itens=audio&de=2024-03-10`,
];
const FILTROS_PARIDADE = [
  "",
  "itens=audio",
  "itens=texto,imagem",
  "tag=Marcador E2E",
  "com_tag=true",
  "com_tag=false",
  "de=2024-03-10&ate=2024-03-10",
  "de=2024-03-10",
  "hora_de=9&hora_ate=9",
  "hora_de=22&hora_ate=5",
  "dia_semana=0,6",
  "llm_rel_min=2",
  "llm_rel_min=0",
  "relevancia_min=1",
  "com_relevancia=true",
  "triagem=confirmado",
  "triagem=pendente",
  "analisado=true",
  "analisado=false",
  "verificado=true",
  "verificado=false",
  "apagado=true",
  "apagado=false",
  "remetentes=titular",
  "fontes=1",
  "contas=1",
  "conversas=1,2",
  "tipos=grupo",
  "fora_da_triagem=true",
  "espelhado=true",
  "dur_min=1",
  "voz_remetente=confere",
  "na_imagem=arma",
  "so_miniatura=true",
  "conteudo=conversa",
  "conteudo=email,ligacao",
  "itens=audio&tag=Marcador E2E&analisado=true",
];
test("Servidor emulado × servidor real: filtros, ids, posição e facetas", async ({ page }) => {
  test.skip(test.info().project.name === "celular", "mesma resposta; o PC basta");
  await page.goto(url("index.html") + "#/analise");
  await expect(page.getByText("Seu código é 1234").first()).toBeVisible({ timeout: 15000 });
  const vivo = async (caminho: string) => (await page.request.get(`/api${caminho}`, { headers: { "X-Kinsight-Caso": "caso-e2e" } })).json();
  const pacote = (caminho: string) => page.evaluate(async (c) => (await fetch(`api${c}`)).json(), caminho);
  const CAMPOS =
    "itens,fontes,tag,com_tag,na_imagem,triagem,analisado,llm_rel_min,relevancia_min,verificado,tipos,status,dia_semana,apagado,espelhado,so_miniatura,fora_da_triagem,voz_remetente,conversas,mes";
  const contagens = (f: { campos: Record<string, { valor: string; n: number }[]> }) =>
    Object.fromEntries(Object.entries(f.campos).map(([k, l]) => [k, k === "remetentes" ? l.map((x) => x.n).sort() : l.map((x) => `${x.valor}=${x.n}`)]));
  const divergencias: string[] = [];
  // Pessoa, identificador e hash dependem de ids do caso: tira do próprio servidor real o primeiro de cada.
  const pessoas = await vivo("/entidades");
  const identificadores = await vivo("/identificadores");
  const comHash = (await vivo("/audios?limit=1000&duplicatas=todas")).itens.find((i: { tem_arquivo: boolean }) => i.tem_arquivo);
  const hash = comHash ? (await vivo(`/audios/${comHash.id}`)).sha256 : null;
  const dinamicos = [
    ...(pessoas.itens?.length ? [`entidade=${pessoas.itens[0].id}`] : []),
    ...(identificadores.identificadores?.length
      ? [`identificador=${identificadores.identificadores[0].tipo}:${identificadores.identificadores[0].valor_norm}`]
      : []),
    ...(hash ? [`sha256=${hash}`] : []),
  ];
  expect(
    dinamicos.map((d) => d.split("=")[0]),
    "pessoa, identificador e hash do caso sintético",
  ).toEqual(["entidade", "identificador", "sha256"]);
  for (const filtro of [...FILTROS_PARIDADE, ...COMBINADOS, ...dinamicos, "q=entregar", "q=codigo", "q=pix", "q=entregar&itens=texto"]) {
    const com = (rota: string, extra = "") => `${rota}?${[filtro, extra].filter(Boolean).join("&")}&duplicatas=todas`;
    const a = await vivo(com("/audios/ids"));
    const b = await pacote(com("/audios/ids"));
    if (JSON.stringify(a.ids) !== JSON.stringify(b.ids)) divergencias.push(`ids [${filtro}]: vivo ${JSON.stringify(a.ids)} × pacote ${JSON.stringify(b.ids)}`);
    const id = a.ids[0] ?? 1;
    const pa = await vivo(com("/audios/posicao", `id=${id}`));
    const pb = await pacote(com("/audios/posicao", `id=${id}`));
    if (JSON.stringify(pa) !== JSON.stringify(pb)) divergencias.push(`posicao [${filtro}]: ${JSON.stringify(pa)} × ${JSON.stringify(pb)}`);
    if (filtro.includes("combinado=")) {
      const ca = JSON.stringify(await vivo(com("/audios/combinado")));
      const cb = JSON.stringify(await pacote(com("/audios/combinado")));
      if (ca !== cb) divergencias.push(`combinado [${filtro}]: vivo ${ca} × pacote ${cb}`);
    }
    const na = JSON.stringify(await vivo(com("/audios/na-imagem")));
    if (na !== JSON.stringify(await pacote(com("/audios/na-imagem")))) divergencias.push(`na-imagem [${filtro}]: ${na}`);
    const fa = contagens(await vivo(com("/audios/facetas", `campos=${CAMPOS}`)));
    const fb = contagens(await pacote(com("/audios/facetas", `campos=${CAMPOS}`)));
    for (const k of Object.keys(fa))
      if (!filtro.includes(`${k}=false`) && JSON.stringify(fa[k]) !== JSON.stringify(fb[k]))
        divergencias.push(`faceta ${k} [${filtro}]: ${JSON.stringify(fa[k])} × ${JSON.stringify(fb[k])}`);
  }
  expect(divergencias.join("\n")).toBe("");
});

// O combo Filtro: os prontos do servidor real e do pacote, com a contagem de cada um. Fora da comparação: os que o pacote omite por
// falta de dado (Áudios sem arquivo localizado, Repetidas entre fontes) e "Com texto lido das mídias" (ver acima: com_midia).
test("Servidor emulado × servidor real: filtros prontos", async ({ page }) => {
  test.skip(test.info().project.name === "celular", "mesma resposta; o PC basta");
  await page.goto(url("index.html") + "#/analise");
  await expect(page.getByText("Seu código é 1234").first()).toBeVisible({ timeout: 15000 });
  const vivo = await (await page.request.get("/api/audios/filtros-prontos", { headers: { "X-Kinsight-Caso": "caso-e2e" } })).json();
  const pacote = await page.evaluate(async () => (await fetch("api/audios/filtros-prontos")).json());
  const FORA = ["nao-localizados", "repetidas", "texto-midias"];
  const lista = (r: { filtros: { id: string }[] }) => r.filtros.filter((f) => !FORA.includes(f.id));
  expect(lista(pacote)).toEqual(lista(vivo));
  expect(lista(pacote).length).toBeGreaterThan(5);
});

// A página Análise no pacote, por dentro (etapas 2 e 3): o combo Filtro com os prontos, a barra de filtros e o filtro combinado em
// blocos com a contagem de cada um, tudo pelos mesmos componentes da interface.
test("Análise do pacote (#/analise): combo Filtro, combinado em blocos e funil, pelos componentes da interface", async ({ page }) => {
  test.skip(test.info().project.name === "celular", "a Análise ao vivo é só do computador");
  await page.goto(url("index.html") + "#/analise");
  await expect(page.getByText("25 itens", { exact: true })).toBeVisible({ timeout: 15000 });
  // um pronto: marca os filtros e a contagem cai
  const combo = page.locator("select").filter({ hasText: "[Sem filtro]" });
  await combo.selectOption({ value: "p:apagados" });
  await expect(page.getByText("1 itens", { exact: true })).toBeVisible();
  await combo.selectOption({ index: 0 });
  await expect(page.getByText("25 itens", { exact: true })).toBeVisible();
  // o combinado: abre a janela e confere que o editor existe (a edição em si é da interface)
  await page.getByRole("button", { name: "Combinar" }).click();
  await expect(page.getByRole("dialog").or(page.getByText(/Filtro combinado/i).first())).toBeVisible();
});

// Persistência por pacote (etapa 4): o que a pessoa faz na Análise do pacote sobrevive a fechar e reabrir, por file://, sem tocar no
// que outro arquivo local guardou, e vai e volta por um arquivo.
test("Análise do pacote: filtros lembrados, preferências, filtros salvos e exportar/importar entre as visitas", async ({ page }) => {
  test.skip(test.info().project.name === "celular", "a Análise ao vivo é só do computador");
  await page.goto(url("index.html") + "#/analise");
  await expect(page.getByText("25 itens", { exact: true })).toBeVisible({ timeout: 15000 });
  // 1. um filtro, lembrado ao reabrir pelo endereço limpo
  await page.locator("select").filter({ hasText: "[Sem filtro]" }).selectOption({ value: "p:apagados" });
  await expect(page.getByText("1 itens", { exact: true })).toBeVisible();
  // 2. uma preferência (desfoque das mídias), que vai pelo PUT /preferencias do adaptador
  await page.getByRole("button", { name: "Desfoque" }).click();
  // sai e volta: a página fecha (pagehide grava) e abre de novo pelo endereço limpo
  await page.goto("about:blank");
  await page.goto(url("index.html") + "#/analise");
  await expect(page.getByText("1 itens", { exact: true })).toBeVisible({ timeout: 15000 });
  await expect(page.getByRole("button", { name: "Desfoque" })).toHaveAttribute("aria-pressed", "true");
  // o armazenamento verdadeiro do navegador só tem o bloco deste pacote (nada solto: ele é um só para todo arquivo local)
  const reais = await page.evaluate(() => {
    const f = document.createElement("iframe");
    document.body.appendChild(f);
    return Object.keys((f.contentWindow as Window).localStorage);
  });
  expect(reais.filter((k) => !k.startsWith("kinsight.pacote.") && !k.startsWith("kinsight.marcas."))).toEqual([]);
  // 4. exportar e importar: o arquivo leva as escolhas; zerar e importar de volta as devolve
  const [baixado] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Levar", exact: true }).click()]);
  expect(baixado.suggestedFilename()).toMatch(/^analise-.+\.json$/);
  const conteudo = (await (await baixado.createReadStream()).toArray()).join("");
  const arquivo = JSON.parse(conteudo);
  expect(arquivo).toMatchObject({ formato: "kinsight-configuracao-do-pacote" });
  expect(Object.keys(arquivo.dados).length).toBeGreaterThan(1);
  // arquivo de outro pacote é recusado, sem mudar nada
  const outro = JSON.stringify({ ...arquivo, pacote_id: "outro" });
  await page.getByLabel("Escolhas em arquivo (.json)").evaluate((el, texto) => {
    const dt = new DataTransfer();
    dt.items.add(new File([texto], "outro.json", { type: "application/json" }));
    (el as HTMLInputElement).files = dt.files;
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }, outro);
  await expect(page.getByText(/de outro pacote/)).toBeVisible();
});

// Fase 5: levar as marcas em arquivo e trazê-las de volta (de outro pacote do mesmo caso), com prévia e confirmação.
test("Análise do pacote: Levar marcas baixa o arquivo v2 e Trazer marcas mostra a prévia e junta ao confirmar", async ({ page }) => {
  test.skip(celular(page), "o menu lateral com as marcas é só do computador");
  await page.goto(url("index.html") + "#/analise");
  await expect(page.getByText("25 itens", { exact: true })).toBeVisible({ timeout: 15000 });
  // o pacote_id vem do arquivo das escolhas (o mesmo manifesto)
  const [escolhas] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Levar", exact: true }).click()]);
  const pacote: string = JSON.parse((await (await escolhas.createReadStream()).toArray()).join("")).pacote_id;
  const chave = async () => page.evaluate(() => Object.keys(localStorage).find((k) => k.startsWith("kinsight.marcas.")) ?? "");
  const entrada = {
    tipo: "kinsight-marcacoes-do-pacote",
    versao: 2,
    caso: null,
    marcadores: [{ nome: "teste e2e trazer", cor: "#2F7DF6" }],
    itens: {} as Record<string, string[]>,
  };
  try {
    // sem marcas ainda: levar avisa em vez de baixar um arquivo vazio
    await page.getByRole("button", { name: "Levar marcas" }).click();
    await expect(page.getByText("ainda não marcou nada")).toBeVisible();
    // um arquivo do mesmo pacote: a prévia lista o marcador novo e confirmar o guarda
    const texto = JSON.stringify({ ...entrada, pacote, gerado_em: new Date().toISOString() });
    await page.getByLabel("Marcas em arquivo (.json)").evaluate((el, t) => {
      const dt = new DataTransfer();
      dt.items.add(new File([t], "marcas.json", { type: "application/json" }));
      (el as HTMLInputElement).files = dt.files;
      el.dispatchEvent(new Event("change", { bubbles: true }));
    }, texto);
    const previa = page.getByRole("dialog", { name: "Trazer marcas" });
    await expect(previa).toBeVisible();
    await expect(previa).toContainText("1 marcador novo: teste e2e trazer");
    await previa.getByRole("button", { name: "Trazer" }).click();
    await page.waitForLoadState("load");
    await expect.poll(chave).not.toBe("");
    const guardado = JSON.parse((await page.evaluate((k) => localStorage.getItem(k), await chave())) ?? "{}");
    expect(guardado.marcadores.map((m: { nome: string }) => m.nome)).toContain("teste e2e trazer");
    // agora há o que levar
    const [baixado] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Levar marcas" }).click()]);
    expect(baixado.suggestedFilename()).toMatch(/^marcacoes-.+\.json$/);
  } finally {
    await page.evaluate(() =>
      Object.keys(localStorage)
        .filter((k) => k.startsWith("kinsight.marcas."))
        .forEach((k) => localStorage.removeItem(k)),
    );
  }
});

// Pacote com senha (etapa 4): as escolhas vão cifradas, sem filtro nem nome em claro no armazenamento do navegador, e voltam com a senha.
test("Análise do pacote com senha: as escolhas ficam cifradas no navegador e voltam ao abrir de novo", async ({ page }) => {
  test.skip(celular(page), "a Análise ao vivo é só do computador");
  const abrir = async () => {
    await page.goto(urlSenha("index.html") + "#/analise");
    const caixa = page.getByRole("dialog", { name: "Senha do pacote" });
    // Na segunda abertura, na mesma aba, o cofre pode já ter a chave da sessão e não pedir a senha de novo.
    if (await caixa.isVisible({ timeout: 3000 }).catch(() => false)) {
      await caixa.getByLabel("Senha").fill("senha-e2e");
      await caixa.getByRole("button", { name: "Abrir" }).click();
    }
    await expect(page.getByText(/^\d+ itens$/)).toBeVisible({ timeout: 30_000 });
  };
  await abrir();
  await page.locator("select").filter({ hasText: "[Sem filtro]" }).selectOption({ value: "p:apagados" });
  await expect(page.getByText("1 itens", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Desfoque" }).click();
  await page.goto("about:blank"); // a gravação cifrada sai em segundo plano; dá o tempo de sair antes de olhar
  await abrir();
  await expect(page.getByText("1 itens", { exact: true })).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole("button", { name: "Desfoque" })).toHaveAttribute("aria-pressed", "true");
  // o que o navegador guardou de verdade (o armazenamento real, visto por um iframe): um bloco só, ilegível
  const real = await page.evaluate(() => {
    const f = document.createElement("iframe");
    document.body.appendChild(f);
    const s = (f.contentWindow as Window).localStorage;
    return Object.fromEntries(Object.keys(s).map((k) => [k, s.getItem(k) ?? ""]));
  });
  const blocos = Object.entries(real).filter(([k]) => k.startsWith("kinsight.pacote."));
  expect(blocos.length).toBe(1);
  expect(blocos[0][1]).not.toContain("analise");
  expect(blocos[0][1]).not.toContain("{");
  expect(Object.keys(real).filter((k) => !k.startsWith("kinsight.pacote.") && !k.startsWith("kinsight.marcas."))).toEqual([]);
});

// Rotina, linha do tempo e No mesmo momento (etapa 5): o servidor emulado contra o real, filtro a filtro e item a item.
test("Servidor emulado × servidor real: rotina, linha do tempo e no mesmo momento", async ({ page }) => {
  test.skip(test.info().project.name === "celular", "mesma resposta; o PC basta");
  await page.goto(url("index.html") + "#/analise");
  await expect(page.getByText("Seu código é 1234").first()).toBeVisible({ timeout: 15000 });
  const vivo = async (caminho: string) => (await page.request.get(`/api${caminho}`, { headers: { "X-Kinsight-Caso": "caso-e2e" } })).json();
  const pacote = (caminho: string) => page.evaluate(async (c) => (await fetch(`api${c}`)).json(), caminho);
  const divergencias: string[] = [];
  // As chaves em ordem alfabética: a ordem em que cada lado as escreve não é o contrato.
  const canon = (v: unknown): unknown =>
    Array.isArray(v)
      ? v.map(canon)
      : v && typeof v === "object"
        ? Object.fromEntries(
            Object.entries(v)
              .sort(([x], [y]) => (x < y ? -1 : 1))
              .map(([k, x]) => [k, canon(x)]),
          )
        : v;
  // O momento: o cabeçalho e, de cada item, o id, a distância e se o horário é aproximado (os campos do item são os da tabela, já conferidos).
  const enxuto = (caminho: string, v: { itens?: { id: number; delta: number; horario_aproximado: boolean }[] }) =>
    caminho.startsWith("/momento") ? { ...v, itens: v.itens?.map((i) => [i.id, i.delta, i.horario_aproximado]) } : v;
  const confere = async (caminho: string) => {
    const a = JSON.stringify(canon(enxuto(caminho, await vivo(caminho))));
    const b = JSON.stringify(canon(enxuto(caminho, await pacote(caminho))));
    if (a !== b) divergencias.push(`${caminho}\n  vivo   ${a.slice(0, 700)}\n  pacote ${b.slice(0, 700)}`);
  };
  for (const f of ["", "itens=audio", "tag=Marcador E2E", "dia_semana=0,6", "hora_de=22&hora_ate=5", "de=2024-03-10&ate=2024-03-12", "apagado=true"]) {
    const com = (rota: string, extra = "") => `${rota}?${[f, extra].filter(Boolean).join("&")}&duplicatas=todas`;
    await confere(com("/audios/rotina"));
    for (const g of ["", "granularidade=hora", "granularidade=semana", "granularidade=mes", "serie=fonte"]) await confere(com("/audios/linha-tempo", g));
  }
  // o momento: cada item do caso, com a janela padrão, a larga e os aproximados
  const ids: number[] = (await vivo("/audios/ids?duplicatas=todas")).ids;
  for (const id of ids) {
    await confere(`/momento?item=${id}&antes=15&depois=15`);
    await confere(`/momento?item=${id}&antes=240&depois=60&aproximados=true`);
  }
  expect(divergencias.join("\n")).toBe("");
});

// Galeria e Visualizador da Análise do pacote (etapa 5): os endereços da API de mídia viram os arquivos do pacote, por file://.
test("Análise do pacote (#/analise): Galeria com as miniaturas do pacote e o item aberto com o original", async ({ page }) => {
  test.skip(celular(page), "a Análise ao vivo é só do computador");
  await page.goto(url("index.html") + "#/analise");
  await expect(page.getByText("25 itens", { exact: true })).toBeVisible({ timeout: 15000 });
  await page.locator(".k-aba", { hasText: "Galeria" }).click();
  const mini = page.locator("img[src$='.mini.jpg']").first();
  await expect(mini).toBeVisible();
  // o arquivo do pacote carregou de verdade (não é o endereço da API, que por file:// não existe)
  await expect.poll(() => mini.evaluate((i: HTMLImageElement) => i.naturalWidth)).toBeGreaterThan(0);
  expect(await mini.getAttribute("src")).toMatch(/^midia\/.+\.mini\.jpg$/);
  await mini.click();
  const aberto = page.locator("img[src^='midia/']:not([src$='.mini.jpg'])").first();
  await expect(aberto).toBeVisible();
  await expect.poll(() => aberto.evaluate((i: HTMLImageElement) => i.naturalWidth)).toBeGreaterThan(0);
  expect(await page.evaluate(() => (window as unknown as { K?: { faltas?: string[] } }).K?.faltas?.filter((f) => /midia|arquivo/.test(f)) ?? [])).toEqual([]);

  // só miniaturas: a galeria mostra a miniatura; o original não está no pacote e o item aberto não finge ter
  await page.goto(urlDe("pacote-miniaturas", "index.html") + "#/analise");
  await expect(page.getByText(/^\d+ itens$/)).toBeVisible({ timeout: 15000 });
  await page.locator(".k-aba", { hasText: "Galeria" }).click();
  const so = page.locator("img[src$='.mini.jpg']").first();
  await expect(so).toBeVisible();
  await expect.poll(() => so.evaluate((i: HTMLImageElement) => i.naturalWidth)).toBeGreaterThan(0);
  await so.click();
  await expect(page.locator("img[src^='midia/']:not([src$='.mini.jpg'])")).toHaveCount(0);
});

// O vídeo pergunta ao servidor como tocar (`/anexos/{id}/video`) antes de desenhar o <video>: sem resposta no pacote, ficava uma caixa preta.
test("Análise do pacote (#/analise): o vídeo aberto pela Galeria toca do disco", async ({ page }) => {
  test.skip(celular(page), "a Análise ao vivo é só do computador");
  await page.goto(urlDe("pacote-video", "index.html") + "#/analise");
  await expect(page.getByText(/^\d+ itens$/)).toBeVisible({ timeout: 15000 });
  await page.locator(".k-aba", { hasText: "Galeria" }).click();
  await page.locator("img[src$='.mini.jpg']").first().click();
  const video = page.locator("video[src$='.mp4']").first();
  await expect(video).toBeVisible();
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.videoWidth)).toBe(160);
  await video.evaluate((v: HTMLVideoElement) => ((v.muted = true), v.play()));
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.currentTime)).toBeGreaterThan(0);
  expect((await faltas(page)).filter((f) => f.includes("/video"))).toEqual([]);
});

test("Leitor do pacote: o vídeo da conversa toca do disco", async ({ page }) => {
  test.skip(celular(page), "o mesmo player; o PC basta");
  await page.goto(urlDe("pacote-video", "conversas.html"));
  const conversas = page.locator("#lista .conv");
  await expect(conversas.first()).toBeVisible();
  const video = page.locator("#msgs video").first();
  for (let i = 0; i < (await conversas.count()) && !(await video.count()); i++) {
    await conversas.nth(i).click();
    await expect(page.locator("#msgs .bolha").first()).toBeVisible();
  }
  await video.scrollIntoViewIfNeeded();
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.videoWidth)).toBe(160);
  await video.evaluate((v: HTMLVideoElement) => ((v.muted = true), v.play()));
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.currentTime)).toBeGreaterThan(0);
});

// O detalhe de cada item (etapa 6): vizinhos, respostas, ocorrências do arquivo, IA e voz contra o servidor real, no mesmo caso.
// Fora da comparação, por construção (etapa 8): `outras_fontes` e `tambem_fontes` (o pacote não leva de que item uma linha é cópia),
// os identificadores brutos e os campos de origem que o pacote não grava.
test("Servidor emulado × servidor real: detalhe do item", async ({ page }) => {
  test.skip(test.info().project.name === "celular", "mesma resposta; o PC basta");
  await page.goto(url("index.html") + "#/analise");
  await expect(page.getByText("Seu código é 1234").first()).toBeVisible({ timeout: 15000 });
  const vivo = async (caminho: string) => (await page.request.get(`/api${caminho}`, { headers: { "X-Kinsight-Caso": "caso-e2e" } })).json();
  const pacote = (caminho: string) => page.evaluate(async (c) => (await fetch(`api${c}`)).json(), caminho);
  const ids: number[] = (await vivo("/audios/ids?duplicatas=todas")).ids;
  const ids_ = (l: { id: number }[]) => l.map((x) => x.id);
  const divergencias: string[] = [];
  type D = {
    contexto_antes: { id: number }[];
    contexto_depois: { id: number }[];
    ocorrencias: { id: number }[];
    respondido_por: { id: number }[];
    resposta_a: { id: number } | null;
    texto: string | null;
    transcricao: string | null;
    sha256: string | null;
    ts_epoch: number | null;
    ts_utc: string | null;
    resposta_id: number | null;
    encaminhada: boolean;
    llm: { relevancia: number; categorias: string[]; resumo: string | null; triagem: string | null; mencoes: { tipo: string; valor: string }[] } | null;
    falante: { rotulo: string } | null;
    anexos: { id: number; tipo: string; tem_arquivo: boolean }[];
  };
  const resumo = (d: D) => ({
    antes: ids_(d.contexto_antes),
    depois: ids_(d.contexto_depois),
    ocorrencias: ids_(d.ocorrencias),
    respondidoPor: ids_(d.respondido_por),
    respostaA: d.resposta_a?.id ?? null,
    texto: d.texto || null, // o pacote não grava o texto vazio
    transcricao: d.transcricao || null,
    sha256: d.sha256,
    ts_epoch: d.ts_epoch,
    ts_utc: d.ts_utc,
    resposta_id: d.resposta_id,
    encaminhada: d.encaminhada,
    llm: d.llm && {
      rel: d.llm.relevancia,
      cats: d.llm.categorias,
      resumo: d.llm.resumo,
      triagem: d.llm.triagem,
      mencoes: d.llm.mencoes.map((m) => `${m.tipo}:${m.valor}`),
    },
    falante: d.falante?.rotulo ?? null,
    anexos: d.anexos.map((a) => a.tipo),
  });
  for (const id of ids) {
    const a = resumo(await vivo(`/audios/${id}`));
    const b = resumo(await pacote(`/audios/${id}`));
    if (JSON.stringify(a) !== JSON.stringify(b)) divergencias.push(`#${id}\n  vivo   ${JSON.stringify(a)}\n  pacote ${JSON.stringify(b)}`);
  }
  expect(divergencias.join("\n")).toBe("");
});

// Revisão local (etapa 7): o leitor cria marcadores, marca itens, dá a SUA relevância e o SEU verificado na Análise do pacote; tudo fica no
// navegador, por cima do que o analista deixou, volta na visita seguinte, e mexer num marcador do analista o adota (cópia só do navegador).
test("Análise do pacote: marcadores, relevância e verificado do leitor ficam no navegador, por cima do analista", async ({ page }) => {
  test.skip(celular(page), "a Análise ao vivo é só do computador");
  await page.goto(url("index.html") + "#/analise");
  await expect(page.getByText("25 itens", { exact: true })).toBeVisible({ timeout: 15000 });
  // O gerenciador de marcadores do pacote não oferece o que depende do servidor (importar e levar marcas do caso).
  await page.getByRole("button", { name: "Marcadores", exact: true }).first().click();
  await expect(page.getByRole("button", { name: "Adicionar" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Levar marcas" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Importar marcas…" })).toHaveCount(0);
  await page.keyboard.press("Escape");
  const enviar = (metodo: string, caminho: string, corpo?: unknown) =>
    page.evaluate(
      async ([m, c, b]) => {
        const r = await fetch(`api${c}`, {
          method: m as string,
          headers: { "Content-Type": "application/json", "X-Kinsight": "1" },
          body: b ? (b as string) : undefined,
        });
        return { status: r.status, corpo: await r.json() };
      },
      [metodo, caminho, corpo === undefined ? "" : JSON.stringify(corpo)],
    );
  const item = async (id: number) =>
    (await page.evaluate(async (i) => (await fetch(`api/audios/${i}`)).json(), id)) as {
      relevancia: number | null;
      verificado: boolean;
      tags: string[];
      revisado_por: string | null;
    };
  const antes = await item(1);

  expect((await enviar("POST", "/marcadores", { nome: "Meu marcador", cor: "#00AA00" })).corpo).toMatchObject({ nome: "Meu marcador", tecla: "4" });
  expect((await enviar("POST", "/marcadores/aplicar", { ids: [1, 2], marcadores: ["Meu marcador"] })).corpo).toEqual({ ok: true, ids: [1, 2] });
  expect((await enviar("POST", "/audios/lote", { ids: [1], relevancia: 3, verificado: true })).corpo).toEqual({ ok: true, n: 1 });
  const depois = await item(1);
  expect(depois).toMatchObject({ relevancia: 3, verificado: true, revisado_por: "você, neste navegador" });
  expect(depois.tags).toContain("Meu marcador");
  expect(depois.tags).toEqual([...antes.tags, "Meu marcador"]); // o do analista continua lá

  // pôr ou tirar um marcador do analista o ADOTA: vira cópia sua (mesmo nome, só neste navegador) e o pacote não muda
  const tira = await enviar("POST", "/marcadores/aplicar", { ids: [1], marcadores: ["Marcador E2E"], remover: true });
  expect(tira.status).toBe(200);
  expect(tira.corpo).toEqual({ ok: true, ids: [1] });
  expect((await item(1)).tags).not.toContain("Marcador E2E");
  expect((await item(2)).tags.filter((t) => t === "Marcador E2E")).toHaveLength(1); // a cópia levou o outro item, sem duplicar
  // escrita que não é do leitor segue recusada
  expect((await enviar("POST", "/tarefas", { operacao: "leitor" })).status).toBe(403);

  // fica para a próxima visita: sai e volta, e o filtro pelo marcador do leitor acha os dois itens
  await page.goto("about:blank");
  await page.goto(url("index.html") + "#/analise?tag=Meu%20marcador");
  await expect(page.getByText("2 itens", { exact: true })).toBeVisible({ timeout: 15000 });
  await expect(page.getByText("Meu marcador").first()).toBeVisible();
  expect((await item(1)).relevancia).toBe(3);
});

// Duplicatas (etapa 8): sem `duplicatas=todas`, como a Análise ao vivo pede (o padrão da API esconde a cópia de uma mensagem que outra fonte
// também tem). O pacote leva de qual item cada linha é cópia e faz o mesmo: lista, ids, posição e facetas iguais, com e sem filtro.
test("Servidor emulado × servidor real: duplicatas entre fontes (o padrão esconde a cópia)", async ({ page }) => {
  test.skip(test.info().project.name === "celular", "mesma resposta; o PC basta");
  await page.goto(url("index.html") + "#/analise");
  await expect(page.getByText(/^\d+ itens$/)).toBeVisible({ timeout: 15000 });
  const vivo = async (caminho: string) => (await page.request.get(`/api${caminho}`, { headers: { "X-Kinsight-Caso": "caso-e2e" } })).json();
  const pacote = (caminho: string) => page.evaluate(async (c) => (await fetch(`api${c}`)).json(), caminho);
  const todos = (await vivo("/audios/ids?duplicatas=todas")).ids.length;
  const padrao = (await vivo("/audios/ids")).ids.length;
  const divergencias: string[] = [];
  const CAMPOS = "itens,fontes,tag,tipos,conversas,mes";
  const simples = (f: { campos: Record<string, { valor: string; n: number }[]> }) =>
    Object.fromEntries(Object.entries(f.campos).map(([k, l]) => [k, l.map((x) => `${x.valor}=${x.n}`)]));
  for (const filtro of ["", "duplicatas=so", "conversas=1", "conversas=1,2,4", "fontes=1", "fontes=2", "fontes=1,2", "itens=audio", "tag=Marcador E2E"]) {
    for (const rota of ["/audios/ids", "/audios/posicao?id=1"]) {
      const c = `${rota}${rota.includes("?") ? "&" : "?"}${filtro}`;
      const a = JSON.stringify(await vivo(c));
      const b = JSON.stringify(await pacote(c));
      if (a !== b) divergencias.push(`${c}\n  vivo   ${a.slice(0, 300)}\n  pacote ${b.slice(0, 300)}`);
    }
    const f = `/audios/facetas?${filtro}&campos=${CAMPOS}`;
    const fa = JSON.stringify(simples(await vivo(f)));
    const fb = JSON.stringify(simples(await pacote(f)));
    if (fa !== fb) divergencias.push(`${f}\n  vivo   ${fa}\n  pacote ${fb}`);
  }
  console.log(`itens do caso: ${todos}; com o padrão (cópias escondidas): ${padrao}`);
  expect(divergencias.join("\n")).toBe("");
});

// ─── A página da interface no lugar do Explorador e da Análise antigos (etapa 9) ──────────────────────────────────────────────────

const contagem = (page: Page) => page.getByText(/^\d+ itens$/);

test("Pessoas: o link abre a Análise já filtrada pela pessoa, e o filtro sai com o Limpar", async ({ page }) => {
  test.skip(celular(page), "a Análise ao vivo é só do computador (no celular o Explorador usa a mesma URL)");
  await page.goto(url("index.html"));
  await page.getByRole("link", { name: "Pessoas", exact: true }).click();
  await expect(page.getByText("Pessoa E2E").first()).toBeVisible();
  await page.getByRole("link", { name: "Ver os itens desta pessoa na Análise" }).click();
  await expect(contagem(page)).toBeVisible({ timeout: 15000 });
  expect(page.url()).toContain("entidade=");
  const filtrado = await contagem(page).innerText();
  await page.getByRole("button", { name: "Limpar" }).first().click();
  await expect(contagem(page)).not.toHaveText(filtrado); // sem o filtro há mais itens que os da pessoa
  expect(await faltas(page)).toEqual([]);
});

test("Identificadores: o link abre a Análise já filtrada pelo valor, e o filtro sai com o Limpar", async ({ page }) => {
  test.skip(celular(page), "a Análise ao vivo é só do computador (no celular o Explorador usa a mesma URL)");
  await page.goto(url("index.html"));
  await page.getByRole("link", { name: "Identificadores citados", exact: true }).click();
  await page.getByRole("button", { name: "Todos" }).first().click();
  await expect(page.getByText("123.456.789-09")).toBeVisible();
  await page.getByRole("link", { name: "Ver os itens na Análise" }).first().click();
  await expect(contagem(page)).toBeVisible({ timeout: 15000 });
  expect(decodeURIComponent(page.url())).toContain("identificador=cpf:");
  const filtrado = await contagem(page).innerText();
  await page.getByRole("button", { name: "Limpar" }).first().click();
  await expect(contagem(page)).not.toHaveText(filtrado);
  expect(await faltas(page)).toEqual([]);
});

// Busca por item: a palavra no fim de uma mensagem longa (fora da prévia de 120 caracteres) acha o item pelo índice de palavras do pacote.
// `servidor_e2e.py` grava `sentinelafimlongo` no fim de um texto de 300+ caracteres.
async function buscarPorItem(page: Page) {
  await page.getByRole("link", { name: "Explorador e Análise", exact: true }).click();
  const campo = page.getByPlaceholder(/Buscar na transcrição/);
  await campo.fill("sentinelafimlongo");
  await expect(page.getByText("1 itens", { exact: true })).toBeVisible({ timeout: 30_000 });
  await campo.fill("sentinelafimlongo OU zzzinexistente");
  await expect(page.getByText("1 itens", { exact: true })).toBeVisible();
  await campo.fill('"trecho longo" sentinelafimlongo');
  await expect(page.getByText("1 itens", { exact: true })).toBeVisible();
  await campo.fill("zzzinexistente");
  await expect(page.getByText("0 itens", { exact: true })).toBeVisible();
}

test("Busca por item: palavra do fim de uma mensagem longa acha o item", async ({ page }) => {
  test.skip(celular(page), "a Análise ao vivo é só do computador");
  await page.goto(url("index.html"));
  await buscarPorItem(page);
  expect(await faltas(page)).toEqual([]);
});

test("Busca por item com senha: as fatias do índice passam pelo cofre", async ({ page }) => {
  test.skip(celular(page), "a Análise ao vivo é só do computador");
  await page.goto(urlSenha("index.html"));
  const caixa = page.getByRole("dialog", { name: "Senha do pacote" });
  await caixa.getByLabel("Senha").fill("senha-e2e");
  await caixa.getByRole("button", { name: "Abrir" }).click();
  await expect(page.getByRole("heading", { name: "Caso E2E" })).toBeVisible({ timeout: 30_000 });
  await buscarPorItem(page);
  expect(await faltas(page)).toEqual([]);
});

test("Análise do pacote: No mesmo momento refaz a janela no navegador e abre pelo link da URL (?audio=&rel=momento)", async ({ page }) => {
  test.skip(celular(page), "a Análise ao vivo é só do computador");
  await page.goto(url("index.html") + "#/explorador");
  await expect(contagem(page)).toBeVisible({ timeout: 15000 });
  await page.getByText("Seu código é 1234").first().click();
  await page.locator(".k-aba", { hasText: "No mesmo momento" }).click();
  await expect(page.getByText(/em volta|Nada em volta|Item sem horário/i).first()).toBeVisible();
  // o link dos momentos fora do padrão: o item aberto e a aba pedida
  await page.goto(url("index.html") + "#/explorador?audio=5&rel=momento");
  await expect(page.locator(".dv-active-tab", { hasText: "No mesmo momento" })).toBeVisible({ timeout: 15000 });
  expect(await faltas(page)).toEqual([]);
});

test("Explorador no celular: a página da interface lê a tabela do pacote, filtra e abre o item", async ({ page }) => {
  test.skip(!celular(page), "é o caso do celular");
  await page.goto(url("index.html"));
  await page.getByRole("link", { name: "Explorador e Análise", exact: true }).click();
  await expect(page.getByText("Seu código é 1234").first()).toBeVisible({ timeout: 15000 });
  await page.getByPlaceholder(/Buscar na transcrição/).fill("entregar");
  await expect(page.getByText("Vou entregar amanhã").first()).toBeVisible({ timeout: 15000 });
  await expect(page.getByText("Seu código é 1234")).toHaveCount(0);
  expect(await faltas(page)).toEqual([]);
});

// As vozes da conversa no painel do leitor: contadas nos áudios do pacote, e o clique leva ao áudio da voz.
test("Leitor: Quem fala (pela voz) lista as vozes da conversa e leva aos áudios de cada uma", async ({ page }) => {
  test.skip(celular(page), "no celular o painel é uma folha; a seção e o clique são os mesmos");
  await page.goto(url("conversas.html"));
  const lista = page.locator("#lista .conv");
  await expect(lista.first()).toBeVisible({ timeout: 30_000 });
  const secao = page.locator("#info details.vozes");
  for (let i = 0, n = await lista.count(); i < n && !(await secao.count()); i++) {
    await lista.nth(i).click();
    await secao.waitFor({ state: "attached", timeout: 1500 }).catch(() => {});
  }
  await expect(secao.locator("summary")).toContainText("Quem fala (pela voz)");
  if (!(await secao.isVisible())) await page.locator("#btInfo").click();
  const voz = secao.locator("[data-voz]").first();
  await expect(voz).toContainText(/áudios?/);
  await voz.click();
  await expect(page.locator("#barraPessoa")).toBeVisible();
  await expect(page.locator("#barraPessoa")).toContainText(/1 de \d+/);
  await expect(page.locator("#msgs .da-pessoa").first()).toBeVisible();
  await page.locator("#barraPessoa [data-pfechar]").click();
  await expect(page.locator("#msgs .da-pessoa")).toHaveCount(0);
});

for (const rota of ["participantes", "espelhos", "triagem"])
  test(`A página ${rota} abre do disco, só leitura e sem pedidos sem resposta`, async ({ page }) => {
    await page.goto(url("index.html#/"));
    const tem = await page.evaluate(async () => (await (await fetch("/api/portatil/acervos")).json()) as Record<string, number>);
    expect(tem[rota]).toBeGreaterThan(0);
    await page.goto(url(`index.html#/${rota}`));
    await expect(page.locator("main")).not.toContainText(/não incluíd|Carregando/i);
    await page.waitForTimeout(1500);
    expect(await faltas(page)).toEqual([]);
    await expect(page.getByRole("button", { name: /Importar PIX|Nova análise|Confirmar|Descartar$/ })).toHaveCount(0);
    await expect(page.getByRole("link", { name: "Exportar planilha" })).toHaveCount(0);
  });
