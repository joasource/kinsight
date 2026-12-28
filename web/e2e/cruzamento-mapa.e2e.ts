import type { Locator, Page } from "@playwright/test";
import type { Cruzamento } from "../src/api/types";
import { assentar, expect, test } from "./apoio";

// O caso sintético tem duas fontes e o mapa só aparece com três aparelhos: a resposta do servidor é trocada por uma
// com quatro fontes (dados inventados), com um nome de fonte e um de conversa bem longos, para acusar sobra lateral.
const NOMES = ["Celular A", "Celular B", "Aparelho de rótulo comprido demais para caber na caixa", "FULANA SINTÉTICA MARIA GOMES"];
const na = (itens: number) => ({
  nomes: ["Contato de nome bastante comprido para uma coluna só"],
  conversas: itens ? [1] : [],
  grupos: 1,
  itens,
  contato: true,
});
const lado = (id: number, fonte: number, so_neste: number, so_no_periodo: number) => ({
  id,
  jid: "1@g.us",
  tipo: "grupo" as const,
  nome: "Grupo sintético",
  conta: `conta ${fonte}`,
  conta_nome: `Conta ${fonte}`,
  conta_telefone: null,
  itens: 100 + so_neste,
  de: "2026-01-01T10:00:00",
  ate: "2026-02-01T10:00:00",
  apagadas: 0,
  so_neste,
  so_no_periodo,
  fontes: [fonte],
});
const DADOS: Cruzamento = {
  varias: true,
  fontes: NOMES.map((rotulo, i) => ({
    id: i + 1,
    tipo: "ufdr",
    rotulo,
    itens: 1000,
    modelo: null,
    aparelho: null,
    imei: `${i + 1}`.repeat(15),
    titulares: [],
  })),
  entre_aparelhos: [],
  grupos: [{ dialogo_id: 1, comuns: 100, nome: "Grupo sintético", jid: "1@g.us", fontes: [1, 2], lados: [lado(1, 1, 30, 7), lado(2, 2, 5, 0)] }],
  numeros_total: 2,
  numeros: [
    {
      telefone: "+55 (00) 90000-0001",
      numero: "5500900000001",
      rotulo: null,
      por_fonte: { 1: na(5), 2: na(3), 3: na(0) },
      conversas: [1],
      fontes_com_conversa: 2,
      itens: 8,
    },
    {
      telefone: "+55 (00) 90000-0002",
      numero: "5500900000002",
      rotulo: null,
      por_fonte: { 3: na(4), 4: na(2) },
      conversas: [1],
      fontes_com_conversa: 2,
      itens: 6,
    },
  ],
  arquivos_total: 1,
  arquivos: [
    {
      sha256: "A".repeat(64),
      tipo: "imagem",
      fontes: 2,
      itens: [1, 1, 3].map((fonte_id, i) => ({
        id: i + 1,
        fonte_id,
        conversa_id: fonte_id,
        ts_local: "2026-01-05T10:00:00",
        tipo: "imagem",
        conversa: "Conversa com um nome muito comprido que precisa quebrar na etiqueta em vez de vazar",
      })),
    },
  ],
  pares: [
    { a: 1, b: 2, numeros: 1, numeros_com_conversa: 1, grupos: 1, entre: 0, arquivos: 0 },
    { a: 1, b: 3, numeros: 1, numeros_com_conversa: 0, grupos: 0, entre: 0, arquivos: 1 },
    { a: 1, b: 4, numeros: 0, numeros_com_conversa: 0, grupos: 0, entre: 0, arquivos: 0 },
    { a: 2, b: 3, numeros: 1, numeros_com_conversa: 0, grupos: 0, entre: 0, arquivos: 0 },
    { a: 2, b: 4, numeros: 0, numeros_com_conversa: 0, grupos: 0, entre: 0, arquivos: 0 },
    { a: 3, b: 4, numeros: 1, numeros_com_conversa: 1, grupos: 0, entre: 0, arquivos: 0 },
  ],
  duplicatas: {},
};

// Os momentos e uma conversa direta, para o detalhe de cada tipo no computador.
const MOMENTOS = {
  unidade: "fonte",
  unidades: 4,
  pico: [
    {
      tipo: "pico",
      inicio_ts: 1000,
      inicio_local: "2026-01-05 21:40:00",
      fim_local: "2026-01-05 21:50:00",
      item_id: 1,
      forca: 9,
      unidades: [1, 2].map((id) => ({ id, rotulo: NOMES[id - 1], itens: 30, normal: 2, horas: null, item_id: 1, conversa_id: 1 })),
    },
  ],
  silencio: [],
  apagadas: [],
};
const DA_MESA: Cruzamento = {
  ...DADOS,
  entre_aparelhos: [{ dialogo_id: 2, comuns: 40, nome: null, jid: "2@s.whatsapp.net", fontes: [1, 2], lados: [lado(3, 1, 0, 0), lado(4, 2, 2, 2)] }],
  duplicatas: { msg_uid: 12 },
};

const noCelular = () => test.info().project.name === "celular";

/** O arranjo da mesa fica no servidor, que é dividido: cada teste deixa o padrão para o seguinte. */
test.afterEach(async ({ page }) => {
  if (noCelular()) return;
  // fecha a página antes, para uma gravação atrasada do arranjo não vir depois da limpeza
  await page.goto("about:blank");
  const prefs = (await (await page.request.get("/api/preferencias")).json()) as { pc: Record<string, unknown> };
  const dados = Object.fromEntries(Object.entries(prefs.pc).filter(([k]) => !k.startsWith("cruzamento.")));
  expect((await page.request.put("/api/preferencias/pc", { data: { dados }, headers: { "X-Kinsight": "1" } })).ok()).toBe(true);
});

/** Nomes das fontes que passam da caixa no desenho do mapa. */
const vazamNoMapa = (mapa: Locator) =>
  mapa.locator("g:has(title)").evaluateAll((gs) =>
    gs
      .filter((g) => {
        const [caixa, texto] = [g.querySelector("rect")!.getBoundingClientRect(), g.querySelector("text")!.getBoundingClientRect()];
        return texto.left < caixa.left || texto.right > caixa.right;
      })
      .map((g) => g.textContent),
  );

const sobraLateral = (page: Page) =>
  page.evaluate(() =>
    [document.documentElement, ...document.querySelectorAll(".overflow-y-auto")].map((e) => e.scrollWidth - e.clientWidth).reduce((a, b) => Math.max(a, b), 0),
  );

const aba = (page: Page, nome: string) => page.locator(".k-aba", { hasText: new RegExp(`^${nome}\\d*$`) });

test("mesa no computador com quatro fontes: par pelo mapa, filtros, ordem, detalhes e disposição", async ({ page }) => {
  test.skip(noCelular(), "a mesa é só do computador");
  let consultas = 0;
  await page.route("**/api/cruzamento", (r) => {
    consultas++;
    return r.fulfill({ json: DA_MESA });
  });
  await page.route("**/api/momento/fora-do-padrao", (r) => r.fulfill({ json: MOMENTOS }));
  await page.goto("/cruzamento");
  await assentar(page);
  const numeros = page.getByRole("table", { name: "Números em comum" });
  const linhas = (t: Locator) => t.locator("tbody tr");
  await expect(linhas(numeros)).toHaveCount(2);
  await expect(numeros.getByRole("columnheader")).toHaveCount(7); // contagem, número, quatro fontes, itens
  for (const nome of ["Números em comum", "Grupos em comum", "Entre os aparelhos", "Arquivos iguais", "Mapa", "Momentos"])
    await expect(aba(page, nome)).toBeInViewport({ ratio: 1 });
  await expect(aba(page, "Números em comum")).toContainText("2");
  // A página não rola: cada painel rola por dentro.
  expect(await page.evaluate(() => document.documentElement.scrollHeight - window.innerHeight)).toBeLessThanOrEqual(0);
  expect(await sobraLateral(page)).toBeLessThanOrEqual(0);

  await aba(page, "Mapa").click();
  await expect(page).toHaveURL(/ver=mapa/);
  const mapa = page.getByRole("img", { name: /Mapa das fontes/ });
  await expect(mapa).toBeVisible();
  expect(await vazamNoMapa(mapa), "nomes que passam da caixa").toEqual([]);
  const par = page.getByRole("button", { name: /Celular A ↔ Celular B/ });
  await par.click();
  await expect(page).toHaveURL(/fontes=1%2C2/);
  await expect(page.getByRole("status").filter({ hasText: "Mostrando" })).toHaveText("Mostrando só o que há em comum entre Celular A e Celular B");
  const fontes = page.getByRole("group", { name: "Fontes" });
  await expect(fontes.getByRole("button", { pressed: true })).toHaveCount(2);
  await aba(page, "Números em comum").click();
  await expect(linhas(numeros)).toHaveCount(1);
  await expect(numeros.getByRole("columnheader")).toHaveCount(5);
  await page.getByRole("button", { name: "Limpar filtro" }).click();
  await expect(linhas(numeros)).toHaveCount(2);

  await page
    .getByRole("group", { name: "Números" })
    .getByRole("button", { name: /Em 3\+ fontes/ })
    .click();
  await expect(linhas(numeros)).toHaveCount(1);
  await page.getByRole("button", { name: "Limpar filtro" }).click();
  await numeros.getByRole("columnheader", { name: "Itens" }).getByRole("button").click();
  await expect(numeros.getByRole("columnheader", { name: "Itens" })).toHaveAttribute("aria-sort", "descending");

  const detalhe = page.locator('section[aria-label="Detalhe"]');
  await expect(detalhe).toHaveText("Escolha uma linha para ver o detalhe");
  await linhas(numeros).first().click();
  await expect(detalhe.getByRole("link", { name: /abrir conversa/ }).first()).toBeVisible();
  await expect(linhas(numeros).first()).toBeFocused();
  await aba(page, "Grupos em comum").click();
  await linhas(page.getByRole("table", { name: "Grupos em comum" }))
    .first()
    .click();
  await expect(detalhe.getByText("Falta no outro, no período comum", { exact: true })).toBeVisible();
  await aba(page, "Entre os aparelhos").click();
  await linhas(page.getByRole("table", { name: "Entre os aparelhos" }))
    .first()
    .click();
  await expect(detalhe).toContainText("40 mensagens nos dois lados");
  await aba(page, "Arquivos iguais").click();
  await linhas(page.getByRole("table", { name: "Arquivos iguais" }))
    .first()
    .click();
  await expect(detalhe).toContainText("A".repeat(64));
  await aba(page, "Momentos").click();
  await linhas(page.getByRole("table", { name: "Momentos" }))
    .first()
    .click();
  await expect(detalhe.getByRole("link", { name: "o que aconteceu em volta" })).toBeVisible();
  await page.getByRole("button", { name: /12 mensagens repetidas/ }).click();
  await expect(page.getByText(/pelo mesmo identificador da mensagem/)).toBeVisible();
  expect(await sobraLateral(page)).toBeLessThanOrEqual(0);
  // trocar de painel não consulta de novo
  expect(consultas).toBe(1);

  const grupo = (nome: string) => page.locator(".dv-groupview").filter({ has: aba(page, nome) });
  await page.getByRole("button", { name: "Horizontal" }).click();
  await expect(page.getByRole("button", { name: "Vertical" })).toBeVisible();
  const [centro, direita] = [(await grupo("Mapa").boundingBox())!, (await grupo("Detalhe").boundingBox())!];
  expect(direita.x).toBeGreaterThan(centro.x + centro.width - 2);
  expect(await sobraLateral(page)).toBeLessThanOrEqual(0);
  // logo depois de montar a disposição, o arranjo ainda não é gravado
  await page.waitForTimeout(600);
  await grupo("Detalhe")
    .getByTitle(/^Minimizar/)
    .click();
  await expect(page.getByText("Minimizados:")).toBeVisible();
  await page.getByRole("button", { name: "Restaurar" }).click();
  await expect(page.getByText("Minimizados:")).toBeHidden();
});

test("Cruzamento no telefone, com quatro fontes: o par escolhido no mapa filtra as listas e os momentos ficam por último", async ({ page }) => {
  test.skip(!noCelular(), "a tela em coluna é a do telefone");
  await page.route("**/api/cruzamento", (r) => r.fulfill({ json: DADOS }));
  await page.goto("/cruzamento");
  await assentar(page);
  const mapa = page.getByRole("img", { name: /Mapa das fontes/ });
  await expect(mapa).toBeHidden(); // no celular fica só a lista de pares
  expect(await vazamNoMapa(mapa), "nomes que passam da caixa").toEqual([]);
  const numeros = page.locator("#s-numeros");
  await expect(numeros.locator("tbody tr")).toHaveCount(2);

  await page.getByRole("button", { name: /Celular A ↔ Celular B/ }).click();
  await expect(page.getByText(/Mostrando só o que há em comum/)).toBeVisible();
  await expect(numeros.locator("tbody tr")).toHaveCount(1);
  await page.locator("#s-grupos summary").click();
  await expect(page.locator("#s-grupos").getByText("Falta no outro, no período comum")).toBeVisible();
  await page.getByRole("button", { name: "Mostrar todas as fontes" }).click();
  await expect(numeros.locator("tbody tr")).toHaveCount(2);

  await page.locator("#s-arquivos").getByRole("button", { name: /×2/ }).click();
  await page.locator("#s-grupos").getByText("Grupo sintético").scrollIntoViewIfNeeded();
  await expect(page.locator("main section").last()).toContainText("Momentos fora do padrão");
  expect(await sobraLateral(page), "largura que sobra para fora da tela").toBeLessThanOrEqual(0);
});
