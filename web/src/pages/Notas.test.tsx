// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { Envoltorio, resposta } from "@/test/util";
import Notas from "./Notas";

vi.mock("@/lib/auth", () => ({ useAuth: () => ({ podeEditar: true, admin: false, user: { nome: "teste" } }) }));
vi.mock("@/components/AudioDrawer", () => ({ default: ({ id }: { id: number }) => <div data-testid="gaveta">item {id}</div> }));

const nota = (id: number, titulo: string, extra = {}) => ({
  id,
  titulo,
  trecho: "corpo da nota",
  ts_utc: "2021-04-20T10:00:00Z",
  data_aproximada: true,
  apagada: false,
  conta_id: 1,
  conta: "a@x.com",
  n_anexos: 0,
  relevancia: null,
  relevancia_ia: null,
  marcadores: [],
  ...extra,
});
const CONTAS = [
  { id: 1, rotulo: "a@x.com", n: 2 },
  { id: 2, rotulo: "b@x.com", n: 1 },
];

function montar(url = "/notas", { vazio = false } = {}) {
  const chamadas: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (u: string | URL | Request) => {
      const href = String(u);
      chamadas.push(href);
      const [caminho, qs = ""] = href.split("?");
      const p = new URLSearchParams(qs);
      if (caminho === "/api/notas/contas") return resposta({ contas: vazio ? [] : CONTAS });
      if (caminho === "/api/notas/localizar") return resposta({ item: null, conta: 2 });
      if (caminho === "/api/notas")
        return resposta({
          itens: vazio ? [] : p.get("q") ? [nota(7, "Segredo")] : [nota(1, "Compras", { n_anexos: 1 }), nota(2, "Velha", { apagada: true })],
          total: vazio ? 0 : 2,
          pagina: 0,
          limite: 100,
          marcadores: [],
        });
      if (caminho.startsWith("/api/notas/"))
        return resposta({
          ...nota(1, "Compras"),
          texto: "Compras\nleite\n\npão",
          anexos: [{ id: 5, nome: "foto.jpg", tipo: "imagem", mime: "image/jpeg", tamanho: 10, sha256: "A".repeat(64), tem_arquivo: true }],
          origem: ["zip › Notes/AAAA-1/AAAA-1.txt"],
          sha256: null,
          aviso_data: "A nota não traz data",
        });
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
        <Notas />
        <Rota />
      </ToastProvider>
    </Envoltorio>,
  );
  return chamadas;
}

afterEach(() => vi.unstubAllGlobals());

describe("Notas", () => {
  it("lista as notas com selos e a contagem", async () => {
    montar();
    expect(await screen.findByText("Compras")).toBeTruthy();
    expect(screen.getByText("apagada")).toBeTruthy();
    expect(screen.getByTestId("notas-contagem").textContent).toContain("2 notas");
    expect(screen.getByLabelText("Conta")).toBeTruthy(); // duas contas: o filtro aparece
  });

  it("abrir uma nota põe o item na URL e mostra o texto inteiro, com quebras, o anexo e a origem", async () => {
    montar();
    fireEvent.click(await screen.findByText("Compras"));
    const texto = await screen.findByTestId("nota-texto");
    expect(texto.textContent).toBe("Compras\nleite\n\npão");
    expect(texto.className).toContain("whitespace-pre-wrap");
    expect(screen.getByTestId("rota").textContent).toContain("item=1");
    expect(screen.getByTestId("nota-imagem")).toBeTruthy();
    expect(screen.getByText("data aproximada")).toBeTruthy();
    expect(screen.getByText(/item #1/)).toBeTruthy();
    expect(screen.getByText(/Lido de: zip/)).toBeTruthy();
    expect(screen.getByRole("link", { name: /Abrir na Análise/ }).getAttribute("href")).toBe("/analise?conteudo=notas&audio=1");
    fireEvent.click(screen.getByRole("button", { name: /Informações do item/ }));
    expect((await screen.findByTestId("gaveta")).textContent).toBe("item 1");
  });

  it("a busca vai para o servidor", async () => {
    const chamadas = montar("/notas?q=segredo");
    expect(await screen.findByText("Segredo")).toBeTruthy();
    expect(chamadas.some((c) => c.startsWith("/api/notas?") && c.includes("q=segredo"))).toBe(true);
  });

  it("link de conversa de acervo: o servidor diz a conta", async () => {
    const chamadas = montar("/notas?conversa=9");
    await waitFor(() => expect(screen.getByTestId("rota").textContent).toContain("conta=2"));
    expect(screen.getByTestId("rota").textContent).not.toContain("conversa=");
    expect(chamadas.some((c) => c.startsWith("/api/notas/localizar"))).toBe(true);
  });

  it("caso sem notas: estado vazio amigável", async () => {
    montar("/notas", { vazio: true });
    expect(await screen.findByText("Este caso não tem notas")).toBeTruthy();
  });
});
