// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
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
vi.mock("@/components/AudioDrawer", () => ({ default: ({ id }: { id: number }) => <div data-testid="gaveta">item {id}</div> }));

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
    if (caminho === "/api/arquivos/localizar") return resposta({ raiz: RAIZ.id, caminho: "Obra", item: p.get("item") ? Number(p.get("item")) : null });
    if (caminho === "/api/arquivos/pasta") {
      const c = p.get("caminho") ?? "";
      if (p.get("q")) return resposta(pasta("", [arquivo(7, "planta.pdf", { caminho: "Obra/Fotos" })], [], { busca: true }));
      if (c === "Obra") return resposta(pasta("Obra", [arquivo(5, "contrato.pdf", { apagado: true, compartilhado: true, caminho: "Obra" })]));
      return resposta(pasta("", [arquivo(1, "leiame.pdf")], [{ nome: "Obra", caminho: "Obra", n: 2, tamanho: 4096 }]));
    }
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

  it("clicar num arquivo põe o item na URL e abre o visualizador", async () => {
    montar("/arquivos?raiz=google_drive%3A3");
    fireEvent.click(await screen.findByText("leiame.pdf"));
    expect((await screen.findByTestId("gaveta")).textContent).toBe("item 1");
    expect(screen.getByTestId("rota").textContent).toContain("item=1");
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
    expect((await screen.findByTestId("gaveta")).textContent).toBe("item 5");
  });
});
