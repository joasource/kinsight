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

test("Cruzamento com quatro fontes: o par escolhido no mapa filtra as listas e os momentos ficam por último", async ({ page }, info) => {
  await page.route("**/api/cruzamento", (r) => r.fulfill({ json: DADOS }));
  await page.goto("/cruzamento");
  await assentar(page);
  const mapa = page.getByRole("img", { name: /Mapa das fontes/ });
  await expect(mapa).toBeVisible({ visible: info.project.name === "pc" }); // no celular fica só a lista de pares
  const vazam = await mapa.locator("g:has(title)").evaluateAll((gs) =>
    gs
      .filter((g) => {
        const [caixa, texto] = [g.querySelector("rect")!.getBoundingClientRect(), g.querySelector("text")!.getBoundingClientRect()];
        return texto.left < caixa.left || texto.right > caixa.right;
      })
      .map((g) => g.textContent),
  );
  expect(vazam, "nomes que passam da caixa").toEqual([]);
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
  const sobra = await page.evaluate(() =>
    [document.documentElement, ...document.querySelectorAll(".overflow-y-auto")].map((e) => e.scrollWidth - e.clientWidth).reduce((a, b) => Math.max(a, b), 0),
  );
  expect(sobra, "largura que sobra para fora da tela").toBeLessThanOrEqual(0);
});
