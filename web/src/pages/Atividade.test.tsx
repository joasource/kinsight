// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { Envoltorio, resposta } from "@/test/util";
import type { RegistroAtividade } from "@/api/types";
import Atividade from "./Atividade";

vi.mock("@/lib/auth", () => ({ useAuth: () => ({ podeEditar: true, admin: false, user: { nome: "teste" } }) }));
vi.mock("@/components/AudioDrawer", () => ({ default: ({ id }: { id: number }) => <div data-testid="gaveta">item {id}</div> }));

const registro = (id: number, titulo: string, produto: string, dia: string | null, extra: Partial<RegistroAtividade> = {}): RegistroAtividade => ({
  id,
  titulo,
  trecho: "resto do registro",
  tipo: "texto",
  produto,
  grupo: "pesquisa",
  url: null,
  dominio: null,
  vezes: null,
  lugar: null,
  ts_utc: dia ? `${dia}T22:00:00Z` : null,
  dia,
  hora: dia ? "19:00:00" : null,
  apagado: false,
  relevancia: null,
  relevancia_ia: null,
  marcadores: [],
  conversa_id: 3,
  ...extra,
});
const BUSCA = registro(1, "Pesquisou placa ABC1D23", "Pesquisa", "2023-11-14");
const LUGAR = registro(2, "Viu área perto da Rua A", "Maps", "2023-11-14", { grupo: "maps", lugar: { lat: -20.2254, lon: -40.2703 } });
const SEM = registro(3, "Pesquisou sem data", "Pesquisa", null);
const VISITA = registro(4, "Visitou tribunal", "Chrome", "2023-11-13", { grupo: "navegacao", url: "https://tribunal.exemplo/x", dominio: "tribunal.exemplo" });

function montar(url = "/atividade", { vazio = false } = {}) {
  const chamadas: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (u: string | URL | Request) => {
      const href = String(u);
      chamadas.push(href);
      const [caminho, qs = ""] = href.split("?");
      const p = new URLSearchParams(qs);
      if (caminho === "/api/atividade") {
        const todos = p.get("todos") === "true";
        const itens = vazio ? [] : p.get("so_lugares") ? [LUGAR] : todos ? [BUSCA, LUGAR, VISITA, SEM] : [BUSCA, LUGAR, SEM];
        return resposta({
          itens,
          total: itens.length,
          pagina: 0,
          limite: 200,
          produtos: vazio
            ? []
            : todos
              ? [
                  { produto: "Pesquisa", n: 2 },
                  { produto: "Maps", n: 1 },
                  { produto: "Chrome", n: 1 },
                ]
              : [
                  { produto: "Pesquisa", n: 2 },
                  { produto: "Maps", n: 1 },
                ],
          grupos: vazio
            ? []
            : [
                { grupo: "pesquisa", n: 2 },
                { grupo: "maps", n: 1 },
              ],
          escondidos: vazio || todos ? 0 : 1,
          marcadores: [],
        });
      }
      if (caminho === "/api/atividade/localizar")
        return p.get("item")
          ? resposta({ item: 4, produto: "Chrome", dia: "2023-11-13", todos: true })
          : resposta({ item: null, produto: "Chrome", dia: null, todos: true });
      if (caminho.startsWith("/api/audios/"))
        return resposta({
          id: Number(caminho.split("/").pop()),
          texto: "Pesquisou placa ABC1D23\nresto inteiro",
          ts_utc: "2023-11-14T22:00:00Z",
          detalhes: { atividade: { acao: "Searched for" }, origem: [{ arquivo: "zip › My Activity/Search/MyActivity.html" }] },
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
        <Atividade />
        <Rota />
      </ToastProvider>
    </Envoltorio>,
  );
  return chamadas;
}

afterEach(() => vi.unstubAllGlobals());

describe("Atividade", () => {
  it("mostra a linha do tempo por dia, o resumo por produto e o aviso do que o corte escondeu", async () => {
    montar();
    expect(await screen.findByText("Pesquisou placa ABC1D23")).toBeTruthy();
    expect(screen.getByText("ter, 14 de novembro de 2023")).toBeTruthy();
    expect(screen.getByText("Sem data")).toBeTruthy();
    expect(screen.getByTestId("atividade-contagem").textContent).toContain("3 registros");
    expect(screen.getByTestId("atividade-produtos").textContent).toContain("Pesquisa 2");
    expect(screen.getByTestId("atividade-escondidos").textContent).toContain("1 registro escondido");
    expect(screen.queryByText("Visitou tribunal")).toBeNull();
  });

  it("'Mostrar tudo' tira o corte e põe todos=1 na URL", async () => {
    const chamadas = montar();
    await screen.findByText("Pesquisou placa ABC1D23");
    fireEvent.click(screen.getByLabelText(/Mostrar tudo/));
    expect(await screen.findByText("Visitou tribunal")).toBeTruthy();
    expect(screen.getByTestId("rota").textContent).toContain("todos=1");
    expect(chamadas.some((c) => c.startsWith("/api/atividade?") && c.includes("todos=true"))).toBe(true);
    expect(screen.queryByTestId("atividade-escondidos")).toBeNull();
  });

  it("clicar num produto filtra; clicar de novo desfaz", async () => {
    const chamadas = montar();
    await screen.findByText("Pesquisou placa ABC1D23");
    fireEvent.click(screen.getByRole("button", { name: /Maps/ }));
    await waitFor(() => expect(chamadas.some((c) => c.includes("produto=Maps"))).toBe(true));
    expect(screen.getByTestId("rota").textContent).toContain("produto=Maps");
    fireEvent.click(screen.getByRole("button", { name: /Maps/ }));
    await waitFor(() => expect(screen.getByTestId("rota").textContent).not.toContain("produto="));
  });

  it("abrir um registro mostra o texto inteiro, a origem e o lugar consultado (só em texto, sem mapa nem link)", async () => {
    montar();
    fireEvent.click(await screen.findByText("Viu área perto da Rua A"));
    expect(screen.getByTestId("rota").textContent).toContain("item=2");
    const lugar = await screen.findByTestId("registro-lugar");
    expect(lugar.textContent).toContain("-20.2254, -40.2703");
    expect(lugar.textContent).toContain("https://www.google.com/maps/@-20.2254,-40.2703,17z");
    expect(lugar.textContent).toContain("não é a localização do aparelho");
    expect(lugar.querySelector("a")).toBeNull(); // nada que abra o mapa de fora
    expect(await screen.findByTestId("registro-texto")).toBeTruthy();
    expect(screen.getByText(/item #2/)).toBeTruthy();
    expect(screen.getByRole("link", { name: /Abrir na Análise/ }).getAttribute("href")).toBe("/analise?conteudo=atividade&audio=2");
    fireEvent.click(screen.getByRole("button", { name: /Informações do item/ }));
    expect((await screen.findByTestId("gaveta")).textContent).toBe("item 2");
  });

  it("o filtro de lugares consultados vai para o servidor", async () => {
    const chamadas = montar();
    await screen.findByText("Pesquisou placa ABC1D23");
    fireEvent.click(screen.getByLabelText(/Lugares consultados/));
    await waitFor(() => expect(chamadas.some((c) => c.includes("so_lugares=true"))).toBe(true));
  });

  it("link de conversa de acervo: o servidor diz o produto e se precisa mostrar tudo", async () => {
    const chamadas = montar("/atividade?conversa=9");
    await waitFor(() => expect(screen.getByTestId("rota").textContent).toContain("produto=Chrome"));
    expect(screen.getByTestId("rota").textContent).toContain("todos=1");
    expect(screen.getByTestId("rota").textContent).not.toContain("conversa=");
    expect(chamadas.some((c) => c.startsWith("/api/atividade/localizar"))).toBe(true);
  });

  it("link antigo com conversa e item: localiza pelo item (o dia dele) e não deixa o produto filtrando", async () => {
    const chamadas = montar("/atividade?conversa=9&item=4");
    await waitFor(() => expect(screen.getByTestId("rota").textContent).toContain("de=2023-11-13&ate=2023-11-13"));
    const rota = screen.getByTestId("rota").textContent ?? "";
    expect(rota).toContain("item=4");
    expect(rota).toContain("todos=1");
    expect(rota).not.toContain("produto=");
    expect(rota).not.toContain("conversa=");
    const loc = chamadas.find((c) => c.startsWith("/api/atividade/localizar"));
    expect(loc).toContain("item=4");
    expect(loc).not.toContain("conversa=");
  });

  it("caso sem atividade: estado vazio amigável", async () => {
    montar("/atividade", { vazio: true });
    expect(await screen.findByText("Este caso não tem atividade do Google")).toBeTruthy();
  });
});

describe("Atividade: registro de link além da primeira página", () => {
  /** 3 páginas de um registro cada (id 101, 102, 103); a busca devolve outros três, sem o aberto. */
  function paginado(url: string) {
    const pedidas: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (u: string | URL | Request) => {
        const [caminho, qs = ""] = String(u).split("?");
        const p = new URLSearchParams(qs);
        if (caminho === "/api/atividade") {
          const pagina = Number(p.get("pagina") ?? 0);
          const base = p.get("q") ? 201 : 101;
          pedidas.push(`${p.get("q") ?? ""}:${pagina}`);
          const itens = [registro(base + pagina, `Registro ${base + pagina}`, "Pesquisa", "2023-11-14")];
          return resposta({ itens, total: 600, pagina, limite: 200, produtos: [], grupos: [], escondidos: 0, marcadores: [] });
        }
        if (caminho.startsWith("/api/audios/")) return resposta({ id: 103, texto: "", ts_utc: null, detalhes: {} });
        return resposta({ marcadores: [], paleta: [] });
      }),
    );
    render(
      <Envoltorio url={url}>
        <ToastProvider>
          <Atividade />
        </ToastProvider>
      </Envoltorio>,
    );
    return pedidas;
  }

  it("carrega as páginas seguintes até achá-lo; a busca depois disso pede só a primeira", async () => {
    const pedidas = paginado("/atividade?produto=Pesquisa&item=103");
    expect((await screen.findAllByText("Registro 103")).length).toBeGreaterThan(0);
    fireEvent.change(screen.getByPlaceholderText(/Buscar no texto/), { target: { value: "placa" } });
    expect(await screen.findByText("Registro 201")).toBeTruthy();
    await new Promise((r) => setTimeout(r, 100));
    expect(pedidas).toEqual([":0", ":1", ":2", "placa:0"]);
  });

  it("registro aberto por clique e fora do resultado da busca não faz baixar tudo", async () => {
    const pedidas = paginado("/atividade");
    fireEvent.click(await screen.findByText("Registro 101"));
    fireEvent.change(screen.getByPlaceholderText(/Buscar no texto/), { target: { value: "placa" } });
    expect(await screen.findByText("Registro 201")).toBeTruthy();
    await new Promise((r) => setTimeout(r, 100));
    expect(pedidas).toEqual([":0", "placa:0"]);
  });
});
