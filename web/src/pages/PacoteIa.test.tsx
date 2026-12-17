// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { Envoltorio, resposta } from "@/test/util";
import PacoteIa from "./PacoteIa";

vi.mock("@/lib/auth", () => ({ useAuth: () => ({ podeEditar: true, admin: false, user: { nome: "teste" } }) }));
vi.mock("@/components/PastaDestino", () => ({ usePastaDestino: () => ({ pasta: null, bloco: <div data-testid="destino-pasta" /> }) }));
// o virtualizador não mede nada no jsdom: todas as linhas aparecem
vi.mock("@tanstack/react-virtual", () => ({
  useVirtualizer: (o: { count: number }) => ({
    getVirtualItems: () => Array.from({ length: o.count }, (_, i) => ({ index: i, start: i * 36, size: 36, key: i })),
    getTotalSize: () => o.count * 36,
    measure: () => undefined,
    scrollToIndex: () => undefined,
  }),
}));

const OPCOES = {
  tipos_item: [
    { valor: "audio", rotulo: "Áudio" },
    { valor: "texto", rotulo: "Mensagem" },
  ],
  acervos: [{ valor: "emails", rotulo: "E-mails" }],
  conteudos: [
    { valor: "texto", rotulo: "Texto das mensagens e legendas" },
    { valor: "transcricao", rotulo: "Transcrição de áudios" },
  ],
  recortes: [
    { valor: "tudo", rotulo: "Tudo o que passa nos filtros" },
    { valor: "marcados", rotulo: "Só itens com marcador" },
  ],
  contas: [{ id: 1, rotulo: "5527900000001" }],
  fontes: [{ id: 1, rotulo: "a.ufdr" }],
  marcadores: [{ nome: "pix", cor: "#ff0000", itens: 2 }],
  fuso: "America/Sao_Paulo",
  max_tokens_padrao: 50000,
  autorizacao_registrada: false,
};
const PREVIA = {
  conversas: 2,
  itens: 15,
  tokens_estimados: 650,
  arquivos: 5,
  itens_por_tipo: { audio: 3, texto: 12 },
  itens_por_categoria: { conversa: 15 },
  inicio: "15/08/2020 20:01",
  fim: "12/03/2024 06:00",
  maiores: [{ id: 1, nome: "Contato X", categoria: "conversa", itens: 8, tokens: 371 }],
  destino: "arquivo",
  autorizacao_registrada: false,
  autorizacao: null,
  avisos: [],
};
const CONVERSAS = [
  {
    id: 1,
    nome: "Contato X",
    tipo: "individual",
    categoria: "conversa",
    conta_id: 1,
    conta: "5527900000001",
    fontes: [1],
    itens: 8,
    relevantes: 5,
    inicio: "2024-01-02T10:00:00Z",
    fim: "2024-03-01T10:00:00Z",
  },
  {
    id: 2,
    nome: "Grupo da obra",
    tipo: "grupo",
    categoria: "conversa",
    conta_id: 1,
    conta: "5527900000001",
    fontes: [1],
    itens: 2,
    relevantes: 0,
    inicio: null,
    fim: null,
  },
];

/** O servidor falso: responde por rota e guarda os corpos enviados (prévia e modelo salvo). */
function montar(modelos: unknown[] = []) {
  const previas: Record<string, unknown>[] = [];
  const salvos: { url: string; corpo: Record<string, unknown> }[] = [];
  const f = vi.fn(async (u: string | URL | Request, init?: RequestInit) => {
    const caminho = String(u).split("?")[0];
    const corpo = init?.body ? JSON.parse(String(init.body)) : null;
    if (caminho === "/api/markdown/opcoes") return resposta(OPCOES);
    if (caminho === "/api/markdown/conversas") return resposta({ itens: CONVERSAS });
    if (caminho === "/api/markdown/participantes") return resposta({ itens: [] });
    if (caminho === "/api/markdown/pacotes") return resposta({ itens: [] });
    if (caminho === "/api/markdown/modelos" && (!init?.method || init.method === "GET")) return resposta({ itens: modelos });
    if (caminho.startsWith("/api/markdown/modelos/") && init?.method === "PUT") {
      salvos.push({ url: caminho, corpo });
      return resposta({ nome: decodeURIComponent(caminho.split("/").pop()!), parametros: corpo });
    }
    if (caminho === "/api/operacoes/previa") {
      previas.push(corpo.parametros);
      return resposta(PREVIA);
    }
    return resposta({ detail: `rota não prevista no teste: ${caminho}` }, 404);
  });
  vi.stubGlobal("fetch", f);
  render(
    <Envoltorio>
      <ToastProvider>
        <PacoteIa />
      </ToastProvider>
    </Envoltorio>,
  );
  return { previas, salvos };
}

afterEach(() => vi.unstubAllGlobals());

describe("Pacote para IA", () => {
  it("mostra a prévia com o padrão: todas as conversas, todo o conteúdo, destino só arquivo", async () => {
    const { previas } = montar();
    expect(await screen.findByText("650")).toBeTruthy(); // tokens estimados
    expect(previas[0]).toMatchObject({ conversas: [1, 2], tipos_item: [], destino: "arquivo", recorte: "tudo", de: null, max_tokens_arquivo: 50000 });
    expect((previas[0].conteudo as string[]).length).toBe(6);
    expect(screen.getByRole("button", { name: /Gerar pacote/ }).hasAttribute("disabled")).toBe(false);
  });

  it("ligar um tipo de item refaz a prévia com a seleção", async () => {
    const { previas } = montar();
    await screen.findByText("650");
    fireEvent.click(screen.getByRole("button", { name: "Áudio" }));
    await waitFor(() => expect(previas.at(-1)).toMatchObject({ tipos_item: ["audio"] }));
  });

  it("a lista abre com as conversas marcadas; filtra, ordena e marca as listadas; sem nenhuma marcada não gera", async () => {
    const { previas } = montar();
    await screen.findByText("650");
    expect(await screen.findByText(/2 marcada\(s\) de 2/)).toBeTruthy();
    const nomes = () =>
      within(screen.getByTestId("lista-conversas"))
        .getAllByRole("checkbox")
        .map((c) => c.closest("label")!.textContent);
    // ordem alfabética por padrão; clicar em Itens ordena do maior para o menor
    expect(nomes()[0]).toContain("Contato X");
    fireEvent.click(screen.getByRole("button", { name: "Ordenar por Relevantes" }));
    fireEvent.click(screen.getByRole("button", { name: "Ordenar por Relevantes" }));
    expect(nomes()[0]).toContain("Grupo da obra");
    // filtro por coluna: só grupos
    fireEvent.change(screen.getByLabelText("Filtrar Tipo"), { target: { value: "Grupo" } });
    expect(nomes()).toHaveLength(1);
    // desmarcar as listadas tira só o grupo
    fireEvent.click(screen.getByRole("button", { name: "desmarcar as listadas" }));
    await waitFor(() => expect(previas.at(-1)).toMatchObject({ conversas: [1] }));
    // mínimo de relevantes
    fireEvent.change(screen.getByLabelText("Filtrar Tipo"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Filtrar Relevantes (mínimo)"), { target: { value: "3" } });
    expect(nomes()).toHaveLength(1);
    expect(nomes()[0]).toContain("Contato X");
    // limpar a marcação: não gera
    fireEvent.click(screen.getByRole("button", { name: "limpar marcação" }));
    expect(await screen.findByText(/Marque ao menos uma conversa/)).toBeTruthy();
    expect(screen.getByRole("button", { name: /Gerar pacote/ }).hasAttribute("disabled")).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "marcar as listadas" }));
    await waitFor(() => expect(previas.at(-1)).toMatchObject({ conversas: [1] }));
    expect(screen.getByRole("button", { name: /Gerar pacote/ }).hasAttribute("disabled")).toBe(false);
  });

  it("IA externa sem autorização registrada não deixa gerar e explica", async () => {
    montar();
    await screen.findByText("650");
    fireEvent.change(screen.getByLabelText(/Para onde o pacote vai/), { target: { value: "ia_externa" } });
    expect(await screen.findByText(/Registre a autorização para IA externa/)).toBeTruthy();
    expect(screen.getByRole("button", { name: /Gerar pacote/ }).hasAttribute("disabled")).toBe(true);
  });

  it("abrir um modelo salvo preenche a seleção; salvar manda a seleção atual com o nome", async () => {
    const { previas, salvos } = montar([{ nome: "Só áudios", parametros: { tipos_item: ["audio"], conteudo: ["transcricao"] } }]);
    await screen.findByText("650");
    await screen.findByRole("option", { name: "Só áudios" });
    fireEvent.change(screen.getByLabelText("Modelo salvo"), { target: { value: "Só áudios" } });
    fireEvent.click(screen.getByRole("button", { name: "Abrir" }));
    await waitFor(() => expect(previas.at(-1)).toMatchObject({ tipos_item: ["audio"], conteudo: ["transcricao"], recorte: "tudo" }));
    fireEvent.change(screen.getByLabelText("Nome do modelo"), { target: { value: "Novo" } });
    fireEvent.click(screen.getByRole("button", { name: /Salvar seleção/ }));
    await waitFor(() => expect(salvos).toHaveLength(1));
    expect(salvos[0].url).toBe("/api/markdown/modelos/Novo");
    expect(salvos[0].corpo).toMatchObject({ tipos_item: ["audio"], conteudo: ["transcricao"] });
  });
});
