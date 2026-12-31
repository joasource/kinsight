// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { Envoltorio, resposta } from "@/test/util";
import type { FotoAcervo } from "@/api/types";
import Fotos from "./Fotos";
import { montarLinhas, rotuloDoMes } from "./fotos/Grade";

vi.mock("@/lib/auth", () => ({ useAuth: () => ({ podeEditar: true, admin: false, user: { nome: "teste" } }) }));
// o virtualizador não mede nada no jsdom: todas as linhas aparecem
vi.mock("@tanstack/react-virtual", () => ({
  useVirtualizer: (o: { count: number; estimateSize: (i: number) => number }) => ({
    getVirtualItems: () => Array.from({ length: o.count }, (_, i) => ({ index: i, start: i * 40, size: o.estimateSize(i), key: i })),
    getTotalSize: () => o.count * 40,
    measure: () => undefined,
    scrollToIndex: () => undefined,
  }),
}));
vi.mock("@/components/AudioDrawer", () => ({ default: ({ id }: { id: number }) => <div data-testid="gaveta">item {id}</div> }));
// o visualizador é o da Análise (testado lá): aqui só se confere o que a página lhe entrega
vi.mock("./analise/Midia", () => ({
  MidiaAberta: ({ itens, aberta, total, acoes }: { itens: { id: number }[]; aberta: { item: number }; total: number; acoes: React.ReactNode }) => (
    <div data-testid="visualizador">
      item {aberta.item} de {total}; janela {itens.map((i) => i.id).join(",")}
      {acoes}
    </div>
  ),
}));

const foto = (id: number, nome: string, mes: string | null, extra: Partial<FotoAcervo> = {}): FotoAcervo => ({
  id,
  nome,
  tipo: "imagem",
  origem: "google_fotos",
  conta: "g@x.com",
  ts_utc: mes ? `${mes}-10T12:00:00Z` : null,
  mes,
  anexo_id: id * 10,
  live: false,
  gps: false,
  lugar_reconhecido: false,
  apagado: false,
  relevancia: null,
  relevancia_ia: null,
  marcadores: [],
  conversa_id: 4,
  ...extra,
});
const FOTOS = [
  foto(1, "gps.jpg", "2024-03", { gps: true }),
  foto(2, "ponte.heic", "2024-03", { lugar_reconhecido: true, live: true }),
  foto(3, "antiga.jpg", "2023-11", { apagado: true, origem: "fotos_icloud", conta: "a@x.com" }),
  foto(4, "sem-arquivo.jpg", null, { anexo_id: null }),
];
const FILTROS = {
  contas: [
    { id: 1, app: "fotos_icloud", origem: "Fotos do iCloud", rotulo: "Fotos do iCloud — a@x.com", n: 1 },
    { id: 2, app: "google_fotos", origem: "Google Fotos", rotulo: "Google Fotos — g@x.com", n: 3 },
  ],
  albuns: [{ nome: "Viagem", n: 2 }],
  total: 4,
  com_gps: 1,
  com_lugar: 1,
  live: 1,
  apagadas: 1,
  videos: 0,
};

function montar(url = "/fotos", { vazio = false, falha = false } = {}) {
  const chamadas: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (u: string | URL | Request) => {
      const href = String(u);
      chamadas.push(href);
      const [caminho, qs = ""] = href.split("?");
      const p = new URLSearchParams(qs);
      if (falha && caminho.startsWith("/api/fotos-acervo")) return resposta({ detail: "banco ocupado" }, 500);
      if (caminho === "/api/fotos-acervo/filtros") return resposta(vazio ? { ...FILTROS, contas: [], albuns: [], total: 0 } : FILTROS);
      if (caminho === "/api/fotos-acervo/localizar") return resposta({ item: null, origem: "fotos_icloud", conta: 1 });
      if (caminho === "/api/fontes") return resposta([]);
      if (caminho === "/api/fotos-acervo/itens")
        return resposta({ total: 1, offset: 0, itens: (p.get("ids") ?? "").split(",").map((id) => ({ id: Number(id) })) });
      if (caminho === "/api/fotos-acervo") {
        const itens = vazio ? [] : p.get("com_gps") ? [FOTOS[0]] : FOTOS;
        return resposta({
          itens,
          total: itens.length,
          pagina: 0,
          limite: 120,
          meses: vazio
            ? []
            : [
                { mes: "2024-03", n: 2 },
                { mes: "2023-11", n: 1 },
                { mes: null, n: 1 },
              ],
          marcadores: [],
        });
      }
      if (caminho === "/api/marcadores") return resposta({ marcadores: [], paleta: [] });
      return resposta({ detail: `rota não prevista no teste: ${caminho}` }, 404);
    }),
  );
  function Rota() {
    const l = useLocation();
    return <span data-testid="rota">{l.pathname + l.search}</span>;
  }
  render(
    <Envoltorio url={url}>
      <ToastProvider>
        <Fotos />
        <Rota />
      </ToastProvider>
    </Envoltorio>,
  );
  return chamadas;
}

afterEach(() => vi.unstubAllGlobals());

describe("montarLinhas", () => {
  it("agrupa por mês com a contagem do filtro todo e quebra em linhas de N células", () => {
    const l = montarLinhas(
      FOTOS,
      [
        { mes: "2024-03", n: 2 },
        { mes: "2023-11", n: 9 },
        { mes: null, n: 1 },
      ],
      1,
    );
    expect(l.map((x) => (x.tipo === "mes" ? `mes:${x.mes}:${x.n}` : `f:${x.fotos.map((f) => f.id)}`))).toEqual([
      "mes:2024-03:2",
      "f:1",
      "f:2",
      "mes:2023-11:9",
      "f:3",
      "mes:null:1",
      "f:4",
    ]);
    expect(montarLinhas(FOTOS, [], 2).filter((x) => x.tipo === "fotos")).toHaveLength(3); // 2 + 1 + 1
  });
});

describe("rotuloDoMes", () => {
  it("só a inicial em maiúscula: 'Setembro de 2025', não 'Setembro De 2025'", () => {
    expect(rotuloDoMes("2025-09")).toBe("Setembro de 2025");
    expect(rotuloDoMes(null)).toBe("Sem data");
  });
});

describe("Fotos", () => {
  it("mostra a galeria agrupada por mês, com a contagem e os selos de cada foto", async () => {
    montar();
    expect(await screen.findByLabelText("Foto gps.jpg")).toBeTruthy();
    expect(screen.getByText("Março de 2024")).toBeTruthy();
    expect(screen.getByText("Novembro de 2023")).toBeTruthy();
    expect(screen.getByText("Sem data")).toBeTruthy();
    expect(screen.getByTestId("fotos-contagem").textContent).toContain("4 fotos e vídeos");
    // GPS e lugar reconhecido são selos diferentes
    expect(within(screen.getByLabelText("Foto gps.jpg")).getByLabelText("Com GPS gravado no arquivo")).toBeTruthy();
    expect(within(screen.getByLabelText("Foto gps.jpg")).queryByLabelText(/Lugar reconhecido/)).toBeNull();
    const ponte = screen.getByLabelText("Foto ponte.heic");
    expect(within(ponte).getByLabelText(/Lugar reconhecido pelo Google na imagem \(palpite, não é GPS\)/)).toBeTruthy();
    expect(within(ponte).queryByLabelText("Com GPS gravado no arquivo")).toBeNull();
    expect(within(ponte).getByText("Live")).toBeTruthy();
    expect(within(screen.getByLabelText("Foto antiga.jpg")).getByText("apagada")).toBeTruthy();
  });

  it("abrir uma foto põe o item na URL e abre o visualizador com a janela de itens e 'Abrir na Análise'", async () => {
    montar();
    fireEvent.click(await screen.findByLabelText("Foto ponte.heic"));
    const v = await screen.findByTestId("visualizador");
    expect(screen.getByTestId("rota").textContent).toContain("item=2");
    expect(v.textContent).toContain("item 2 de 4; janela 1,2,3,4");
    expect(
      within(v)
        .getByRole("link", { name: /Abrir na Análise/ })
        .getAttribute("href"),
    ).toBe("/analise?conteudo=fotos&audio=2");
  });

  it("foto sem arquivo no caso abre a gaveta do item, não o visualizador", async () => {
    montar();
    fireEvent.click(await screen.findByLabelText("Foto sem-arquivo.jpg"));
    expect((await screen.findByTestId("gaveta")).textContent).toBe("item 4");
    expect(screen.queryByTestId("visualizador")).toBeNull();
  });

  it("os filtros vão para o servidor e as opções vêm do que o caso tem", async () => {
    const chamadas = montar();
    expect(await screen.findByLabelText("Origem")).toBeTruthy();
    expect(screen.getByLabelText("Conta")).toBeTruthy();
    expect(screen.getByLabelText("Álbum")).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox", { name: /Com GPS \(/ }));
    await waitFor(() => expect(chamadas.some((c) => c.startsWith("/api/fotos-acervo?") && c.includes("com_gps=true"))).toBe(true));
    expect(screen.getByTestId("rota").textContent).toContain("gps=1");
    fireEvent.change(screen.getByLabelText("Tipo"), { target: { value: "live" } });
    await waitFor(() => expect(chamadas.some((c) => c.includes("tipo=live"))).toBe(true));
    fireEvent.change(screen.getByLabelText("Ordem"), { target: { value: "antigas" } });
    await waitFor(() => expect(chamadas.some((c) => c.includes("ordem=antigas"))).toBe(true));
  });

  it("selecionar com Ctrl+clique mostra a contagem e não abre o visualizador", async () => {
    montar();
    fireEvent.click(await screen.findByLabelText("Foto gps.jpg"), { ctrlKey: true });
    fireEvent.click(screen.getByLabelText("Foto antiga.jpg"), { ctrlKey: true });
    expect(await screen.findByText(/2 selecionadas/)).toBeTruthy();
    expect(screen.queryByTestId("visualizador")).toBeNull();
  });

  it("link de conversa de acervo: o servidor diz a origem e a conta", async () => {
    const chamadas = montar("/fotos?conversa=9");
    await waitFor(() => expect(screen.getByTestId("rota").textContent).toContain("origem=fotos_icloud"));
    expect(screen.getByTestId("rota").textContent).toContain("conta=1");
    expect(screen.getByTestId("rota").textContent).not.toContain("conversa=");
    expect(chamadas.some((c) => c.startsWith("/api/fotos-acervo/localizar"))).toBe(true);
  });

  it("caso sem fotos: estado vazio amigável", async () => {
    montar("/fotos", { vazio: true });
    expect(await screen.findByText("Este caso não tem fotos da nuvem")).toBeTruthy();
  });
});

describe("Fotos com erro da API", () => {
  it("mostra o erro, e não que o caso não tem fotos", async () => {
    montar("/fotos", { falha: true });
    expect(await screen.findByText("banco ocupado", {}, { timeout: 5000 })).toBeTruthy();
    expect(screen.queryByText("Este caso não tem fotos da nuvem")).toBeNull();
  });
});
