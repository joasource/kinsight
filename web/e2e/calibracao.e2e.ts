import { assentar, expect, test } from "./apoio";

const AMOSTRA_MOCK = {
  id: 99,
  criada_em: "2024-05-02T10:00:00Z",
  criada_por: "admin",
  semente: 42,
  estado: "aberta",
  itens: 10,
  rotulados: 0,
  incertos: 0,
  parametros: {
    n: 10,
    max_por_conversa: 8,
    fracao_teste: 0.3,
    populacao: { "0": 10, "1": 10, "2": 10, "3": 10 },
    por_faixa: { "0": 3, "1": 3, "2": 2, "3": 2 },
  },
};

function montarItem(conversaId: number, audioId: number) {
  return {
    amostra_id: 99,
    ordem: 1,
    total: 10,
    rotulados: 0,
    rotulo: { relevancia: null, incerto: false, nota: null },
    conversa: {
      id: conversaId,
      app: "whatsapp",
      conversa_rotulo: "Grupo Teste E2E",
      conversa_nome: null,
      conversa_telefone: null,
      conversa_tipo: "grupo",
      jid: "123@g.us",
    },
    antes: [
      {
        id: audioId - 1,
        tipo: "texto",
        ts: "2024-05-01 09:50:00",
        duracao: null,
        de: "Fulano",
        de_titular: false,
        encaminhada: false,
        apagada: true,
        status_msg: null,
        ligacao: null,
        resposta_id: null,
        citado: null,
        texto: "mensagem anterior de contexto",
        partes: [
          { rotulo: "legenda", texto: "mensagem anterior de contexto" },
          { rotulo: "texto na imagem (OCR)", texto: "TEXTO OCR OCULTO" },
        ],
        descricao: "",
        duvidosa: false,
        tem_arquivo: false,
        anexos: [],
      },
    ],
    item: {
      id: audioId,
      tipo: "texto",
      ts: "2024-05-02 10:00:00",
      duracao: null,
      de: "Titular",
      de_titular: true,
      encaminhada: false,
      apagada: false,
      status_msg: null,
      ligacao: null,
      resposta_id: audioId - 1,
      citado: { id: audioId - 1, tipo: "texto", de: "Fulano", texto: "mensagem anterior de contexto" },
      texto: "item principal a rotular",
      partes: [{ rotulo: null, texto: "item principal a rotular" }],
      descricao: "",
      duvidosa: false,
      tem_arquivo: false,
      anexos: [],
    },
    depois: [
      {
        id: audioId + 1,
        tipo: "ligacao",
        ts: "2024-05-02 10:05:00",
        duracao: null,
        de: "Fulano",
        de_titular: false,
        encaminhada: false,
        apagada: false,
        status_msg: null,
        ligacao: { direcao: "Incoming", situacao: "Missed", duracao: "00:00:00" },
        resposta_id: null,
        citado: null,
        texto: "",
        partes: [],
        descricao: "",
        duvidosa: false,
        tem_arquivo: false,
        anexos: [],
      },
    ],
    tem_mais_antes: true,
    tem_mais_depois: true,
  };
}

test("calibracao: rotulagem em baloes, expansao e links para Conversa e Leitor em modo cega", async ({ page, context }) => {
  await page.goto("/calibracao");
  await assentar(page);
  await expect(page.getByRole("heading", { name: "Calibração da IA" })).toBeVisible();

  // Descobre uma conversa e um item reais do caso sintético para que os links abram de verdade.
  const caso = "caso-e2e";
  const headers = { "X-Kinsight": "1", "X-Kinsight-Caso": caso };
  const convRes = await page.request.get("/api/conversas", { headers });
  const convJson = await convRes.json();
  const lista = Array.isArray(convJson) ? convJson : (convJson.itens ?? []);
  const conversaId: number = lista[0]?.id ?? 1;
  const detRes = await page.request.get(`/api/conversas/${conversaId}?limite=1`, { headers });
  const detJson = await detRes.json();
  const audioId: number = detJson.itens?.[0]?.id ?? 1;

  const itemMock = montarItem(conversaId, audioId);

  await page.route("**/api/calibracao/amostras", (r) => r.fulfill({ json: [AMOSTRA_MOCK] }));
  await page.route("**/api/calibracao/amostras/99/relatorio", (r) =>
    r.fulfill({
      json: {
        amostra: AMOSTRA_MOCK,
        itens: 10,
        rotulados: 0,
        incertos: 0,
        pendentes: 10,
        reanalisados: 0,
        partes: {
          todas: {
            n: 0,
            matriz: [
              [0, 0, 0, 0],
              [0, 0, 0, 0],
              [0, 0, 0, 0],
              [0, 0, 0, 0],
            ],
            exata: null,
            perto: null,
            relevantes_analista: 0,
            relevantes_ia: 0,
            perdidos: 0,
            perdidos_graves: 0,
            falsos_alarmes: 0,
            sensibilidade: null,
            precisao: null,
            exagero_3: 0,
            ia_3: 0,
          },
          ajuste: {
            n: 0,
            matriz: [
              [0, 0, 0, 0],
              [0, 0, 0, 0],
              [0, 0, 0, 0],
              [0, 0, 0, 0],
            ],
            exata: null,
            perto: null,
            relevantes_analista: 0,
            relevantes_ia: 0,
            perdidos: 0,
            perdidos_graves: 0,
            falsos_alarmes: 0,
            sensibilidade: null,
            precisao: null,
            exagero_3: 0,
            ia_3: 0,
          },
          teste: {
            n: 0,
            matriz: [
              [0, 0, 0, 0],
              [0, 0, 0, 0],
              [0, 0, 0, 0],
              [0, 0, 0, 0],
            ],
            exata: null,
            perto: null,
            relevantes_analista: 0,
            relevantes_ia: 0,
            perdidos: 0,
            perdidos_graves: 0,
            falsos_alarmes: 0,
            sensibilidade: null,
            precisao: null,
            exagero_3: 0,
            ia_3: 0,
          },
        },
        estimativa: {
          faixas: {},
          completa: false,
          perdidos: 0,
          perdidos_intervalo: [0, 0],
          relevantes: 0,
          sensibilidade: null,
          precisao: null,
        },
        divergentes: 0,
        erros: [],
      },
    }),
  );
  await page.route("**/api/calibracao/amostras/99/item*", (r) => r.fulfill({ json: itemMock }));
  await page.route(`**/api/calibracao/itens/${audioId}/vizinhos*`, (r) =>
    r.fulfill({
      json: {
        antes: [
          {
            ...itemMock.antes[0],
            id: audioId - 2,
            texto: "mensagem mais antiga carregada",
            partes: [{ rotulo: null, texto: "mensagem mais antiga carregada" }],
            apagada: false,
          },
          ...itemMock.antes,
        ],
        depois: itemMock.depois,
        tem_mais_antes: false,
        tem_mais_depois: false,
      },
    }),
  );

  await page.reload();
  await assentar(page);
  await page.getByRole("button", { name: /Começar a rotular/i }).click();
  await assentar(page);

  await expect(page.getByText("Item a rotular")).toBeVisible();
  await expect(page.getByText("item principal a rotular")).toBeVisible();
  await expect(page.getByText(/quarta-feira, 01\/05\/2024/)).toBeVisible();
  await expect(page.getByText(/quinta-feira, 02\/05\/2024/)).toBeVisible();
  await expect(page.getByText(/Ligação recebida \(perdida\)/)).toBeVisible();

  // Texto extraído começa recolhido nos vizinhos e abre ao clicar.
  await expect(page.getByText("TEXTO OCR OCULTO")).toHaveCount(0);
  await page.getByRole("button", { name: "Ver texto extraído" }).click();
  await expect(page.getByText("TEXTO OCR OCULTO")).toBeVisible();

  // Expansão incremental de contexto.
  await page.getByRole("button", { name: /Carregar mensagens anteriores/i }).click();
  await expect(page.getByText("mensagem mais antiga carregada")).toBeVisible();

  // Links para Conversa e Leitor em nova aba (dentro da tela cheia de Rotulagem).
  const tela = page.locator("div.fixed.inset-0");
  const linkConversa = tela.getByRole("link", { name: /^Conversa$/i });
  await expect(linkConversa).toHaveAttribute("target", "_blank");
  await expect(linkConversa).toHaveAttribute("href", `/conversas/${conversaId}?audio=${audioId}`);

  const linkLeitor = tela.getByRole("link", { name: /^Leitor$/i });
  await expect(linkLeitor).toHaveAttribute("target", "_blank");
  const hrefLeitor = await linkLeitor.getAttribute("href");
  expect(hrefLeitor).toContain(`/leitor/${conversaId}?`);
  expect(hrefLeitor).toContain(`item=${audioId}`);
  expect(hrefLeitor).toContain("cega=1");

  // Abre o Leitor em modo às cegas de verdade.
  const abaLeitorProm = context.waitForEvent("page");
  await linkLeitor.click();
  const abaLeitor = await abaLeitorProm;
  await abaLeitor.waitForLoadState("networkidle");
  expect(abaLeitor.url()).toContain("cega=1");
  await expect(abaLeitor.locator(".info, aside.info")).toBeHidden();
  await abaLeitor.close();

  await tela.getByRole("button", { name: "Sair" }).click();
  await assentar(page);
});
