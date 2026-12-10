// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import type { AparelhoRede, ArestaRede, CaminhosRede, ItemVinculo, NoRede, RelacaoRede } from "@/api/types";
import { AuthProvider } from "@/lib/auth";
import { Envoltorio, fetchFalso } from "@/test/util";
import { PainelCaminho } from "./PainelCaminho";
import { PainelIntermediarios } from "./PainelIntermediarios";
import { PainelNo } from "./PainelNo";
import { PainelVinculo } from "./PainelVinculo";

const ADMIN = { id: 1, login: "admin", nome: "Admin", papel: "admin" };
const LEITOR = { id: 2, login: "leitor", nome: "Leitor", papel: "usuario" };
const NOMES: Record<string, string> = { "t:1": "Titular", "t:2": "Ana", "t:3": "Bia", "g:x": "Grupo X" };
const nome = (id: string) => NOMES[id] ?? id;

const Com = ({ children }: { children: ReactNode }) => (
  <Envoltorio>
    <AuthProvider>{children}</AuthProvider>
  </Envoltorio>
);

const aresta = (x: Partial<ArestaRede> = {}) =>
  ({
    source: "t:1",
    target: "t:2",
    camada: "direta",
    n: 60,
    por_tipo: { texto: 50, audio: 10 },
    ab: 40,
    ba: 20,
    ligacoes: 3,
    ligacoes_atendidas: 2,
    ligacoes_seg: 125,
    primeiro: "2024-01-02T10:00:00",
    ultimo: "2024-03-04T18:00:00",
    conversas: [7],
    admin: false,
    origem: "observado",
    via: [],
    nomes: [],
    pix: [],
    fatos: [],
    valor: null,
    ...x,
  }) as ArestaRede;

const item = (id: number, texto: string): ItemVinculo => ({
  id,
  conversa_id: 7,
  conversa: "Ana",
  grupo: false,
  tipo: "texto",
  ts_local: "2024-01-02T10:00:00",
  de: "t:2",
  de_nome: "Ana",
  texto,
  ligacao: null,
});

const SEM_RELACAO = {
  a: "t:1",
  b: "t:2",
  desatualizado: false,
  itens: {},
  material: { chamadas: 1, contexto: [], itens: 5, ligacoes: 3, total: 5 },
  relacao: null,
  rotulos: { a: "Titular", b: "Ana" },
} as unknown as RelacaoRede;

const COM_RELACAO = {
  ...SEM_RELACAO,
  itens: { "11": { id: 11, tipo: "texto", texto: "manda o comprovante", conversa: "Ana", conversa_id: 7, fonte_id: 1, origem_id: null, iped_id: null } },
  relacao: {
    id: 3,
    a: "t:1",
    b: "t:2",
    estado: "sugestao",
    nota: null,
    revisado_por: null,
    revisado_em: null,
    gerado_em: "2026-10-04T10:00:00Z",
    itens: 5,
    modelo: "gemma",
    prompt_versao: "1",
    refs_invalidas: 0,
    conteudo: {
      amostra: null,
      contexto: [],
      ligacoes: 3,
      periodo: "jan a mar de 2024",
      sintese: [{ texto: "Tratam de pagamentos.", itens: [11] }],
      natureza: [{ tipo: "financeira", texto: "Combinam depósitos.", itens: [11] }],
      marcos: [],
      assuntos: [],
      pontos_atencao: [],
    },
  },
} as unknown as RelacaoRede;

describe("Gaveta da ligação", () => {
  it("mostra a prova paginada e oferece a IA a quem pode editar", async () => {
    const f = fetchFalso({
      "/api/auth/me": ADMIN,
      "/api/rede/vinculo": { total: 60, itens: [item(1, "bom dia"), item(2, "manda o comprovante")] },
      "/api/rede/relacao": SEM_RELACAO,
    });
    render(<PainelVinculo aresta={aresta()} nome={nome} query="" maxDireto={3} onNo={vi.fn()} onFechar={vi.fn()} />, { wrapper: Com });

    expect(await screen.findByText("manda o comprovante")).toBeInTheDocument();
    expect(screen.getByText("Itens que sustentam a ligação (60)")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Mostrar mais (58)" })).toBeInTheDocument();
    expect(screen.getByText("2/3")).toBeInTheDocument(); // ligações atendidas / total
    expect(await screen.findByRole("button", { name: /Descrever com IA/ })).toBeEnabled();
    const vinculo = f.mock.calls.map(([u]) => String(u)).find((u) => u.startsWith("/api/rede/vinculo"))!;
    expect(new URL(vinculo, "http://x").searchParams.get("camada")).toBe("direta");
  });

  it("sem escrita no caso não pede à IA", async () => {
    fetchFalso({ "/api/auth/me": LEITOR, "/api/rede/vinculo": { total: 0, itens: [] }, "/api/rede/relacao": SEM_RELACAO });
    render(<PainelVinculo aresta={aresta()} nome={nome} query="" maxDireto={3} onNo={vi.fn()} onFechar={vi.fn()} />, { wrapper: Com });
    expect(await screen.findByText("Só quem tem escrita no caso pede à IA.")).toBeInTheDocument();
  });

  it("membro de grupo não busca itens nem relacionamento", async () => {
    const f = fetchFalso({ "/api/auth/me": ADMIN });
    render(
      <PainelVinculo
        aresta={aresta({ target: "g:x", camada: "membro", admin: true, n: 0 })}
        nome={nome}
        query=""
        maxDireto={3}
        onNo={vi.fn()}
        onFechar={vi.fn()}
      />,
      {
        wrapper: Com,
      },
    );
    expect(screen.getByText(/Administrador do grupo/)).toBeInTheDocument();
    await waitFor(() => expect(f).toHaveBeenCalled());
    expect(f.mock.calls.map(([u]) => String(u)).filter((u) => u.startsWith("/api/rede"))).toEqual([]);
  });

  it("Google: os motivos da ligação, sem itens nem relacionamento da IA", async () => {
    const f = fetchFalso({ "/api/auth/me": ADMIN });
    const google = [
      { texto: "IMEI 351111110000017 é do aparelho extraído em Celular do titular", valor: "351111110000017", oficio: null, fonte_id: 1 },
      { texto: "IMEI 351111110000017 consultado no ofício OF-1 (sem registros)", valor: "351111110000017", oficio: "OF-1", fonte_id: 2 },
    ];
    render(
      <PainelVinculo
        aresta={aresta({ source: "ad:9", target: "t:1", camada: "google", n: 2, ab: 0, ba: 0, ligacoes: 0, por_tipo: {}, conversas: [], google })}
        nome={nome}
        query=""
        maxDireto={3}
        onNo={vi.fn()}
        onFechar={vi.fn()}
      />,
      { wrapper: Com },
    );
    expect(screen.getByText("Por que estão ligados")).toBeInTheDocument();
    expect(screen.getByText(/é do aparelho extraído em Celular do titular/)).toBeInTheDocument();
    expect(screen.getByText("ofício OF-1")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ver os ofícios em Retornos do Google" })).toHaveAttribute("href", "/fontes/retornos-google");
    await waitFor(() => expect(f).toHaveBeenCalled());
    expect(f.mock.calls.map(([u]) => String(u)).filter((u) => u.startsWith("/api/rede"))).toEqual([]);
    expect(screen.queryByRole("button", { name: /Descrever com IA/ })).not.toBeInTheDocument();
  });

  it("revisa o relacionamento sugerido com a nota", async () => {
    const f = fetchFalso({ "/api/auth/me": ADMIN, "/api/rede/vinculo": { total: 0, itens: [] }, "/api/rede/relacao": COM_RELACAO });
    render(<PainelVinculo aresta={aresta()} nome={nome} query="" maxDireto={3} onNo={vi.fn()} onFechar={vi.fn()} />, { wrapper: Com });

    expect(await screen.findByText(/Tratam de pagamentos/)).toBeInTheDocument();
    fireEvent.change(await screen.findByPlaceholderText("Nota do analista (opcional)"), { target: { value: "conferido" } });
    fireEvent.click(screen.getByRole("button", { name: /Confirmar/ }));
    const chamadas = () => f.mock.calls as unknown as [string, RequestInit | undefined][];
    await waitFor(() => expect(chamadas().some(([, i]) => i?.method === "PATCH")).toBe(true));
    const [, init] = chamadas().find(([, i]) => i?.method === "PATCH")!;
    expect(JSON.parse(String(init!.body))).toEqual({ a: "t:1", b: "t:2", estado: "confirmado", nota: "conferido" });
  });
});

describe("Gaveta do nó do Google", () => {
  const base = { titular: false, alvo: false, entidade_id: null, grau: 0, itens: 0, ligacoes: 0, intermediacao: 0, fontes: [3] };
  const props = {
    onJuntar: vi.fn(),
    onConta: vi.fn(),
    arestas: [],
    nome,
    onAresta: vi.fn(),
    onCaminho: vi.fn(),
    focado: null,
    onFoco: vi.fn(),
    onComunidade: vi.fn(),
    onPar: vi.fn(),
    onFechar: vi.fn(),
  };

  it("aparelho: Android ID, IMEIs e ofícios, sem caminho nem rede da pessoa", async () => {
    const f = fetchFalso({ "/api/auth/me": ADMIN });
    const no = {
      ...base,
      id: "ad:3000000000000000011",
      tipo: "aparelho_android",
      label: "Android …0011",
      android_id: "3000000000000000011",
      imeis: ["351111110000017"],
      oficios: ["OF-1", "OF-3"],
    } as NoRede;
    render(<PainelNo no={no} {...props} />, { wrapper: Com });
    expect(screen.getByText("Aparelho Android (Google)")).toBeInTheDocument();
    expect(screen.getByText("3000000000000000011")).toBeInTheDocument();
    expect(screen.getByText("351111110000017")).toBeInTheDocument();
    expect(screen.getByText("OF-1; OF-3")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Ver em Retornos do Google/ })).toHaveAttribute("href", "/fontes/retornos-google");
    expect(screen.queryByRole("button", { name: /Caminho até/ })).not.toBeInTheDocument();
    expect(screen.queryByText(/Rede só desta pessoa/)).not.toBeInTheDocument();
    await waitFor(() => expect(f).toHaveBeenCalled());
    expect(f.mock.calls.map(([u]) => String(u)).filter((u) => u.startsWith("/api/rede"))).toEqual([]);
  });

  it("conta: e-mail e ID, com link para Fontes", () => {
    fetchFalso({ "/api/auth/me": ADMIN });
    const no = { ...base, id: "gc:1", tipo: "conta_google", label: "fulano@exemplo.com", email: "fulano@exemplo.com", id_google: "100000000001" } as NoRede;
    render(<PainelNo no={no} {...props} />, { wrapper: Com });
    expect(screen.getByText("Conta Google")).toBeInTheDocument();
    expect(screen.getByText("100000000001")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Ver a conta em Fontes/ })).toHaveAttribute("href", "/fontes");
  });
});

describe("Gaveta do caminho", () => {
  const NOS = ["t:1", "t:2", "t:3"].map((id) => ({ id, label: nome(id), tipo: "pessoa" })) as unknown as NoRede[];
  const passo = (a: string, b: string, texto: string) => ({
    a,
    b,
    ligacoes: [{ camada: "direta", n: 4, origem: "observado", primeiro: null, ultimo: null, itens: [item(a.length + b.length, texto)] }],
  });
  const CAMINHOS = {
    a: "t:1",
    b: "t:3",
    rotulos: { "t:1": "Titular", "t:2": "Ana", "t:3": "Bia", "g:x": "Grupo X" },
    caminhos: [
      { nos: ["t:1", "t:2", "t:3"], passos: [passo("t:1", "t:2", "primeiro passo"), passo("t:2", "t:3", "segundo passo")] },
      { nos: ["t:1", "g:x", "t:3"], passos: [passo("t:1", "g:x", "pelo grupo"), passo("g:x", "t:3", "do grupo")] },
    ],
  } as unknown as CaminhosRede;

  it("destaca o caminho aberto e mostra a prova de cada passo", async () => {
    const f = fetchFalso({ "/api/auth/me": ADMIN, "/api/rede/caminho": CAMINHOS });
    const destacar = vi.fn();
    render(
      <PainelCaminho
        dados={{ nos: NOS, arestas: [] }}
        nos={NOS}
        camadas={new Set(["direta", "grupo", "citacao"])}
        query=""
        maxDireto={3}
        de="t:1"
        ate="t:3"
        onDe={vi.fn()}
        onAte={vi.fn()}
        onDestacar={destacar}
        onNo={vi.fn()}
        onFechar={vi.fn()}
      />,
      { wrapper: Com },
    );

    expect(await screen.findByText("segundo passo")).toBeInTheDocument();
    expect(screen.getByText("Titular → Ana → Bia")).toBeInTheDocument();
    expect(destacar).toHaveBeenLastCalledWith(["t:1", "t:2", "t:3"]);
    // Por padrão, só as camadas observadas (citacao é inferida pela IA).
    const url = f.mock.calls.map(([u]) => String(u)).find((u) => u.startsWith("/api/rede/caminho"))!;
    expect(new URL(url, "http://x").searchParams.get("camadas")).toBe("direta,grupo");

    fireEvent.click(screen.getByText("Alternativo 1"));
    expect(await screen.findByText("pelo grupo")).toBeInTheDocument();
    expect(screen.queryByText("segundo passo")).not.toBeInTheDocument();
    expect(destacar).toHaveBeenLastCalledWith(["t:1", "g:x", "t:3"]);
  });
});

describe("Aparelhos com contas separadas", () => {
  const ap: AparelhoRede = {
    fonte_id: 3,
    rotulo: "Redmi Note 9S",
    contas: [
      { conta_id: 13, conta: "WhatsApp +55 27 99999-0101", itens: 700, no: "e:400", rotulo: "Meu número", estado: "separada" },
      { conta_id: 14, conta: "WhatsApp +55 27 99999-0102", itens: 50, no: "e:399", rotulo: "Contato Novo", estado: "separada" },
    ],
    nos: 2,
    junto: false,
    no: null,
  };

  it("separado: avisa e junta; cada conta junta, separa ou oculta", async () => {
    const { SecaoAparelho, comEscolha } = await import("./Aparelhos");
    const onJuntar = vi.fn();
    const onConta = vi.fn();
    const { rerender } = render(<SecaoAparelho aparelho={ap} onJuntar={onJuntar} onConta={onConta} />);
    expect(screen.getByText(/aparece em 2 nós/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Juntar todas/ }));
    expect(onJuntar).toHaveBeenLastCalledWith(3, true);
    const juntas = { ...ap, junto: true, no: "a:3", contas: ap.contas.map((c) => ({ ...c, estado: "junta" as const })) };
    rerender(<SecaoAparelho aparelho={juntas} onJuntar={onJuntar} onConta={onConta} />);
    expect(screen.getByText(/antes: nó “Contato Novo”/)).toBeTruthy();
    fireEvent.click(screen.getAllByRole("button", { name: "Oculta" })[1]);
    expect(onConta).toHaveBeenLastCalledWith(3, 14, "oculta");
    fireEvent.click(screen.getAllByRole("button", { name: "Separada" })[0]);
    expect(onConta).toHaveBeenLastCalledWith(3, 13, "separada");
    fireEvent.click(screen.getByRole("button", { name: /Separar todas/ }));
    expect(onJuntar).toHaveBeenLastCalledWith(3, false);
    expect(comEscolha("", [3])).toBe("?separar=3");
    expect(comEscolha("?de=2024-01-01", [1, 3])).toBe("?de=2024-01-01&separar=1,3");
    expect(comEscolha("?de=x", [], { 14: "oculta", 2: "separada" })).toBe("?de=x&contas=2:separada,14:oculta");
    expect(comEscolha("?de=x", [])).toBe("?de=x");
  });

  it("escolha de cada conta: mesmo número anda junto, ocultar é só da conta, padrão sai da escolha", async () => {
    const { escolherConta, todasDoAparelho } = await import("./Aparelhos");
    const tres: AparelhoRede = {
      ...ap,
      junto: true,
      no: "a:3",
      nos: 2,
      contas: [
        { conta_id: 13, conta: "WhatsApp +55 27 99999-0101", itens: 9, no: "e:400", rotulo: "A", estado: "junta" },
        { conta_id: 15, conta: "WhatsApp Business +55 27 99999-0101", itens: 5, no: "e:400", rotulo: "A", estado: "junta" },
        { conta_id: 14, conta: "WhatsApp +55 27 99999-0102", itens: 3, no: "e:399", rotulo: "B", estado: "junta" },
      ],
    };
    expect(escolherConta({}, [], tres, 13, "separada")).toEqual({ 13: "separada", 15: "separada" });
    expect(escolherConta({}, [], tres, 13, "oculta")).toEqual({ 13: "oculta" });
    expect(escolherConta({ 13: "separada", 15: "separada" }, [], tres, 15, "junta")).toEqual({});
    // Aparelho separado por padrão: juntar à mão fica na escolha.
    expect(escolherConta({}, [3], { ...tres, junto: false }, 14, "junta")).toEqual({ 14: "junta" });
    expect(todasDoAparelho({ 13: "oculta", 14: "separada" }, [], tres, false)).toEqual({ contas: { 13: "oculta" }, separar: [3] });
    expect(todasDoAparelho({ 14: "junta" }, [3], tres, true)).toEqual({ contas: {}, separar: [] });
  });
});

describe("Gaveta dos intermediários", () => {
  const candidato = {
    no: "t:2",
    label: "Ana",
    pontos: 5,
    sinais: [
      { codigo: "liga_aparelhos", peso: 3, texto: "Conversa direta com 2 titulares que não conversam entre si: A, B" },
      { codigo: "ponte", peso: 2, texto: "Liga a comunidade 1 às comunidades 2" },
    ],
    grau: 4,
    itens: 12,
    intermediacao: 0.31,
    comunidade: 1,
    estabilidade: 0.9,
    estado: "sugestao",
    nota: null,
    revisado_por: null,
    revisado_em: null,
  };

  it("mostra o motivo de cada apontamento e confirma com nota", async () => {
    const f = fetchFalso({
      "/api/auth/me": ADMIN,
      "/api/rede/intermediarios": { itens: [candidato], fora_do_recorte: [] },
    });
    render(<PainelIntermediarios query="" maxDireto={3} onNo={vi.fn()} onFechar={vi.fn()} />, { wrapper: Com });

    expect(await screen.findByText("Ana")).toBeInTheDocument();
    expect(screen.getByText(/Conversa direta com 2 titulares/)).toBeInTheDocument();
    expect(screen.getByText("A decidir (1)")).toBeInTheDocument();
    fireEvent.click(screen.getByText("Ana"));
    fireEvent.change(await screen.findByPlaceholderText("Nota do analista (opcional)"), { target: { value: "liga os dois" } });
    fireEvent.click(screen.getByRole("button", { name: /Confirmar/ }));
    await waitFor(() => {
      const chamadas = f.mock.calls as unknown as [string, RequestInit | undefined][];
      const patch = chamadas.find(([, init]) => init?.method === "PATCH");
      expect(patch).toBeTruthy();
      expect(JSON.parse(String(patch![1]!.body))).toEqual({ no: "t:2", estado: "confirmado", nota: "liga os dois" });
    });
  });

  it("decisão fora do recorte continua à vista", async () => {
    fetchFalso({
      "/api/auth/me": ADMIN,
      "/api/rede/intermediarios": {
        itens: [],
        fora_do_recorte: [{ no: "t:9", label: "Caio", estado: "confirmado", nota: null, revisado_por: "ana", revisado_em: "2026-11-04T10:00:00Z", sinais: [] }],
      },
    });
    render(<PainelIntermediarios query="" maxDireto={3} onNo={vi.fn()} onFechar={vi.fn()} />, { wrapper: Com });
    fireEvent.click(await screen.findByText("Confirmados (1)"));
    expect(await screen.findByText("Caio")).toBeInTheDocument();
    expect(screen.getByText("Decididos, fora do recorte atual")).toBeInTheDocument();
  });
});
