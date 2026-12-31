// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { Envoltorio, fetchFalso } from "@/test/util";
import Emails from "./Emails";

vi.mock("@/lib/auth", () => ({ useAuth: () => ({ podeEditar: true, admin: false, user: { nome: "teste" } }) }));

// A página E-mails: lista de fios, caixas, busca na URL e fio aberto.
const fio = (n: number, extra = {}) => ({
  fio: `f${n}`,
  mensagens: 1,
  assunto: `Assunto ${n}`,
  correspondentes: ["Fulano"],
  trecho: `corpo ${n}`,
  ts_utc: "2024-03-01T12:00:00Z",
  ids: [n],
  ids_recente: [n],
  contas: [1],
  pastas: ["entrada"],
  rotulos: [],
  marcadores: [],
  tem_anexo: false,
  apagado: false,
  spam: false,
  nao_lido: false,
  so_cabecalho: false,
  por_assunto: false,
  relevancia: null,
  relevancia_ia: null,
  ...extra,
});
const CAIXAS = { total: 2, sem_cabecalhos: 3, contas: [], pastas: [{ chave: "entrada", nome: "Entrada", n: 2 }], rotulos: [], categorias: [], marcadores: [] };

function montar(url = "/emails") {
  const f = fetchFalso({
    "/api/emails/caixas": CAIXAS,
    "/api/emails/fio/f1": { fio: "f1", assunto: "Assunto 1", por_assunto: false, mensagens: [] },
    "/api/emails": { total: 2, itens: [fio(1, { apagado: true, tem_anexo: true }), fio(2, { so_cabecalho: true })] },
    "/api/marcadores": { marcadores: [], paleta: [] },
  });
  render(
    <Envoltorio url={url}>
      <ToastProvider>
        <Emails />
      </ToastProvider>
    </Envoltorio>,
  );
  return f;
}

describe("Emails", () => {
  it("mostra a contagem de fios e o aviso de fios por montar", async () => {
    montar();
    await waitFor(() => expect(screen.getByTestId("emails-contagem").textContent).toContain("1–2 de 2"));
    expect(screen.getByTestId("aviso-sem-cabecalhos").textContent).toContain("3 e-mails");
  });

  it("abas de categoria só aparecem quando a origem as tem", async () => {
    const f = montar();
    await screen.findByTestId("emails-contagem");
    expect(screen.queryByRole("tablist")).toBeNull(); // CAIXAS sem categorias: nada de abas
    expect(f).toBeTruthy();
  });

  it("com categorias do Gmail mostra as abas, com o Principal por diferença", async () => {
    fetchFalso({
      "/api/emails/caixas": {
        ...CAIXAS,
        total: 10,
        categorias: [
          { nome: "Promoções", n: 6 },
          { nome: "Social", n: 1 },
          { nome: "Pessoal", n: 2 },
        ],
      },
      "/api/emails": { total: 2, itens: [fio(1), fio(2)] },
      "/api/marcadores": { marcadores: [], paleta: [] },
    });
    render(
      <Envoltorio url="/emails">
        <ToastProvider>
          <Emails />
        </ToastProvider>
      </Envoltorio>,
    );
    const abas = await screen.findAllByRole("tab");
    expect(abas.map((a) => a.textContent)).toEqual(["Principal3", "Promoções6", "Social1"]);
  });

  it("o menu de seleção escolhe os não lidos e a próxima página pede inicio=100", async () => {
    const f = fetchFalso({
      "/api/emails/caixas": CAIXAS,
      "/api/emails": { total: 250, itens: [fio(1, { nao_lido: true }), fio(2)] },
      "/api/marcadores": { marcadores: [], paleta: [] },
    });
    render(
      <Envoltorio url="/emails">
        <ToastProvider>
          <Emails />
        </ToastProvider>
      </Envoltorio>,
    );
    await waitFor(() => expect(screen.getByTestId("emails-contagem").textContent).toContain("de 250"));
    fireEvent.click(screen.getByLabelText("Opções de seleção"));
    fireEvent.click(screen.getByText("Não lidos"));
    expect(screen.getByText("1 selecionado")).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Próxima página"));
    await waitFor(() => expect(f.mock.calls.some(([u]) => String(u).includes("inicio=100"))).toBe(true));
  });

  it("Montar fios dos e-mails fica no alto da lateral", async () => {
    montar();
    expect(await screen.findByRole("button", { name: /Montar fios dos e-mails/ })).toBeTruthy();
  });

  it("Buscar anexos que faltam lança a tarefa", async () => {
    const fetch = montar();
    fireEvent.click(await screen.findByRole("button", { name: /Buscar anexos que faltam/ }));
    await waitFor(() =>
      expect((fetch.mock.calls as unknown[][]).some(([, o]) => String((o as RequestInit | undefined)?.body).includes("completar_anexos_email"))).toBe(true),
    );
  });

  it("a busca vai para a URL e para a consulta", async () => {
    const fetch = montar();
    fireEvent.change(await screen.findByLabelText("Buscar e-mails"), { target: { value: "de:ana tem:anexo" } });
    await waitFor(() => expect(fetch.mock.calls.some(([u]) => String(u).includes("busca=de%3Aana"))).toBe(true));
  });

  const msg = (id: number, tem: boolean) => ({
    id,
    assunto: "A",
    de: "a@x",
    de_nome: null,
    de_titular: false,
    ts_utc: "2024-03-01T12:00:00Z",
    para: [],
    cc: [],
    cco: [],
    cabecalhos_lidos: true,
    pasta: "entrada",
    pasta_nome: "Entrada",
    rotulos: [],
    texto: "texto simples",
    apagado: false,
    estado_origem: null,
    so_cabecalho: !tem,
    tem_original: tem,
    sha256: null,
    relevancia: null,
    relevancia_ia: null,
    marcadores: [],
    anexos: [],
    detalhes: {},
    copias: [{ id, conta_id: 1, fonte_id: 1 }],
  });
  const original = (html: string | null) => ({
    item_id: 1,
    sha256: "AB",
    tamanho: 10,
    tem_html: html !== null,
    html,
    imagens_bloqueadas: 2,
    imagens_embutidas: 0,
    cabecalhos: [["From", "a@x"]],
  });
  const abrirFio = (mensagens: unknown[], originais: Record<string, unknown> = {}) => {
    const f = fetchFalso({
      "/api/emails/caixas": CAIXAS,
      "/api/emails/fio/f1": { fio: "f1", assunto: "A", por_assunto: false, mensagens },
      "/api/emails": { total: 1, itens: [fio(1)] },
      "/api/marcadores": { marcadores: [], paleta: [] },
      ...originais,
    });
    render(
      <Envoltorio url="/emails?fio=f1">
        <ToastProvider>
          <Emails />
        </ToastProvider>
      </Envoltorio>,
    );
    return f;
  };

  it("abre o corpo em HTML e o botão Texto alterna", async () => {
    abrirFio([msg(1, true)], { "/api/emails/1/original": original("<p>corpo html</p>") });
    const quadro = (await screen.findByTitle("E-mail em HTML")) as HTMLIFrameElement;
    expect(quadro.getAttribute("sandbox")).toBe("allow-same-origin"); // sem allow-scripts
    expect(screen.getByText(/Imagens remotas bloqueadas: 2/)).toBeTruthy();
    expect(screen.queryByText("texto simples")).toBeNull();
    fireEvent.click(screen.getByText("Texto"));
    expect(await screen.findByText("texto simples")).toBeTruthy();
    expect(screen.queryByTitle("E-mail em HTML")).toBeNull();
    fireEvent.click(screen.getByText("HTML"));
    expect(await screen.findByTitle("E-mail em HTML")).toBeTruthy();
    expect(screen.getByText("Cabeçalhos completos")).toBeTruthy();
    expect(screen.queryByText("Original (HTML)")).toBeNull();
  });

  it("sem HTML (ou só cabeçalho) o corpo é o texto, sem alternador", async () => {
    abrirFio([msg(1, true)], { "/api/emails/1/original": original(null) });
    expect(await screen.findByText("texto simples")).toBeTruthy();
    await screen.findByText("Cabeçalhos completos");
    expect(screen.queryByText("Texto")).toBeNull();
    expect(screen.queryByTitle("E-mail em HTML")).toBeNull();
  });

  it("só as mensagens abertas do fio buscam o original", async () => {
    const f = abrirFio([msg(1, true), msg(2, true)], {
      "/api/emails/1/original": original("<p>antiga</p>"),
      "/api/emails/2/original": original("<p>recente</p>"),
    });
    await screen.findByTitle("E-mail em HTML");
    const urls = f.mock.calls.map(([u]) => String(u));
    expect(urls.some((u) => u.includes("/emails/2/original"))).toBe(true);
    expect(urls.some((u) => u.includes("/emails/1/original"))).toBe(false);
  });
});
