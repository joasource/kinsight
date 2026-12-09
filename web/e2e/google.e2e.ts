import { assentar, celular, expect, test } from "./apoio";

test("fonte do Google: cartão e janela Acessos", async ({ page }) => {
  await page.goto("/fontes");
  await assentar(page);
  await expect(page.getByText("Fulano Sintético").first()).toBeVisible();
  await page.getByRole("button", { name: /^Acessos \(4[ )]/ }).click();
  await expect(page.getByText("não informa a porta lógica")).toBeVisible();
  await expect(page.getByText("198.51.100.7").first()).toBeVisible();
  await page.getByRole("button", { name: "IPs em comum" }).click();
  await expect(page.getByText("Nenhum IP usado por mais de uma conta do caso.")).toBeVisible();
  const sobra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(sobra).toBeLessThanOrEqual(0);
});

// Caso à parte (``_caso_gmail`` no servidor de teste).
test("e-mail do Gmail: bloco Gmail no item e anexo aberto", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("kinsight.caso", "caso-gmail"));
  const r = await page.request.get("/api/audios?caso=caso-gmail&categoria_gmail=Pessoal,Enviados&limit=50");
  const itens = (await r.json()).itens as { id: number; anexos: { id: number; nome: string | null }[] }[];
  const item = itens.find((i) => i.anexos.some((a) => a.nome?.endsWith(".pdf")))!;
  const pdf = item.anexos.find((a) => a.nome?.endsWith(".pdf"))!;
  await page.goto(`/explorar?audio=${item.id}`);
  await assentar(page);
  const bloco = page.getByRole("region", { name: "Gmail" }).last();
  await expect(bloco).toBeVisible();
  await expect(bloco.getByText("Rótulos")).toBeVisible();
  const anexo = await page.request.get(`/api/anexos/${pdf.id}/arquivo?caso=caso-gmail`);
  expect(anexo.ok()).toBeTruthy();
  expect((await anexo.body()).subarray(0, 4).toString()).toBe("%PDF");
  const sobra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(sobra).toBeLessThanOrEqual(0);
});

test("Drive e backup do Google: blocos no item, nota de voz aberta e cartão da fonte", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("kinsight.caso", "caso-gmail"));
  const itens = async (filtro: string) =>
    (await (await page.request.get(`/api/audios?caso=caso-gmail&limit=200&${filtro}`)).json()).itens as { id: number; conversa_nome: string | null }[];

  const compartilhado = (await itens("compartilhado=true"))[0];
  await page.goto(`/explorar?audio=${compartilhado.id}`);
  await assentar(page);
  await expect(page.getByRole("region", { name: "Drive" }).last()).toBeVisible();

  const voz = (await itens("itens=audio")).find((i) => i.conversa_nome?.startsWith("Backup do WhatsApp"))!;
  await page.goto(`/explorar?audio=${voz.id}`);
  await assentar(page);
  await expect(page.getByRole("region", { name: "Backup do Google" }).last()).toBeVisible();

  await page.goto("/fontes");
  await assentar(page);
  await expect(page.getByText("Backups de celular").first()).toBeVisible();
  await expect(page.getByText("Google Drive").first()).toBeVisible();
  const sobra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(sobra).toBeLessThanOrEqual(0);
});

test("Minha Atividade: conversa de pesquisas, gravação do Voice Match e cartão com as exclusões", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("kinsight.caso", "caso-gmail"));
  const r = await page.request.get("/api/audios?caso=caso-gmail&limit=200&atividade=pesquisa,voz");
  const itens = (await r.json()).itens as { id: number; tipo: string; conversa_nome: string | null }[];

  for (const nome of ["Minha Atividade — Pesquisa", "Minha Atividade — Voice Match"]) {
    const item = itens.find((i) => i.conversa_nome === nome)!;
    await page.goto(`/explorar?audio=${item.id}`);
    await assentar(page);
    await expect(page.getByRole("region", { name: "Minha Atividade" }).last()).toBeVisible();
  }

  await page.goto("/fontes");
  await assentar(page);
  await expect(page.getByText("Exclusão em massa:").first()).toBeVisible();
  const sobra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(sobra).toBeLessThanOrEqual(0);
});

// Filtro "Conteúdo" (conversa, e-mail, arquivos…): o servidor responde e a lista filtra; só o PC ganha o campo no painel.
test("Explorador: Conteúdo filtra por e-mail (PC) e o celular não ganha o campo", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("kinsight.caso", "caso-gmail"));
  const todos = (await (await page.request.get("/api/audios?caso=caso-gmail&limit=1")).json()).total as number;
  const emails = (await (await page.request.get("/api/audios?caso=caso-gmail&conteudo=email&limit=1")).json()).total as number;
  expect(emails).toBeGreaterThan(0);
  expect(emails).toBeLessThanOrEqual(todos);
  const meta = await (await page.request.get("/api/meta?caso=caso-gmail")).json();
  expect(meta.conteudos.email).toBe(emails);
  await page.goto("/explorar?conteudo=email");
  await assentar(page);
  await expect(page.getByText("Conteúdo: E-mails").first()).toBeVisible(); // chip do filtro ativo (PC e celular)
  if (!celular(page)) {
    await page
      .getByRole("button", { name: /^Filtros/ })
      .first()
      .click();
    await expect(page.getByRole("button", { name: /^E-mails/ }).first()).toBeVisible();
  }
});
