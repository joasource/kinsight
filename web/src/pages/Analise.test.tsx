// @vitest-environment jsdom
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useLocation } from "react-router-dom";
import { ToastProvider } from "@/components/ui";
import { _zerar } from "@/lib/atalhos";
import { CasoProvider } from "@/lib/caso";
import { Envoltorio, resposta } from "@/test/util";
import Analise from "./Analise";
import { detalhe, item, pagina } from "./analise/fixtures";

// Comportamento da mesa da Análise (seleção, Ir para item, tela cheia, menus, teclas). O dockview e o virtualizador
// não medem nada no jsdom, então os dois são trocados por versões simples; a montagem real do dockview fica com a
// conferência no navegador.
const gancho = vi.hoisted(() => ({ podeEditar: true, indices: null as number[] | null, aplicar: vi.fn(), ia: false }));
vi.mock("@/lib/auth", () => ({ useAuth: () => ({ podeEditar: gancho.podeEditar, admin: false, user: { nome: "teste" } }) }));
vi.mock("@tanstack/react-virtual", () => ({
  useVirtualizer: (o: { count: number }) => ({
    getVirtualItems: () => (gancho.indices ?? Array.from({ length: o.count }, (_, i) => i)).map((i) => ({ index: i, start: i * 28, size: 28, key: i })),
    getTotalSize: () => o.count * 28,
    scrollToIndex: () => undefined,
  }),
}));
// Barra de busca e filtros têm testes próprios; aqui só atrapalham (cada uma pede dezenas de dados do servidor).
// A barra de busca vira um botão "ir" (Ir para o item #999, pelo caminho real do useIrParaItem) e o combo de filtros,
// um botão "filtrar" (muda um filtro da URL).
vi.mock("@/components/FilterBar", () => ({
  default: ({ irParaItem }: { irParaItem: (a: { tipo: "item"; id: number }) => void }) => (
    <button onClick={() => irParaItem({ tipo: "item", id: 999 })}>ir</button>
  ),
}));
vi.mock("@/components/ComboFiltro", () => ({
  ComboFiltro: ({ set }: { set: (p: Record<string, string>) => void }) => <button onClick={() => set({ itens: "texto" })}>filtrar</button>,
}));
vi.mock("@/components/Marcadores", async (orig) => ({
  ...(await orig<typeof import("@/components/Marcadores")>()),
  useAplicarMarcadores: () => ({ aplicar: gancho.aplicar, pendente: false }),
}));
// Menu e mídia aberta têm testes próprios: aqui só interessa o que a página entrega a eles.
vi.mock("./analise/MenuItem", async (orig) => ({
  ...(await orig<typeof import("./analise/MenuItem")>()),
  MenuItem: ({
    alvo,
    onAbrir,
    onIrItem,
    onFechar,
  }: {
    alvo: { item: { id: number }; ids: number[]; rel?: { lista: unknown[] } };
    onAbrir: (id: number) => void;
    onIrItem: (id: number) => void;
    onFechar: () => void;
  }) => (
    <div data-testid="menu" data-ids={alvo.ids.join(",")} data-rel={alvo.rel?.lista.length ?? ""}>
      <button onClick={() => onAbrir(alvo.item.id)}>abrir-midia</button>
      <button onClick={() => onIrItem(alvo.item.id)}>ir-item</button>
      <button onClick={onFechar}>fechar-menu</button>
    </div>
  ),
}));
vi.mock("./analise/Midia", async (orig) => ({
  ...(await orig<typeof import("./analise/Midia")>()),
  MidiaAberta: ({
    itens,
    aberta,
    total,
    onMais,
    onTrocar,
    onClose,
  }: {
    itens: { id: number }[];
    aberta: { item: number };
    total: number;
    onMais: () => void;
    onTrocar: (a: { item: number; k: number }) => void;
    onClose: () => void;
  }) => {
    const i = itens.findIndex((x) => x.id === aberta.item);
    return (
      <div data-testid="aberta" data-aberto={aberta.item} data-n={itens.length} data-total={total}>
        <button onClick={onMais}>mais</button>
        <button onClick={() => onTrocar({ item: itens[i + 1].id, k: 0 })}>proxima</button>
        <button onClick={() => onTrocar({ item: itens[i - 1].id, k: 0 })}>anterior</button>
        <button onClick={onClose}>fechar</button>
      </div>
    );
  },
}));
vi.mock("./analise/Doca", () => ({
  alternarMaximizado: () => undefined,
  useEstadoMesa: () => ({
    api: null,
    visiveis: new Set(["tabela", "rel.contexto", ...(gancho.ia ? ["ia"] : [])]),
    minimizados: [],
    mostrar: () => undefined,
    restaurar: () => null,
    desfazer: () => undefined,
    aoPronto: () => undefined,
  }),
  Mesa: ({ conteudo }: { conteudo: { conteudo: (id: string) => React.ReactNode } }) => (
    <>
      {conteudo.conteudo("tabela")}
      {conteudo.conteudo("rel.contexto")}
      {gancho.ia && conteudo.conteudo("ia")}
    </>
  ),
  Minimizados: () => null,
}));

type Chamada = { caminho: string; query: URLSearchParams; metodo: string };
let chamadas: Chamada[] = [];
let local = "";

/** Fetch por rota: o valor pode ser uma função da query (para responder por página). Rota não prevista = 404. */
function rotear(rotas: Record<string, unknown | ((q: URLSearchParams) => unknown)>) {
  chamadas = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string | URL | Request, init?: RequestInit) => {
      const [caminho, qs = ""] = String(url).split("?");
      const query = new URLSearchParams(qs);
      chamadas.push({ caminho, query, metodo: init?.method ?? "GET" });
      if (!(caminho in rotas)) return resposta({ detail: `rota não prevista no teste: ${caminho}` }, 404);
      const r = rotas[caminho];
      return resposta(typeof r === "function" ? r(query) : r);
    }),
  );
}
const pedidas = (caminho: string) => chamadas.filter((c) => c.caminho === caminho);

function Local() {
  const l = useLocation();
  local = l.search;
  return null;
}
const montar = (url = "/analise") =>
  render(
    <Envoltorio url={url}>
      <CasoProvider>
        <ToastProvider>
          <Local />
          <Analise />
        </ToastProvider>
      </CasoProvider>
    </Envoltorio>,
  );
const parametro = (k: string) => new URLSearchParams(local).get(k);
const linha = (id: number) => document.querySelector<HTMLElement>(`[data-item="${id}"]`)!;
const caixa = (id: number) => screen.getByLabelText(`Selecionar item ${id}`) as HTMLInputElement;

const FOTO = [{ id: 9, tipo: "imagem", mime: "image/jpeg", nome: "a.jpg", tem_arquivo: true }] as never;
const ITENS = [101, 102, 103, 104, 105].map((id) => item(id, { anexos: FOTO }));
const DETALHES = Object.fromEntries(ITENS.map((a) => [`/api/audios/${a.id}`, detalhe(a.id)]));
const ROTAS_BASE = {
  ...DETALHES,
  "/api/casos": [{ slug: "teste", nome: "Teste", arquivado: false, acesso: "escrita", config: { timezone: "America/Sao_Paulo" } }],
  "/api/instancia/fuso": { fuso: "America/Sao_Paulo" },
  "/api/auth/me": { id: 1, nome: "teste", papel: "usuario" },
  "/api/meta": { total: 5, tipos_item: { texto: 5 }, tipos_conversa: {}, status: {}, voz_remetente: {}, tags: [], fontes: [] },
  "/api/audios/na-imagem": { categorias: [] },
  "/api/fontes": [],
  "/api/marcadores": { marcadores: [], paleta: [] },
  "/api/caso": { config: { categorias: [] } },
  "/api/audios": pagina(ITENS),
  "/api/audios/facetas": { campos: {}, sem_busca: false },
};

beforeEach(() => {
  localStorage.clear();
  gancho.podeEditar = true;
  gancho.indices = null;
  gancho.ia = false;
  gancho.aplicar.mockClear();
});
afterEach(() => {
  _zerar();
  vi.unstubAllGlobals();
});

describe("Análise: seleção", () => {
  it("clique destaca (?audio=) e não marca; Ctrl+clique marca sem mexer no destaque", async () => {
    rotear(ROTAS_BASE);
    montar();
    await screen.findByLabelText("Selecionar item 101");

    fireEvent.click(linha(101));
    await waitFor(() => expect(parametro("audio")).toBe("101"));
    expect(caixa(101).checked).toBe(false);

    fireEvent.click(linha(103), { ctrlKey: true });
    expect(caixa(103).checked).toBe(true);
    expect(parametro("audio")).toBe("101");

    fireEvent.click(linha(103), { ctrlKey: true });
    expect(caixa(103).checked).toBe(false);
  });
});

describe("Análise: largura das colunas", () => {
  // O jsdom não tem PointerEvent (o fireEvent.pointer* perderia o clientX): um MouseEvent com o nome do evento serve.
  const ponteiro = (el: Element, tipo: string, clientX: number) => fireEvent(el, new MouseEvent(tipo, { bubbles: true, clientX }));
  const grade = () => linha(101).style.gridTemplateColumns;

  it("arrastar a borda do cabeçalho muda a coluna sem ordenar; duplo clique volta ao padrão", async () => {
    rotear(ROTAS_BASE);
    montar();
    await screen.findByLabelText("Selecionar item 101");
    const alca = screen.getByRole("separator", { name: "Largura da coluna conversa" });
    alca.parentElement!.getBoundingClientRect = () => ({ width: 200 }) as DOMRect;
    const antes = grade();
    const ordemAntes = parametro("ordem");

    ponteiro(alca, "pointerdown", 500);
    ponteiro(alca, "pointerup", 500);
    expect(grade()).toBe(antes); // clique sem arrastar não fixa a largura

    ponteiro(alca, "pointerdown", 500);
    ponteiro(alca, "pointermove", 650);
    ponteiro(alca, "pointerup", 650);
    fireEvent.click(alca);
    expect(grade()).toContain("350px");
    expect(parametro("ordem")).toBe(ordemAntes);

    fireEvent.doubleClick(alca);
    expect(grade()).toBe(antes);
  });
});

/** Espera a tabela e os dados de que as teclas dependem (marcadores) chegarem. */
async function pronto() {
  await screen.findByLabelText("Selecionar item 101");
  await waitFor(() => expect(pedidas("/api/marcadores").length).toBeGreaterThan(0));
  await act(async () => undefined);
}

describe("Análise: seleção por intervalo e por tudo", () => {
  it("Shift+clique com as linhas carregadas marca o intervalo sem ir ao servidor", async () => {
    rotear(ROTAS_BASE);
    montar();
    await pronto();
    fireEvent.click(linha(101), { ctrlKey: true });
    fireEvent.click(linha(104), { shiftKey: true });
    expect([101, 102, 103, 104, 105].map((id) => caixa(id).checked)).toEqual([true, true, true, true, false]);
    expect(pedidas("/api/audios/ids")).toHaveLength(0);
  });

  it("Shift+clique com buraco no meio pede os números ao servidor e marca a fatia certa", async () => {
    // posições 0–2 e 200 carregadas; 3–199 ficam sem linha
    gancho.indices = [0, 1, 2, 200];
    const ids = Array.from({ length: 600 }, (_, k) => 1000 + k);
    [101, 102, 103].forEach((id, k) => (ids[k] = id));
    ids[200] = 301;
    rotear({
      ...ROTAS_BASE,
      "/api/audios": (q: URLSearchParams) => (q.get("offset") === "200" ? pagina([item(301)], 600, 200) : pagina(ITENS.slice(0, 3), 600, 0)),
      "/api/audios/ids": { ids },
    });
    montar();
    await screen.findByLabelText("Selecionar item 301");
    fireEvent.click(linha(101), { ctrlKey: true });
    fireEvent.click(linha(301), { shiftKey: true });
    await waitFor(() => expect(caixa(301).checked).toBe(true));
    expect(caixa(102).checked).toBe(true);
    expect(pedidas("/api/audios/ids")).toHaveLength(1);
    // só 201 números foram marcados: o 1000+k do meio não aparece em linha nenhuma, mas o botão conta os marcados
    expect(screen.getByText(/201 selecionados/)).toBeInTheDocument();
  });

  it("a âncora do Shift é o último clicado ou aquele em que se abriu o menu", async () => {
    rotear(ROTAS_BASE);
    montar();
    await pronto();
    fireEvent.click(linha(102));
    fireEvent.click(linha(104), { shiftKey: true });
    expect([101, 102, 103, 104, 105].map((id) => caixa(id).checked)).toEqual([false, true, true, true, false]);
    fireEvent.click(linha(104), { ctrlKey: true });
    fireEvent.click(linha(103), { ctrlKey: true });
    fireEvent.click(linha(102), { ctrlKey: true });
    fireEvent.contextMenu(linha(105));
    fireEvent.click(linha(103), { shiftKey: true });
    expect([103, 104, 105].map((id) => caixa(id).checked)).toEqual([true, true, true]);
  });

  it("busca por significado: Shift+clique marca só as carregadas e nunca chama /audios/ids", async () => {
    gancho.indices = [0, 1, 2, 200];
    rotear({
      ...ROTAS_BASE,
      "/api/audios": (q: URLSearchParams) => (q.get("offset") === "200" ? pagina([item(301)], 600, 200) : pagina(ITENS.slice(0, 3), 600, 0)),
      "/api/audios/ids": { ids: [] },
    });
    montar("/analise?q=dinheiro&modo=semantica");
    await screen.findByLabelText("Selecionar item 301");
    fireEvent.click(linha(101), { ctrlKey: true });
    fireEvent.click(linha(301), { shiftKey: true });
    expect([101, 102, 103, 301].map((id) => caixa(id).checked)).toEqual([true, true, true, true]);
    expect(pedidas("/api/audios/ids")).toHaveLength(0);
  });

  it("mudar filtro limpa os marcados; destacar um item não limpa", async () => {
    rotear(ROTAS_BASE);
    montar();
    await pronto();
    fireEvent.click(linha(103), { ctrlKey: true });
    fireEvent.click(linha(104));
    await waitFor(() => expect(parametro("audio")).toBe("104"));
    expect(caixa(103).checked).toBe(true);
    fireEvent.click(screen.getByText("filtrar"));
    await waitFor(() => expect(parametro("itens")).toBe("texto"));
    await waitFor(() => expect(caixa(103).checked).toBe(false));
  });

  it("Ctrl+A e Selecionar todos: quem edita busca /audios/ids; leitura marca só os carregados", async () => {
    rotear({ ...ROTAS_BASE, "/api/audios/ids": { ids: [101, 102, 103, 104, 105, 106] } });
    montar();
    await pronto();
    fireEvent.keyDown(document.body, { key: "a", ctrlKey: true });
    await waitFor(() => expect(pedidas("/api/audios/ids")).toHaveLength(1));
    await waitFor(() => expect(caixa(105).checked).toBe(true));
  });

  it("sem permissão de escrita, Ctrl+A marca as carregadas e não pede ao servidor", async () => {
    gancho.podeEditar = false;
    rotear({ ...ROTAS_BASE, "/api/audios/ids": { ids: [] } });
    montar();
    await pronto();
    fireEvent.keyDown(document.body, { key: "a", ctrlKey: true });
    await waitFor(() => expect(caixa(105).checked).toBe(true));
    expect(pedidas("/api/audios/ids")).toHaveLength(0);
  });

  it("busca por significado: Ctrl+A marca só as carregadas mesmo com permissão", async () => {
    rotear({ ...ROTAS_BASE, "/api/audios/ids": { ids: [] } });
    montar("/analise?q=dinheiro&modo=semantica");
    await pronto();
    fireEvent.keyDown(document.body, { key: "a", ctrlKey: true });
    await waitFor(() => expect(caixa(105).checked).toBe(true));
    expect(pedidas("/api/audios/ids")).toHaveLength(0);
  });
});

describe("Análise: Ir para item", () => {
  it("fora do resultado: avisa e Tirar filtros e ir remove os filtros mantendo ordem e destaque", async () => {
    rotear({ ...ROTAS_BASE, "/api/audios/999": detalhe(999), "/api/audios/posicao": { posicao: null } });
    montar("/analise?itens=texto&ordem=ts");
    await pronto();
    fireEvent.click(screen.getByText("ir"));
    const botao = await screen.findByText("Tirar filtros e ir");
    expect(screen.getByText(/O item #999 não está no resultado/)).toBeInTheDocument();
    fireEvent.click(botao);
    await waitFor(() => expect(parametro("audio")).toBe("999"));
    expect(parametro("itens")).toBeNull();
    expect(parametro("ordem")).toBe("ts");
  });

  it("busca por significado: avisa que o item não está entre os carregados", async () => {
    rotear({ ...ROTAS_BASE, "/api/audios/999": detalhe(999) });
    montar("/analise?q=dinheiro&modo=semantica");
    await pronto();
    fireEvent.click(screen.getByText("ir"));
    expect(await screen.findByText(/não está entre os resultados carregados da busca por significado/)).toBeInTheDocument();
    expect(pedidas("/api/audios/posicao")).toHaveLength(0);
  });

  it("dentro do resultado, mas longe: pede a página da posição e destaca a linha, sem avisar", async () => {
    gancho.indices = [0, 1, 2]; // só a posição dada pelo servidor pode trazer a página do item
    rotear({
      ...ROTAS_BASE,
      "/api/audios": (q: URLSearchParams) => (q.get("offset") === "200" ? pagina([item(999)], 300, 200) : pagina(ITENS, 300, 0)),
      "/api/audios/999": detalhe(999),
      "/api/audios/posicao": { posicao: 200 },
    });
    montar();
    await pronto();
    fireEvent.click(screen.getByText("ir"));
    await waitFor(() => expect(pedidas("/api/audios").some((c) => c.query.get("offset") === "200")).toBe(true));
    expect(parametro("audio")).toBe("999");
    expect(pedidas("/api/audios/posicao")).toHaveLength(1);
    expect(screen.queryByText("Tirar filtros e ir")).toBeNull();
  });
});

describe("Análise: Ir para o item de um relacionamento", () => {
  it("tira os filtros, mantém a ordem e destaca o item do relacionamento (não o antigo)", async () => {
    rotear({ ...ROTAS_BASE, "/api/audios/102": detalhe(102, { contexto_antes: [item(201)] }) });
    montar("/analise?audio=102&itens=texto&ordem=ts");
    await pronto();
    fireEvent.contextMenu(await screen.findByText("mensagem 201"));
    fireEvent.click(await screen.findByText("ir-item"));
    await waitFor(() => expect(parametro("audio")).toBe("201"));
    expect(parametro("itens")).toBeNull();
    expect(parametro("ordem")).toBe("ts");
  });
});

describe("Análise: tela cheia", () => {
  it("duplo clique abre a mídia; próxima e anterior andam pelo resultado e atualizam ?audio=; fechar volta", async () => {
    rotear(ROTAS_BASE);
    montar();
    await pronto();
    fireEvent.doubleClick(linha(102));
    const aberta = await screen.findByTestId("aberta");
    expect(aberta.getAttribute("data-aberto")).toBe("102");
    expect(parametro("audio")).toBe("102");
    fireEvent.click(screen.getByText("proxima"));
    await waitFor(() => expect(screen.getByTestId("aberta").getAttribute("data-aberto")).toBe("103"));
    expect(parametro("audio")).toBe("103");
    fireEvent.click(screen.getByText("anterior"));
    await waitFor(() => expect(parametro("audio")).toBe("102"));
    fireEvent.click(screen.getByText("fechar"));
    expect(screen.queryByTestId("aberta")).toBeNull();
  });

  it("Enter abre a mídia do destacado, mas não quando o foco está num botão", async () => {
    rotear(ROTAS_BASE);
    montar("/analise?audio=102");
    await pronto();
    fireEvent.keyDown(screen.getByText("filtrar"), { key: "Enter" });
    expect(screen.queryByTestId("aberta")).toBeNull();
    fireEvent.keyDown(document.body, { key: "Enter" });
    expect((await screen.findByTestId("aberta")).getAttribute("data-aberto")).toBe("102");
  });

  it("item sem mídia nem documento: avisa em vez de abrir", async () => {
    rotear({ ...ROTAS_BASE, "/api/audios": pagina([item(101)]) });
    montar();
    await pronto();
    fireEvent.doubleClick(linha(101));
    expect(await screen.findByText(/não tem foto, vídeo, áudio nem documento/)).toBeInTheDocument();
    expect(screen.queryByTestId("aberta")).toBeNull();
  });

  it("aberta pelo menu de um relacionamento: anda pela lista da aba e não muda o destacado", async () => {
    rotear({
      ...ROTAS_BASE,
      "/api/audios/201": detalhe(201, { path: "conversa/201.txt" }),
      "/api/audios/102": detalhe(102, {
        contexto_antes: [item(201, { anexos: FOTO })],
        contexto_depois: [item(202, { anexos: FOTO })],
      }),
    });
    montar("/analise?audio=102");
    await pronto();
    const vizinha = await screen.findByText("mensagem 201");
    fireEvent.contextMenu(vizinha);
    // o item do relacionamento vira o "visto" (lateral): a barra de status passa a mostrar o caminho dele
    expect(await screen.findByText(/conversa\/201\.txt/)).toBeInTheDocument();
    const menu = await screen.findByTestId("menu");
    expect(menu.getAttribute("data-ids")).toBe("201");
    expect(Number(menu.getAttribute("data-rel"))).toBeGreaterThan(1);
    fireEvent.click(screen.getByText("abrir-midia"));
    const aberta = await screen.findByTestId("aberta");
    expect(aberta.getAttribute("data-aberto")).toBe("201");
    expect(aberta.getAttribute("data-n")).toBe(menu.getAttribute("data-rel"));
    expect(parametro("audio")).toBe("102");
    expect(aberta.getAttribute("data-total")).toBe(menu.getAttribute("data-rel"));
    fireEvent.click(screen.getByText("proxima"));
    await waitFor(() => expect(screen.getByTestId("aberta").getAttribute("data-aberto")).toBe("102"));
    fireEvent.click(screen.getByText("proxima"));
    await waitFor(() => expect(screen.getByTestId("aberta").getAttribute("data-aberto")).toBe("202"));
    expect(screen.getByTestId("aberta").getAttribute("data-n")).toBe(menu.getAttribute("data-rel"));
    expect(parametro("audio")).toBe("102");
  });

  it("pelo resultado: Mais pede a página seguinte ao trecho carregado", async () => {
    const pag0 = Array.from({ length: 200 }, (_, k) => item(1 + k, { anexos: FOTO }));
    gancho.indices = [0, 1, 2];
    rotear({
      ...ROTAS_BASE,
      "/api/audios": (q: URLSearchParams) => (q.get("offset") === "200" ? pagina([item(201, { anexos: FOTO })], 600, 200) : pagina(pag0, 600, 0)),
      "/api/audios/101": detalhe(101),
    });
    montar("/analise?audio=101");
    await screen.findByLabelText("Selecionar item 1");
    fireEvent.keyDown(document.body, { key: "Enter" });
    await screen.findByTestId("aberta");
    expect(pedidas("/api/audios").some((c) => c.query.get("offset") === "200")).toBe(false);
    fireEvent.click(screen.getByText("mais"));
    await waitFor(() => expect(pedidas("/api/audios").some((c) => c.query.get("offset") === "200")).toBe(true));
  });
});

describe("Análise: menu do item", () => {
  it("clique direito fora da seleção destaca o item e vale só para ele", async () => {
    rotear(ROTAS_BASE);
    montar();
    await pronto();
    fireEvent.click(linha(101), { ctrlKey: true });
    fireEvent.contextMenu(linha(104));
    const menu = await screen.findByTestId("menu");
    expect(menu.getAttribute("data-ids")).toBe("104");
    expect(parametro("audio")).toBe("104");
    fireEvent.click(screen.getByText("fechar-menu"));
    expect(screen.queryByTestId("menu")).toBeNull();
  });

  it("clique direito dentro da seleção vale para todos os marcados e não troca o destaque", async () => {
    rotear(ROTAS_BASE);
    montar("/analise?audio=105");
    await pronto();
    fireEvent.click(linha(101), { ctrlKey: true });
    fireEvent.click(linha(102), { ctrlKey: true });
    fireEvent.contextMenu(linha(102));
    const menu = await screen.findByTestId("menu");
    expect(menu.getAttribute("data-ids")).toBe("101,102");
    expect(parametro("audio")).toBe("105");
  });

  it("Shift+F10 abre o menu no destacado; sem destacado não abre", async () => {
    rotear(ROTAS_BASE);
    montar();
    await pronto();
    fireEvent.keyDown(document.body, { key: "F10", shiftKey: true });
    expect(screen.queryByTestId("menu")).toBeNull();
    fireEvent.click(linha(103));
    await waitFor(() => expect(parametro("audio")).toBe("103"));
    await waitFor(() => expect(pedidas("/api/audios/103").length).toBeGreaterThan(0));
    fireEvent.keyDown(document.body, { key: "F10", shiftKey: true });
    expect((await screen.findByTestId("menu")).getAttribute("data-ids")).toBe("103");
  });
});

describe("Análise: menu de um relacionamento", () => {
  it("Ctrl + clique direito filtra pela célula em vez de abrir o menu; sem Ctrl o menu vale só para o item", async () => {
    rotear({ ...ROTAS_BASE, "/api/audios/102": detalhe(102, { contexto_antes: [item(201, { remetente: "55@s", remetente_nome: "Zé" })] }) });
    montar("/analise?audio=102");
    await pronto();
    const celula = (await screen.findAllByText("Zé"))[0];
    expect(celula.closest("[data-col]")).not.toBeNull();
    fireEvent.contextMenu(celula, { ctrlKey: true });
    await waitFor(() => expect(parametro("remetentes")).toBe("55@s"));
    expect(screen.queryByTestId("menu")).toBeNull();
  });
});

describe("Análise: teclas dos marcadores", () => {
  const MARCADORES = { marcadores: [{ nome: "pix", tecla: "5", cor: "#B4B4F0", comentario: null }], paleta: [] };
  const tecla = (n: string, extra: KeyboardEventInit = {}, alvo: Element = document.body) => fireEvent.keyDown(alvo, { key: n, code: `Digit${n}`, ...extra });

  it("põe o marcador no destacado; Shift ou Alt tiram; com seleção vale para os marcados", async () => {
    rotear({ ...ROTAS_BASE, "/api/marcadores": MARCADORES });
    montar("/analise?audio=102");
    await pronto();
    tecla("5");
    expect(gancho.aplicar).toHaveBeenLastCalledWith([102], ["pix"], false);
    tecla("5", { shiftKey: true });
    expect(gancho.aplicar).toHaveBeenLastCalledWith([102], ["pix"], true);
    tecla("5", { altKey: true });
    expect(gancho.aplicar).toHaveBeenLastCalledWith([102], ["pix"], true);
    fireEvent.click(linha(101), { ctrlKey: true });
    fireEvent.click(linha(103), { ctrlKey: true });
    tecla("5");
    expect(gancho.aplicar).toHaveBeenLastCalledWith([101, 103], ["pix"], false);
  });

  it("sem destaque nem seleção avisa o que fazer", async () => {
    rotear({ ...ROTAS_BASE, "/api/marcadores": MARCADORES });
    montar();
    await pronto();
    tecla("5");
    expect(await screen.findByText(/Destaque ou selecione itens para pôr “pix”/)).toBeInTheDocument();
    expect(gancho.aplicar).not.toHaveBeenCalled();
  });

  it("ignora campo de texto, janela aberta, Ctrl e tecla sem marcador", async () => {
    rotear({ ...ROTAS_BASE, "/api/marcadores": MARCADORES });
    montar("/analise?audio=102");
    await pronto();
    const campo = document.createElement("input");
    document.body.appendChild(campo);
    tecla("5", {}, campo);
    campo.remove();
    tecla("5", { ctrlKey: true });
    tecla("7");
    const janela = document.createElement("div");
    janela.className = "k-modal";
    document.body.appendChild(janela);
    tecla("5");
    janela.remove();
    expect(gancho.aplicar).not.toHaveBeenCalled();
    tecla("5"); // prova de que o teste enxerga a tecla quando nada atrapalha
    expect(gancho.aplicar).toHaveBeenCalledTimes(1);
  });

  it("quem só lê não aplica marcador", async () => {
    gancho.podeEditar = false;
    rotear({ ...ROTAS_BASE, "/api/marcadores": MARCADORES });
    montar("/analise?audio=102");
    await pronto();
    tecla("5");
    expect(gancho.aplicar).not.toHaveBeenCalled();
  });
});

describe("Análise: tipo de imagem na aba IA", () => {
  const TITULO = "Tipo de imagem (sugestão da IA)";

  it("a lista aparece só com os valores do resultado", async () => {
    gancho.ia = true;
    rotear({ ...ROTAS_BASE, "/api/audios/facetas": { campos: { tipo_imagem: [{ valor: "captura_de_tela", n: 3 }] }, sem_busca: false } });
    montar();
    expect(await screen.findByText(TITULO)).toBeTruthy();
    expect(screen.getByText("captura de tela")).toBeTruthy();
    expect(screen.queryByText("arte ou meme")).toBeNull();
    expect(pedidas("/api/audios/facetas")[0].query.get("campos")).toContain("tipo_imagem");
  });

  it("some sem imagem descrita", async () => {
    gancho.ia = true;
    rotear(ROTAS_BASE);
    montar();
    await screen.findByText("Decisão na Triagem");
    expect(screen.queryByText(TITULO)).toBeNull();
  });

  it("E e ⊘ de um tipo vão para o endereço", async () => {
    gancho.ia = true;
    rotear({
      ...ROTAS_BASE,
      "/api/audios/facetas": {
        campos: {
          tipo_imagem: [
            { valor: "captura_de_tela", n: 3 },
            { valor: "comprovante", n: 1 },
          ],
        },
        sem_busca: false,
      },
    });
    montar();
    fireEvent.click(await screen.findByRole("button", { name: "Exigir comprovante" }));
    await waitFor(() => expect(new URLSearchParams(local).get("e_tipo_imagem")).toBe("comprovante"));
    fireEvent.click(screen.getByRole("button", { name: "Excluir captura de tela" }));
    await waitFor(() => expect(new URLSearchParams(local).get("nao_tipo_imagem")).toBe("captura_de_tela"));
    expect(new URLSearchParams(local).has("tipo_imagem")).toBe(false);
  });

  it("continua à vista só com um tipo excluído, mesmo sem contagem dele", async () => {
    gancho.ia = true;
    rotear(ROTAS_BASE);
    montar("/analise?nao_tipo_imagem=captura_de_tela");
    expect(await screen.findByText(TITULO)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Excluir captura de tela" })).toBeTruthy();
  });

  it("a explicação geral da aba aparece uma vez, depois das listas", async () => {
    gancho.ia = true;
    rotear({ ...ROTAS_BASE, "/api/audios/facetas": { campos: { tipo_imagem: [{ valor: "captura_de_tela", n: 3 }] }, sem_busca: false } });
    montar();
    const ultima = await screen.findByText(TITULO);
    const explicacoes = screen.getAllByText(/E: tem que ter; ⊘: não pode ter\./);
    expect(explicacoes).toHaveLength(1);
    expect(ultima.compareDocumentPosition(explicacoes[0]) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});
