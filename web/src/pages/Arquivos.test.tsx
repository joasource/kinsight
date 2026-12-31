// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { Envoltorio, resposta } from "@/test/util";
import Arquivos from "./Arquivos";

vi.mock("@/lib/auth", () => ({ useAuth: () => ({ podeEditar: true, admin: false, user: { nome: "teste" } }) }));
// o virtualizador não mede nada no jsdom: todas as linhas aparecem
vi.mock("@tanstack/react-virtual", () => ({
  useVirtualizer: (o: { count: number }) => ({
    getVirtualItems: () => Array.from({ length: o.count }, (_, i) => ({ index: i, start: i * 40, size: 40, key: i })),
    getTotalSize: () => o.count * 40,
    measure: () => undefined,
    scrollToIndex: () => undefined,
  }),
}));
// o visualizador é o da Análise (testado lá, com o modo arquivo): aqui só se confere o que a página lhe entrega
vi.mock("./analise/Midia", () => ({
  MidiaAberta: ({
    itens,
    aberta,
    total,
    acoes,
    arquivo,
  }: {
    itens: { id: number }[];
    aberta: { item: number };
    total: number;
    acoes: React.ReactNode;
    arquivo?: boolean;
  }) => (
    <div data-testid="visualizador" data-arquivo={String(!!arquivo)}>
      item {aberta.item} de {total}; janela {itens.map((i) => i.id).join(",")}
      {acoes}
    </div>
  ),
}));

const RAIZ = { id: "google_drive:3", app: "google_drive", origem: "Google Drive", rotulo: "Google Drive — alvo@exemplo.com", n: 3, tamanho: 3000, apagados: 0 };
const arquivo = (id: number, nome: string, extra = {}) => ({
  id,
  nome,
  ext: "pdf",
  tipo: "documento",
  tamanho: 2048,
  ts_utc: "2025-03-02T10:00:00Z",
  sha256: "A".repeat(64),
  apagado: false,
  compartilhado: false,
  relevancia: null,
  relevancia_ia: null,
  marcadores: [],
  caminho: "",
  conversa_id: 9,
  ...extra,
});
const pasta = (caminho: string, itens: unknown[], pastas: unknown[] = [], extra = {}) => ({
  raiz: RAIZ.id,
  caminho,
  pastas,
  itens,
  total: itens.length,
  pagina: 0,
  limite: 100,
  busca: false,
  marcadores: [],
  ...extra,
});

/** O servidor falso: responde por rota e, em /arquivos/pasta, pela pasta pedida; guarda as chamadas. */
function montar(url = "/arquivos") {
  const chamadas: string[] = [];
  const f = vi.fn(async (u: string | URL | Request) => {
    const href = String(u);
    chamadas.push(href);
    const [caminho, qs = ""] = href.split("?");
    const p = new URLSearchParams(qs);
    if (caminho === "/api/arquivos/raizes") return resposta({ raizes: [RAIZ] });
    if (caminho === "/api/arquivos/localizar" && p.get("item") === "999") return resposta({ detail: "Arquivo não encontrado." }, 404);
    if (caminho === "/api/arquivos/localizar") return resposta({ raiz: RAIZ.id, caminho: "Obra", item: p.get("item") ? Number(p.get("item")) : null });
    if (caminho === "/api/arquivos/pasta") {
      const c = p.get("caminho") ?? "";
      if (p.get("q")) return resposta(pasta("", [arquivo(7, "planta.pdf", { caminho: "Obra/Fotos" })], [], { busca: true }));
      if (c === "Obra") return resposta(pasta("Obra", [arquivo(5, "contrato.pdf", { apagado: true, compartilhado: true, caminho: "Obra" })]));
      return resposta(pasta("", [arquivo(1, "leiame.pdf")], [{ nome: "Obra", caminho: "Obra", n: 2, tamanho: 4096 }]));
    }
    if (caminho === "/api/arquivos/itens") return resposta({ total: 1, offset: 0, itens: (p.get("ids") ?? "").split(",").map((id) => ({ id: Number(id) })) });
    if (caminho === "/api/marcadores") return resposta({ marcadores: [], paleta: [] });
    return resposta({ detail: `rota não prevista no teste: ${caminho}` }, 404);
  });
  vi.stubGlobal("fetch", f);
  function Rota() {
    const l = useLocation();
    return <span data-testid="rota">{l.pathname + l.search}</span>;
  }
  render(
    <Envoltorio url={url}>
      <ToastProvider>
        <Arquivos />
        <Rota />
      </ToastProvider>
    </Envoltorio>,
  );
  return chamadas;
}

afterEach(() => vi.unstubAllGlobals());

describe("Arquivos", () => {
  it("abre na primeira raiz e lista subpastas e arquivos da raiz", async () => {
    montar();
    expect(await screen.findByText("leiame.pdf")).toBeTruthy();
    expect(screen.getByTestId("rota").textContent).toContain("raiz=google_drive%3A3");
    expect(screen.getByTestId("arquivos-contagem").textContent).toContain("1 arquivo");
    expect(document.querySelector('[role="option"][data-pasta="Obra"]')).toBeTruthy(); // a subpasta é uma linha da lista
  });

  it("clicar numa pasta empilha a URL com o caminho e mostra os arquivos dela, com selos", async () => {
    const chamadas = montar("/arquivos?raiz=google_drive%3A3");
    await screen.findByText("leiame.pdf");
    fireEvent.click(document.querySelector('[role="option"][data-pasta="Obra"]')!);
    expect(await screen.findByText("contrato.pdf")).toBeTruthy();
    expect(screen.getByTestId("rota").textContent).toContain("caminho=Obra");
    expect(screen.getByText("apagado")).toBeTruthy();
    expect(screen.getByText("compartilhado")).toBeTruthy();
    expect(chamadas.some((c) => c.startsWith("/api/arquivos/pasta") && c.includes("caminho=Obra"))).toBe(true);
    expect(screen.getByTestId("arquivos-trilha").textContent).toContain("Obra");
  });

  it("clicar num arquivo põe o item na URL e abre o visualizador da Análise (modo arquivo), não o painel de mensagem", async () => {
    const chamadas = montar("/arquivos?raiz=google_drive%3A3");
    fireEvent.click(await screen.findByText("leiame.pdf"));
    const v = await screen.findByTestId("visualizador");
    expect(v.textContent).toContain("item 1 de 1; janela 1");
    expect(v.getAttribute("data-arquivo")).toBe("true");
    expect(screen.getByTestId("rota").textContent).toContain("item=1");
    expect(
      within(v)
        .getByRole("link", { name: /Abrir na Análise/ })
        .getAttribute("href"),
    ).toBe("/analise?conteudo=arquivos&audio=1");
    expect(chamadas.some((c) => c.startsWith("/api/arquivos/itens") && c.includes("ids=1"))).toBe(true);
    expect(chamadas.some((c) => c.startsWith("/api/audios/1"))).toBe(false); // sem o painel de mensagem/áudio
  });

  it("a busca vai para o servidor e mostra o caminho de cada acerto", async () => {
    const chamadas = montar("/arquivos?raiz=google_drive%3A3&q=planta");
    expect(await screen.findByText("planta.pdf")).toBeTruthy();
    expect(screen.getByText(/Obra\/Fotos/)).toBeTruthy();
    expect(chamadas.some((c) => c.includes("q=planta"))).toBe(true);
  });

  it("link de conversa de acervo: o servidor diz a raiz, a pasta e o item", async () => {
    const chamadas = montar("/arquivos?conversa=9&item=5");
    await waitFor(() => expect(screen.getByTestId("rota").textContent).toContain("caminho=Obra"));
    expect(screen.getByTestId("rota").textContent).toContain("raiz=google_drive%3A3");
    expect(screen.getByTestId("rota").textContent).not.toContain("conversa=");
    expect(chamadas.some((c) => c.startsWith("/api/arquivos/localizar"))).toBe(true);
    expect((await screen.findByTestId("visualizador")).textContent).toContain("item 5 de 1");
  });
});

describe("Arquivos com link para item que não existe", () => {
  it("diz que não achou, e não que a pasta está vazia", async () => {
    montar("/arquivos?item=999");
    expect(await screen.findByText("Arquivo não encontrado")).toBeTruthy();
    expect(screen.queryByText("Pasta vazia")).toBeNull();
  });
});
