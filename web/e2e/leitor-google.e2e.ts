import { expect, test as base, type Page } from "@playwright/test";

// Pacote do leitor do retorno do Google aberto do disco (file://): citação (conta, zips, SHA-512), "ID no Google", os
// blocos no balão e no visualizador. Qualquer requisição que não seja do próprio pacote é falha.
const test = base.extend<{ problemas: string[] }>({
  problemas: [
    async ({ page }, usar) => {
      const problemas: string[] = [];
      page.on("pageerror", (e) => problemas.push(`erro de JavaScript: ${e.message}`));
      // o quadro isolado do e-mail (sem allow-scripts) recusa a injeção do próprio navegador de teste: não é erro da página (como em apoio.ts)
      page.on(
        "console",
        (m) =>
          m.type() === "error" && !m.text().startsWith("Blocked script execution in 'about:srcdoc'") && problemas.push(`console: ${m.text().slice(0, 300)}`),
      );
      page.on("request", (r) => {
        if (!/^(file|data|blob):/.test(r.url())) problemas.push(`requisição de fora do pacote: ${r.url()}`);
      });
      await usar(problemas);
      expect(problemas, "problemas registrados pela página").toEqual([]);
    },
    { auto: true },
  ],
});

const url = () => `file:///${test.info().config.rootDir.replace(/\\/g, "/").replace(/^\//, "")}/.sessao/leitor-google/pacote/index.html`;

async function origem(item: ReturnType<Page["locator"]>) {
  const ref = item.locator("details.ref").first();
  await ref.locator("summary").first().click();
  await expect(ref.getByText("Conta Google")).toBeVisible();
  await expect(ref.getByText("ID no Google")).toBeVisible();
  await expect(ref.getByText("SHA-512 do zip (calculado)")).toBeVisible();
  await expect(ref.getByText("id Cellebrite")).toHaveCount(0);
  return ref;
}

// Acervos (Minha Atividade, Drive, Fotos…) não são diálogo e não vão no leitor exportado (vão pelo Caso portátil); o
// backup do WhatsApp no Drive é conversa e vai, com a citação do Google.
test("Leitor exportado: só diálogos; o backup do WhatsApp no Drive leva a origem no Google", async ({ page }) => {
  await page.goto(url());
  await expect(page.getByText(/atividade:Search/)).toHaveCount(0);
  await expect(page.getByText(/Obra\/Fotos/)).toHaveCount(0);
  await page
    .getByText(/Backup do WhatsApp/)
    .first()
    .click();
  const ref = await origem(page.locator("#msgs [id^=i]").first());
  await ref.locator("details.g-bloco summary").click();
});

// O Caso portátil do mesmo retorno: os filtros prontos do Google, os blocos e o zip de origem no item e os acessos.
const faltas = (page: Page) => page.evaluate(() => (window as unknown as { K?: { faltas?: string[] } }).K?.faltas ?? []);
const urlPortatil = (rota: string) => url().replace(/pacote\/index\.html$/, `portatil/index.html${rota}`);

test("Caso portátil: filtro do Google, blocos do item com 'Conta' e acessos no mesmo momento", async ({ page }) => {
  test.skip((page.viewportSize()?.width ?? 0) < 768, "a Análise do pacote é só do computador");
  await page.goto(urlPortatil("#/analise?categoria_gmail=Pessoal%2CEnviados"));
  await expect(page.getByText("3 itens", { exact: true })).toBeVisible({ timeout: 20000 });
  const prontos = await page.evaluate(async () => (await (await fetch("/api/audios/filtros-prontos")).json()).filtros as { id: string; n: number }[]);
  const n = Object.fromEntries(prontos.map((f) => [f.id, f.n]));
  expect(n["emails-pessoais"]).toBe(3);
  for (const id of ["drive-compartilhados", "pesquisas-google", "lugares-consultados"]) expect(n[id], id).toBeGreaterThan(0);
  expect(n["lugar-reconhecido"]).toBeUndefined();
  const ids = await page.evaluate(async () => {
    const pedir = async (q: string) => (await (await fetch(`/api/audios/ids?${q}`)).json()).ids as number[];
    return { todos: await pedir(""), emails: await pedir("categoria_gmail=Pessoal,Enviados"), drive: await pedir("compartilhado=true") };
  });
  expect(ids.emails.length).toBeGreaterThan(0);
  expect(ids.emails.length).toBeLessThan(ids.todos.length);
  expect(ids.drive.length).toBeGreaterThan(0);

  await page.goto(urlPortatil(`#/analise?audio=${ids.emails[0]}`));
  await expect(page.getByRole("region", { name: "Gmail" }).last()).toBeVisible({ timeout: 20000 });
  await expect(page.getByText("Arquivo de origem").last()).toBeVisible();
  await expect(page.getByText("Origem no aparelho")).toHaveCount(0);

  // a tabela dos acessos é a mesma da tela ao vivo; no sintético eles ficam a horas dos itens (a tela vai até ±60 min)
  const acessos = await page.evaluate(async (ids) => {
    for (const id of ids) {
      const m = await (await fetch(`/api/momento?item=${id}&antes=1440&depois=1440`)).json();
      if (m.total_acessos) return { id, total: m.total_acessos as number };
    }
    return null;
  }, ids.todos);
  expect(acessos).not.toBeNull();
  expect(await faltas(page)).toEqual([]);
  await page.goto(urlPortatil(`#/analise?audio=${acessos!.id}&rel=momento`));
  await expect(page.locator(".dv-active-tab", { hasText: "No mesmo momento" })).toBeVisible({ timeout: 20000 });
  await expect(page.getByText(/em volta/).first()).toBeVisible();
  expect(await faltas(page)).toEqual([]);
});

// O e-mail não vai mais no leitor exportado: vai pelo módulo E-mails do Caso portátil (a mesma página /emails, lida dos blocos do pacote).
test("Caso portátil: o Gmail na página E-mails, com o fio, a origem e nada pedido fora do pacote", async ({ page }) => {
  test.skip((page.viewportSize()?.width ?? 0) < 768, "a página E-mails do pacote é testada no computador");
  await page.goto(urlPortatil("#/emails"));
  const lista = page.getByRole("listbox", { name: "Fios de e-mail" });
  await expect(lista.getByRole("option").first()).toBeVisible({ timeout: 20000 });
  await lista.getByRole("option").first().click();
  await expect(page.getByText("Origem do e-mail").first()).toBeVisible();
  // no pacote não há Montar fios; o .eml é o arquivo copiado para o pacote
  await expect(page.getByRole("button", { name: "Montar fios dos e-mails" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Baixar .eml" }).first()).toHaveAttribute("href", /^emails\/\d+\.eml$/);
  const eml = await page.getByRole("link", { name: "Baixar .eml" }).first().getAttribute("href");
  const outra = await page.context().newPage();
  await outra.goto(new URL(eml!, page.url()).href); // falha com ERR_FILE_NOT_FOUND se o arquivo não foi ao pacote
  await outra.close();
  // pacote com o Explorador (o padrão): a marca de quem lê passa pela tabela da Análise e aparece no fio
  if ((page.viewportSize()?.width ?? 0) >= 768) {
    const tecla = await page.evaluate(async () => {
      const cabecalho = { "Content-Type": "application/json" };
      const r = await fetch("/api/marcadores", { method: "POST", headers: cabecalho, body: JSON.stringify({ nome: "No misto" }) });
      return ((await r.json()) as { tecla: string }).tecla;
    });
    await page.reload();
    await expect(page.getByText("Origem do e-mail").first()).toBeVisible({ timeout: 20000 });
    await page.keyboard.press(tecla);
    await expect(page.getByRole("main").getByText("No misto").first()).toBeVisible();
  }
  expect(await faltas(page)).toEqual([]);
  // a busca lê os blocos do pacote
  await page.goto(urlPortatil("#/emails?q=assunto%3Ainexistente-zzz"));
  await expect(page.getByText("Nenhum e-mail com esse filtro")).toBeVisible({ timeout: 20000 });
  expect(await faltas(page)).toEqual([]);
});

test("Caso portátil só de e-mails com o HTML original: o quadro isolado abre do disco sem erro", async ({ page }) => {
  test.skip((page.viewportSize()?.width ?? 0) < 768, "o HTML é a leitura padrão só no computador");
  await page.goto(urlPortatil("#/emails").replace("/portatil/index.html", "/portatil-html/index.html"));
  const lista = page.getByRole("listbox", { name: "Fios de e-mail" });
  await expect(lista.getByRole("option").first()).toBeVisible({ timeout: 20000 });
  // nem todo e-mail sintético tem HTML: passa pelos fios até achar um
  const quadro = page.locator("main iframe, article iframe").first();
  const total = await lista.getByRole("option").count();
  let achou = false;
  for (let i = 0; i < total && !achou; i++) {
    await lista.getByRole("option").nth(i).click();
    await expect(page.getByText("Origem do e-mail").first()).toBeVisible();
    achou = await quadro.waitFor({ timeout: 1500 }).then(
      () => true,
      () => false,
    );
    if (!achou) await page.getByRole("button", { name: "Voltar à lista" }).click();
  }
  expect(achou, "nenhum e-mail com HTML no pacote").toBe(true);
  await expect(quadro).toHaveAttribute("sandbox", "allow-same-origin");
  await expect.poll(async () => (await quadro.boundingBox())?.height ?? 0).toBeGreaterThan(20);
  expect(await faltas(page)).toEqual([]);
});

test("Caso portátil só de e-mails: quem lê cria um marcador, marca pelo teclado e filtra por ele", async ({ page }) => {
  test.skip((page.viewportSize()?.width ?? 0) < 768, "teclas são do computador");
  const pacote = (rota: string) => urlPortatil(rota).replace("/portatil/index.html", "/portatil-html/index.html");
  await page.goto(pacote("#/emails"));
  const lista = page.getByRole("listbox", { name: "Fios de e-mail" });
  await expect(lista.getByRole("option").first()).toBeVisible({ timeout: 20000 });
  const total = await lista.getByRole("option").count();
  const tecla = await page.evaluate(async () => {
    const cabecalho = { "Content-Type": "application/json" };
    await fetch("/api/marcadores", { method: "POST", headers: cabecalho, body: JSON.stringify({ nome: "Conferir" }) });
    const r = await (await fetch("/api/marcadores")).json();
    return (r.marcadores as { nome: string; tecla: string }[]).find((m) => m.nome === "Conferir")!.tecla;
  });
  await page.reload();
  await lista.getByRole("option").first().click();
  await expect(page.getByText("Origem do e-mail").first()).toBeVisible();
  await page.keyboard.press(tecla);
  await expect(page.locator("main main, main").getByText("Conferir").first()).toBeVisible();
  // fica no navegador: depois de recarregar, a caixa do marcador filtra a lista
  await page.goto(pacote("#/emails?caixa=marcador%3AConferir"));
  await page.reload();
  await expect(lista.getByRole("option")).toHaveCount(1, { timeout: 20000 });
  expect(total).toBeGreaterThan(1);
  expect(await faltas(page)).toEqual([]);
});

for (const [pacote, paginas] of [
  ["portatil", ["arquivos", "atividade", "calendario"]],
  ["portatil-apple", ["notas", "calendario", "fotos"]],
] as const)
  for (const rota of paginas)
    test(`Caso portátil (${pacote}): a página ${rota} abre do disco com os itens do pacote e sem pedidos sem resposta`, async ({ page }) => {
      const endereco = (r: string) => urlPortatil(r).replace("/portatil/index.html", `/${pacote}/index.html`);
      await page.goto(endereco("#/"));
      const tem = await page.evaluate(async () => (await (await fetch("/api/portatil/acervos")).json()) as Record<string, number>);
      expect(tem[rota]).toBeGreaterThan(0);
      await page.goto(endereco(`#/${rota}`));
      await expect(page.locator("main")).not.toContainText(/não incluíd|Carregando/i);
      await page.waitForTimeout(1200);
      expect(await faltas(page)).toEqual([]);
    });
