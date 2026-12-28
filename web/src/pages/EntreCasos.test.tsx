// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "@/api/client";
import type { CasoDoCruzamento, ChaveCruzada, CruzamentoEntreCasos, MensagemCasada, OndeAparece, Prova } from "@/api/types";
import { AuthProvider } from "@/lib/auth";
import { Envoltorio, resposta } from "@/test/util";
import EntreCasos, { SemOQueCruzar } from "./EntreCasos";
import { casosEscolhidos, comEscolhas, emPalavras, lerEscolhas, DadoDaChave, resumoDoPapel } from "./entreCasos/comum";
import { Detalhe, linksDaProva, UmaProva } from "./entreCasos/Detalhe";
import { marcas } from "./entreCasos/eixo";
import { Ligacoes } from "./entreCasos/Ligacoes";
import { LinhaTempo } from "./entreCasos/LinhaTempo";
import { Chave } from "./entreCasos/Lista";
import { Matriz } from "./entreCasos/Matriz";
import { type Comparando, descreverDiferenca, Mensagem, Mensagens, SEM_COMPARACAO } from "./entreCasos/Mensagens";
import { Planilha } from "./entreCasos/Planilha";
import { SeletorCasos } from "./entreCasos/SeletorCasos";
import { Tabela } from "./entreCasos/Tabela";

const caso = (slug: string, mais: Partial<CasoDoCruzamento> = {}): CasoDoCruzamento => ({
  slug,
  nome: slug.toUpperCase(),
  nivel: "escrita",
  autorizado: true,
  situacao: "atualizado",
  atualizado_em: "2024-01-01T00:00:00Z",
  chaves: 3,
  participa: true,
  ...mais,
});

// O dockview não mede nada no jsdom: a mesa é trocada por uma que mostra o painel ativo de cada grupo, com as abas
// como botões. A montagem real fica com os testes de navegador.
vi.mock("./analise/Doca", async () => {
  const { useMemo, useState } = await import("react");
  type Grupos = Record<string, readonly string[]>;
  const mesa: { grupos: Grupos; mostrar: (id: string) => void; visiveis: Set<string> } = { grupos: {}, mostrar: () => undefined, visiveis: new Set() };
  return {
    useEstadoMesa: (_titulo: unknown, grupos: Grupos) => {
      const [ativos, setAtivos] = useState(() => Object.values(grupos).map((g) => g[0]));
      const visiveis = useMemo(() => new Set(ativos), [ativos]);
      const api = useMemo(() => ({ hasMaximizedGroup: () => false, getPanel: () => ({ group: { api: { isVisible: true } } }) }), []);
      const mostrar = (id: string) => setAtivos((a) => Object.values(grupos).map((g, i) => (g.includes(id) ? id : a[i])));
      Object.assign(mesa, { grupos, mostrar, visiveis });
      return { api, visiveis, minimizados: [], mostrar, restaurar: () => null, desfazer: () => undefined, aoPronto: () => undefined };
    },
    Mesa: ({ conteudo }: { conteudo: { info: (id: string) => { nome: string }; conteudo: (id: string) => React.ReactNode } }) => (
      <>
        {Object.entries(mesa.grupos).map(([grupo, ids]) => (
          <div key={grupo}>
            {ids.map((id) => (
              <button key={id} type="button" data-aba={id} onClick={() => mesa.mostrar(id)}>
                {conteudo.info(id).nome}
              </button>
            ))}
            {ids
              .filter((id) => mesa.visiveis.has(id))
              .map((id) => (
                <div key={id}>{conteudo.conteudo(id)}</div>
              ))}
          </div>
        ))}
      </>
    ),
    Minimizados: () => null,
  };
});

/** A aba de um painel da mesa simulada (o nome se repete em títulos e botões do conteúdo). */
const aba = (id: string) => document.querySelector<HTMLButtonElement>(`[data-aba="${id}"]`)!;

afterEach(() => vi.restoreAllMocks());

describe("cruzamento entre casos", () => {
  it("diz os papéis em palavras de gente", () => {
    expect(
      ["titular", "conversa", "membro", "agenda", "citado", "pix", "conta_google", "arquivo", "pessoa", "pessoa_sugerida", "aparelho", "grupo"].map(emPalavras),
    ).toEqual([
      "dono do aparelho",
      "conversou com",
      "membro de grupo",
      "na agenda",
      "citado em mensagem",
      "consulta PIX",
      "conta Google",
      "arquivo",
      "pessoa confirmada",
      "pessoa sugerida, não confirmada",
      "aparelho",
      "grupo",
    ]);
  });

  it("conta itens e dá o período no fuso do caso", () => {
    const p = { itens: 2, conversas: 1, primeira: 1_700_000_000, ultima: 1_700_100_000 };
    expect(resumoDoPapel(p, "America/Sao_Paulo")).toBe("2 itens em 1 conversa · 14/11/2023 a 15/11/2023");
    expect(resumoDoPapel({ itens: 0, conversas: 0, primeira: null, ultima: null })).toBe("");
  });

  it("guarda filtros e chave na URL, sem os padrões, e volta à página 1 ao filtrar", () => {
    const vazio = lerEscolhas(new URLSearchParams());
    expect(vazio).toMatchObject({ forca: "media", tipos: [], fora: [], circulacao: false, sugestoes: false, pagina: 1, chave: null });
    const p = comEscolhas(new URLSearchParams("pagina=3&x=1"), { tipos: ["cpf"], forca: "fraca", circulacao: true });
    expect(p.toString()).toBe("x=1&tipos=cpf&forca=fraca&circulacao=1");
    // abrir uma chave não muda de página
    expect(comEscolhas(new URLSearchParams("pagina=3"), { chave: "cpf:1" }).get("pagina")).toBe("3");
    expect(comEscolhas(p, { tipos: [], forca: "media", circulacao: false }).toString()).toBe("x=1");
  });

  it("abre a prova no caso dela: conversa, explorador e análise", () => {
    const prova = { item: 7, conversa_id: 2 } as OndeAparece["chaves"][number]["casos"][number]["papeis"][number]["provas"][number];
    const enderecos = (p: typeof prova) => linksDaProva(p, "alfa").map((l) => l.href);
    expect(enderecos(prova)).toEqual(["/conversas/2?audio=7&caso=alfa", "/explorar?audio=7&caso=alfa", "/analise?audio=7&caso=alfa"]);
    expect(enderecos({ ...prova, conversa_id: null })).toEqual(["/explorar?audio=7&caso=alfa", "/analise?audio=7&caso=alfa"]);
    expect(enderecos({ ...prova, item: null })).toEqual(["/conversas/2?caso=alfa"]);
    expect(enderecos({ ...prova, item: null, conversa_id: null })).toEqual([]);
  });

  it("estado vazio diz o que fazer", () => {
    const { rerender } = render(<SemOQueCruzar casos={[caso("a")]} />);
    expect(screen.getByText("Você tem acesso a um caso só.")).toBeTruthy();
    rerender(<SemOQueCruzar casos={[caso("a"), caso("b", { participa: false, autorizado: false })]} />);
    expect(screen.getByText(/registre a autorização/)).toBeTruthy();
    rerender(<SemOQueCruzar casos={[caso("a"), caso("b")]} />);
    expect(screen.getByText(/marque-os na lista/)).toBeTruthy();
  });

  it("com um caso só participando, não consulta o cruzamento (cada consulta grava auditoria)", async () => {
    const get = vi.spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path === "/entre-casos/casos") return [caso("a"), caso("b", { participa: false, situacao: "sem_indice" })] as never;
      return { usuario: null } as never;
    });
    render(
      <AuthProvider>
        <EntreCasos />
      </AuthProvider>,
      { wrapper: Envoltorio },
    );
    expect(await screen.findByText("Ainda não há o que cruzar")).toBeTruthy();
    expect(get.mock.calls.map((c) => c[0])).not.toContain("/entre-casos");
  });

  it("mostra um cartão por caso", () => {
    const c: ChaveCruzada = {
      tipo: "cpf",
      chave: "52998224725",
      exibir: "529.982.247-25",
      uso: "cpf:52998224725",
      forca: "media",
      casos: ["a", "b"].map((slug) => ({
        slug,
        gravado: [],
        miniatura: null,
        papeis: [{ papel: "citado", peso: 2, itens: 1, conversas: 1, primeira: null, ultima: null, sinal: null }],
      })),
      pares: [{ casos: ["a", "b"], forca: "media", decisao: "confirmado", nota: null }],
    };
    const abrir = vi.fn();
    render(<Chave c={c} casos={[]} onAbrir={abrir} />);
    expect(screen.getAllByText("citado em mensagem")).toHaveLength(2);
    expect(screen.getByText("confirmado pelo analista: a e b")).toBeTruthy();
    fireEvent.click(screen.getByText("Ver provas"));
    expect(abrir).toHaveBeenCalledWith("cpf:52998224725");
  });

  const detalhe = (decisao: "confirmado" | null): OndeAparece => ({
    aviso: "",
    consultadas: ["cpf:52998224725"],
    casos: ["a", "b"].map((slug) => ({ slug, nome: slug.toUpperCase(), fuso: null, desatualizado: false, atualizado_em: null, chaves: 1 })),
    fora: { sem_autorizacao: [], sem_indice: [], indisponivel: [] },
    pares_mesma_extracao: [],
    chaves: [
      {
        tipo: "cpf",
        chave: "52998224725",
        exibir: "529.982.247-25",
        uso: "cpf:52998224725",
        forca: "media",
        ignorado: false,
        casos: [],
        pares: [{ casos: ["a", "b"], forca: "media", decisao, nota: null }],
      },
    ],
  });
  const abrirDetalhe = (escrita: string[]) =>
    render(
      <Detalhe chave="cpf:52998224725" casos={undefined} sugestoes={false} versao="v" escrita={new Set(escrita)} admin={false} onClose={() => undefined} />,
      { wrapper: Envoltorio },
    );

  it("decide entre dois casos, com nota", async () => {
    vi.spyOn(api, "get").mockResolvedValue(detalhe(null) as never);
    const post = vi.spyOn(api, "post").mockResolvedValue({ ok: true } as never);
    abrirDetalhe(["a", "b"]);
    fireEvent.change(await screen.findByLabelText("Nota sobre A e B"), { target: { value: " mesmo alvo " } });
    fireEvent.click(screen.getByText("Confirmar"));
    await waitFor(() =>
      expect(post).toHaveBeenCalledWith("/entre-casos/decisao", {
        casos: ["a", "b"],
        decisao: "confirmado",
        nota: "mesmo alvo",
        chave: "cpf:52998224725",
      }),
    );
  });

  it("sem escrita nos dois casos não oferece decidir", async () => {
    vi.spyOn(api, "get").mockResolvedValue(detalhe(null) as never);
    abrirDetalhe(["a"]);
    expect(await screen.findByText(/é preciso poder alterar os dois casos/)).toBeTruthy();
    expect(screen.queryByText("Confirmar")).toBeNull();
    expect(screen.queryByText("Ignorar em todos os casos")).toBeNull();
  });
});

const lado = (item: number, mais: Partial<MensagemCasada["a"]> = {}): MensagemCasada["a"] => ({
  item,
  sha256: null,
  tipo_item: "texto",
  quando: "14/11/2023 19:13",
  conversa_id: 1,
  conversa: "Grupo",
  remetente: null,
  texto: "oi",
  transcricao: null,
  apagada: false,
  tem_midia: false,
  visuais: [],
  link: `/analise?audio=${item}&caso=x`,
  fonte: null,
  ...mais,
});

describe("mensagens em comum", () => {
  const casos = [caso("a"), caso("b")];
  function Pagina({ lista = casos }: { lista?: CasoDoCruzamento[] }) {
    const [estado, setEstado] = useState<Comparando>(SEM_COMPARACAO);
    return <Mensagens casos={lista} estado={estado} onEstado={setEstado} />;
  }

  it("diz em palavras o que difere e de que lado", () => {
    const m: MensagemCasada = {
      a: lado(1, { texto: "sumiu", tem_midia: true }),
      b: lado(9, { apagada: true, texto: null }),
      diferencas: ["apagada", "sem_texto", "midia"],
    };
    expect(m.diferencas.map((d) => descreverDiferenca(d, m, "A", "B"))).toEqual(["apagada em B, conservada em A", "sem texto em B", "mídia só em A"]);
    render(
      <ul>
        <Mensagem m={m} a={{ slug: "a", nome: "A" }} b={{ slug: "b", nome: "B" }} />
      </ul>,
    );
    // o endereço leva o caso uma vez só
    expect(screen.getAllByRole("link", { name: /^Abrir em / }).map((x) => x.getAttribute("href"))).toEqual([
      "/conversas/1?audio=1&caso=a",
      "/explorar?audio=1&caso=a",
      "/analise?audio=1&caso=a",
      "/conversas/1?audio=9&caso=b",
      "/explorar?audio=9&caso=b",
      "/analise?audio=9&caso=b",
    ]);
    expect(screen.getByText("conservada")).toBeTruthy();
  });

  it("vem com os dois casos, mas só consulta quando o analista pede", async () => {
    const zeros = { apagada: 0, sem_texto: 0, texto: 0, midia: 0, transcricao: 0, qualquer: 0 };
    const get = vi.spyOn(api, "get").mockResolvedValue({
      aviso: "aviso do servidor",
      comparado: true,
      casos: casos.map((c) => ({ slug: c.slug, nome: c.nome, fuso: null, desatualizado: false, atualizado_em: null, chaves: 1 })),
      fora: { sem_autorizacao: [], sem_indice: [], indisponivel: [] },
      pares_mesma_extracao: [{ casos: ["a", "b"], motivos: ["mesmo IMEI de aparelho"] }],
      diferenca: null,
      casadas: 0,
      total: 0,
      descartadas: 2,
      diferencas: zeros,
      total_conversas: 0,
      conversas: [],
    } as never);
    render(<Pagina />, { wrapper: Envoltorio });
    expect((screen.getByLabelText("Primeiro caso") as HTMLSelectElement).value).toBe("a");
    expect((screen.getByLabelText("Segundo caso") as HTMLSelectElement).value).toBe("b");
    expect(get).not.toHaveBeenCalled();
    fireEvent.click(screen.getByText("Comparar mensagens"));
    expect(await screen.findByText("Nenhuma mensagem em comum")).toBeTruthy();
    expect(screen.getByText(/2 identificadores iguais foram descartados/)).toBeTruthy();
    expect(screen.getByText(/Mesma extração nos dois casos/)).toBeTruthy();
    expect(screen.getByText("aviso do servidor")).toBeTruthy();
    expect(get).toHaveBeenCalledTimes(1);
  });

  it("com três casos não escolhe sozinho", () => {
    render(<Pagina lista={[...casos, caso("c")]} />, { wrapper: Envoltorio });
    expect((screen.getByLabelText("Primeiro caso") as HTMLSelectElement).value).toBe("");
    expect((screen.getByText("Comparar mensagens") as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("planilha do cruzamento", () => {
  it("mostra na janela o erro do servidor", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => resposta({ detail: "Menos de dois casos participam do cruzamento." }, 400)),
    );
    render(<Planilha casos="a,b" nomes={["A", "B"]} onClose={() => undefined} />);
    fireEvent.click(screen.getByRole("button", { name: "Baixar planilha" }));
    expect(await screen.findByText("Menos de dois casos participam do cruzamento.")).toBeTruthy();
    expect(screen.getByText(/nunca entra no relatório/)).toBeTruthy();
    vi.unstubAllGlobals();
  });
});

describe("mesa do computador", () => {
  function Seletor({ aoMudar }: { aoMudar: (v: string[]) => void }) {
    const [v, setV] = useState<string[]>([]);
    const casos = [caso("a"), caso("b"), caso("c"), caso("d", { participa: false, autorizado: false, situacao: "sem_indice" })];
    return (
      <SeletorCasos
        casos={casos}
        escolhidos={v}
        onChange={(x) => {
          setV(x);
          aoMudar(x);
        }}
      />
    );
  }

  it("escolhe todos, um ou vários; só este; quem não participa fica desabilitado, com o motivo", () => {
    const mudou = vi.fn();
    render(<Seletor aoMudar={mudou} />, { wrapper: Envoltorio });
    const botao = screen.getByRole("button", { name: "Casos: todos (3)" });
    fireEvent.click(botao);
    const opcao = (nome: string) => screen.getByRole("option", { name: new RegExp(`^${nome}`) }) as HTMLButtonElement;
    expect(opcao("D").disabled).toBe(true);
    expect(screen.getByText("sem autorização · sem índice")).toBeTruthy();
    expect(screen.getByText("registrar autorização").getAttribute("href")).toBe("/caso?caso=d");
    expect(screen.getByText("indexar")).toBeTruthy();
    expect(screen.getByText("Atualizar índices (4)")).toBeTruthy();
    fireEvent.click(opcao("C"));
    fireEvent.click(opcao("A"));
    expect(mudou).toHaveBeenLastCalledWith(["a", "c"]);
    expect(botao.textContent).toContain("Casos: 2 de 3");
    expect(screen.getByText("Atualizar índices (2)")).toBeTruthy();
    fireEvent.click(opcao("B")); // todos marcados é o mesmo que nenhum
    expect(mudou).toHaveBeenLastCalledWith([]);
    fireEvent.click(screen.getByRole("button", { name: "Só B" }));
    expect(mudou).toHaveBeenLastCalledWith(["b"]);
    expect(screen.queryByRole("listbox")).toBeNull();
    fireEvent.click(botao);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("listbox")).toBeNull();
  });

  it("lê os casos e a força dos links novos e antigos", () => {
    const de = (q: string) => casosEscolhidos(lerEscolhas(new URLSearchParams(q)), ["a", "b", "c"]);
    expect(de("")).toEqual([]);
    expect(de("casos=c,a")).toEqual(["a", "c"]);
    expect(de("casos=a,b,c")).toEqual([]);
    expect(de("casos=zeta")).toEqual([]);
    expect(de("fora=b")).toEqual(["a", "c"]);
    expect(lerEscolhas(new URLSearchParams()).forcas).toEqual(["forte", "media"]);
    expect(lerEscolhas(new URLSearchParams("forca=forte")).forcas).toEqual(["forte"]);
    expect(lerEscolhas(new URLSearchParams("forca=fraca")).forcas).toEqual(["forte", "media", "fraca"]);
    const p = comEscolhas(new URLSearchParams("forca=forte&pagina=2"), { forcas: ["fraca"] });
    expect(p.toString()).toBe("forcas=fraca");
    // o padrão e nenhuma força marcada não aparecem na URL
    expect(comEscolhas(p, { forcas: ["media", "forte"] }).toString()).toBe("");
    expect(comEscolhas(p, { forcas: [] }).toString()).toBe("");
    expect(comEscolhas(new URLSearchParams("fora=b&pagina=4"), { casos: ["a"], fora: [] }).toString()).toBe("casos=a");
  });

  const chaves = (n: number, casos: string[]): CruzamentoEntreCasos => ({
    aviso: "",
    casos: casos.map((s) => ({ slug: s, nome: s.toUpperCase(), fuso: null, desatualizado: false, atualizado_em: null, chaves: 1 })),
    fora: { sem_autorizacao: [], sem_indice: [], indisponivel: [] },
    pares_mesma_extracao: [],
    total: n,
    totais: { fraca: 0, media: n, forte: 0 },
    ocultos: { servico: 0, circulacao: 0 },
    limite: 100,
    offset: 0,
    chaves: Array.from({ length: n }, (_, i) => ({
      tipo: "cpf",
      chave: `${i}`,
      exibir: `CPF ${i}`,
      uso: `cpf:${i}`,
      forca: "media",
      casos: casos.slice(0, 2).map((slug) => ({
        slug,
        gravado: [],
        miniatura: null,
        papeis: [
          { papel: "agenda", peso: 1, itens: 0, conversas: 0, primeira: null, ultima: null, sinal: null },
          { papel: "conversa", peso: 2, itens: 1, conversas: 1, primeira: null, ultima: null, sinal: null },
        ],
      })),
      pares: [],
    })),
  });

  it("dá uma coluna por caso até quatro; com mais, uma etiqueta por caso", () => {
    const tabela = (casos: string[]) => (
      <Tabela r={chaves(1, casos)} casos={casos.map((s) => caso(s))} e={lerEscolhas(new URLSearchParams())} mudar={() => undefined} />
    );
    const { rerender } = render(tabela(["a", "b", "c"]));
    const titulos = () => screen.getAllByRole("columnheader").map((x) => x.textContent);
    expect(titulos()).toEqual(["1", "Dado em comum", "Força", "A", "B", "C", "Decisão"]);
    expect(screen.getByRole("columnheader", { name: "Força" }).getAttribute("aria-sort")).toBe("descending");
    expect(screen.getAllByText("conversou com")).toHaveLength(2); // o papel mais forte de cada caso
    expect(screen.queryByText("na agenda")).toBeNull();
    rerender(tabela(["a", "b", "c", "d", "e"]));
    expect(titulos()).toEqual(["1", "Dado em comum", "Força", "Aparece em", "Decisão"]);
  });

  it("as setas só movem o cursor: provas, que vão para a auditoria, só com clique ou Enter", () => {
    const mudar = vi.fn();
    render(<Tabela r={chaves(3, ["a", "b"])} casos={[caso("a"), caso("b")]} e={lerEscolhas(new URLSearchParams())} mudar={mudar} />);
    const linhas = screen.getAllByRole("row").slice(1);
    linhas[0].focus();
    fireEvent.keyDown(linhas[0], { key: "ArrowDown" });
    fireEvent.keyDown(linhas[1], { key: "ArrowDown" });
    fireEvent.keyDown(linhas[2], { key: "ArrowUp" });
    expect(document.activeElement).toBe(linhas[1]);
    expect(linhas.map((l) => l.tabIndex)).toEqual([-1, 0, -1]);
    expect(mudar).not.toHaveBeenCalled();
    fireEvent.keyDown(linhas[1], { key: "Enter" });
    expect(mudar).toHaveBeenCalledWith({ chave: "cpf:1" });
    fireEvent.click(linhas[2]);
    expect(mudar).toHaveBeenLastCalledWith({ chave: "cpf:2" });
  });

  const DIA = 86_400;
  const BASE = 1_700_000_000;
  const comMatriz = (): CruzamentoEntreCasos => {
    const r = chaves(2, ["a", "b", "c"]);
    const papel = (primeira: number | null, ultima: number | null) => ({
      papel: "conversa",
      peso: 2,
      itens: 1,
      conversas: 1,
      primeira,
      ultima,
      sinal: null,
    });
    r.chaves[0].casos = [
      { slug: "a", gravado: [], miniatura: null, papeis: [papel(BASE + 25 * DIA, BASE + 50 * DIA)] },
      { slug: "b", gravado: [], miniatura: null, papeis: [papel(BASE - 1000 * DIA, BASE + 100 * DIA)] },
    ];
    r.periodo = { inicio: BASE, fim: BASE + 100 * DIA, primeira: BASE - 1000 * DIA, ultima: BASE + 100 * DIA };
    r.matriz = [
      { casos: ["a", "b"], n: 2, tipos: [{ valor: "cpf", n: 2 }] },
      { casos: ["a", "c"], n: 1, tipos: [{ valor: "telefone", n: 1 }] },
    ];
    return r;
  };

  it("matriz: simétrica, diagonal vazia, e o número leva ao par na tabela", () => {
    const onPar = vi.fn();
    render(<Matriz r={comMatriz()} casos={["a", "b", "c"].map((s) => caso(s))} foco={undefined} onPar={onPar} />);
    const [grade, porTipo] = screen.getAllByRole("table");
    const celulas = [...grade.querySelectorAll("tbody tr")].map((tr) => [...tr.querySelectorAll("td")].map((td) => td.textContent));
    expect(celulas).toEqual([
      ["", "2", "1"],
      ["2", "", "0"],
      ["1", "0", ""],
    ]);
    fireEvent.click(within(grade).getAllByRole("button", { name: "A e C: 1 em comum" })[1]);
    expect(onPar).toHaveBeenLastCalledWith(["a", "c"]);
    expect(porTipo.querySelectorAll("tbody tr")).toHaveLength(2);
    fireEvent.click(within(porTipo).getByRole("button", { name: "A e B, CPF: 2 em comum" }));
    expect(onPar).toHaveBeenLastCalledWith(["a", "b"], "cpf");
  });

  it("ligações: um número por par, linha mais grossa com mais dados; o par e o caso respondem ao clique", () => {
    const onPar = vi.fn();
    const onCaso = vi.fn();
    const r = comMatriz();
    r.casos = chaves(0, ["a", "b", "c", "d"]).casos;
    const casos = ["a", "b", "c", "d"].map((s) => caso(s));
    const { container } = render(<Ligacoes r={r} casos={casos} foco={undefined} onPar={onPar} onCaso={onCaso} />);
    expect([...container.querySelectorAll("[data-par]")].map((x) => x.textContent)).toEqual(["2", "1"]);
    const linha = (par: string) => container.querySelectorAll(`[data-linha="${par}"] line`);
    const espessura = (par: string) => Number(linha(par)[0].getAttribute("stroke-width"));
    expect(espessura("a,b")).toBeGreaterThan(espessura("a,c"));
    const numero = screen.getByRole("button", { name: "A e C: 1 em comum" });
    expect(numero.getAttribute("title")).toContain("Telefone: 1");
    fireEvent.click(numero);
    expect(onPar).toHaveBeenLastCalledWith(["a", "c"]);
    fireEvent.click(linha("a,b")[1]);
    expect(onPar).toHaveBeenLastCalledWith(["a", "b"]);
    const no = (slug: string) => container.querySelector<HTMLButtonElement>(`[data-no="${slug}"]`)!;
    fireEvent.mouseEnter(no("b"));
    expect(screen.getByRole("button", { name: "A e C: 1 em comum" }).className).toContain("opacity-15");
    expect(screen.getByRole("button", { name: "A e B: 2 em comum" }).className).not.toContain("opacity-15");
    fireEvent.click(no("b"));
    expect(onCaso).toHaveBeenLastCalledWith("b");
    expect([no("d").disabled, no("d").title]).toEqual([true, "D: nada em comum com os outros com esses filtros"]);
    fireEvent.click(no("d"));
    expect(onCaso).toHaveBeenCalledTimes(1);
  });

  it("linha do tempo: posição pela data, corte na borda, período inteiro e sem data", () => {
    const mudar = vi.fn();
    const r = comMatriz();
    const { container } = render(<LinhaTempo r={r} casos={[caso("a"), caso("b")]} e={lerEscolhas(new URLSearchParams())} mudar={mudar} />);
    const linhas = screen.getAllByRole("row").slice(1);
    const trecho = (slug: string) => linhas[0].querySelector<HTMLElement>(`[data-barra="${slug}"]`)!;
    const barra = (slug: string) => trecho(slug).querySelector<HTMLElement>("span.rounded-full")!;
    expect([barra("a").style.left, barra("a").style.width]).toEqual(["25%", "25%"]);
    expect([barra("b").style.left, barra("b").style.width]).toEqual(["0%", "100%"]);
    expect(trecho("b").querySelector('[data-corte="antes"]')).toBeTruthy();
    expect(trecho("b").querySelector('[data-corte="depois"]')).toBeNull();
    expect(trecho("a").title).toContain("A: conversou com · ");
    expect(linhas[1].textContent).toContain("sem data: A, B");
    expect(container.querySelectorAll("[data-marca]").length).toBeGreaterThan(1);
    fireEvent.click(screen.getByRole("button", { name: "Período inteiro" }));
    expect(trecho("b").querySelector("[data-corte]")).toBeNull();
    expect(parseFloat(barra("a").style.left)).toBeGreaterThan(90);
    fireEvent.change(screen.getByLabelText("Ordem"), { target: { value: "primeira" } });
    expect(mudar).toHaveBeenLastCalledWith({ ordenar: "primeira", direcao: null });
    mudar.mockClear();
    linhas[0].focus();
    fireEvent.keyDown(linhas[0], { key: "ArrowDown" });
    expect(document.activeElement).toBe(linhas[1]);
    expect(mudar).not.toHaveBeenCalled();
    fireEvent.keyDown(linhas[1], { key: "Enter" });
    expect(mudar).toHaveBeenCalledWith({ chave: "cpf:1" });
  });

  it("eixo em dias, meses ou anos conforme a duração", () => {
    const de = Date.UTC(2023, 0, 10, 12) / 1000;
    const rotulos = (dias: number) => marcas(de, de + dias * DIA, "America/Sao_Paulo").map((m) => m.rotulo);
    expect(rotulos(5)).toEqual(["11/01/23", "12/01/23", "13/01/23", "14/01/23", "15/01/23"]);
    expect(rotulos(200)).toEqual(["fev/2023", "mar/2023", "abr/2023", "mai/2023", "jun/2023", "jul/2023"]);
    expect(rotulos(365 * 10)).toEqual(["2024", "2026", "2028", "2030", "2032"]);
    // a marca é a meia-noite do fuso do caso
    expect(marcas(de, de + 5 * DIA, "America/Sao_Paulo")[0].t).toBe(Date.UTC(2023, 0, 11, 3) / 1000);
  });

  function Endereco() {
    return <output data-testid="url">{useLocation().search}</output>;
  }
  const pagina = async (url: string, participantes = ["a", "b", "c"]) => {
    const get = vi.spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path === "/entre-casos/casos") return participantes.map((s) => caso(s)) as never;
      if (path === "/entre-casos") return comMatriz() as never;
      return { usuario: null } as never;
    });
    render(
      <Envoltorio url={url}>
        <AuthProvider>
          <EntreCasos />
          <Endereco />
        </AuthProvider>
      </Envoltorio>,
    );
    const consultas = () => get.mock.calls.filter((c) => c[0] === "/entre-casos").length;
    return { get, consultas, url: () => new URLSearchParams(screen.getByTestId("url").textContent ?? "") };
  };

  it("trocar entre tabela, matriz, ligações e linha do tempo não cruza de novo; o número escolhe o par", async () => {
    const p = await pagina("/?tipos=cpf");
    await screen.findByText("CPF 1");
    fireEvent.click(aba("matriz"));
    expect(screen.getByRole("table", { name: "Matriz de casos" })).toBeTruthy();
    expect(screen.getByRole("group", { name: "Tipo de dado" })).toBeTruthy();
    expect(document.querySelector("input[type=checkbox]")).toBeNull();
    expect(p.url().get("ver")).toBe("matriz");
    fireEvent.click(aba("ligacoes"));
    expect(p.url().get("ver")).toBe("ligacoes");
    expect(screen.getByRole("button", { name: "A e B: 2 em comum" })).toBeTruthy();
    fireEvent.click(aba("tempo"));
    expect(screen.getByRole("table", { name: "Linha do tempo" })).toBeTruthy();
    expect(screen.getByRole("region", { name: "Provas lado a lado" })).toBeTruthy();
    fireEvent.click(aba("chaves"));
    expect(p.url().get("ver")).toBeNull();
    fireEvent.click(aba("matriz"));
    expect(p.consultas()).toBe(1);
    expect(p.url().get("ver")).toBe("matriz");
    fireEvent.click(screen.getAllByRole("button", { name: "A e B: 2 em comum" })[0]);
    expect([p.url().get("casos"), p.url().get("ver"), p.url().get("tipos")]).toEqual(["a,b", null, "cpf"]);
    await waitFor(() => expect(p.get.mock.calls.at(-1)?.[1]).toMatchObject({ casos: "a,b", tipos: "cpf", offset: 0 }));
    expect(p.consultas()).toBe(2);
  });

  it("par que é o conjunto inteiro dos participantes fica como todos, sem cruzar de novo", async () => {
    const p = await pagina("/?ver=matriz", ["a", "b"]);
    fireEvent.click((await screen.findAllByRole("button", { name: "A e B: 2 em comum" }))[0]);
    expect([p.url().get("casos"), p.url().get("ver")]).toEqual([null, null]);
    expect(screen.getByRole("table")).toBeTruthy();
    expect(p.consultas()).toBe(1);
  });

  it("nas ligações, o clique num caso vira o foco na tabela", async () => {
    const p = await pagina("/?ver=ligacoes");
    fireEvent.click(await screen.findByRole("button", { name: "B: ver só o que este caso tem em comum" }));
    expect([p.url().get("casos"), p.url().get("ver")]).toEqual(["b", null]);
    await waitFor(() => expect(p.get.mock.calls.at(-1)?.[1]).toMatchObject({ foco: "b" }));
  });

  it("no telefone, o link da matriz mostra as chaves em comum", async () => {
    vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener: () => undefined, removeEventListener: () => undefined }));
    await pagina("/?ver=matriz");
    expect(await screen.findByText("CPF 1")).toBeTruthy();
    expect(screen.getByText("Chaves em comum").getAttribute("aria-pressed")).toBe("true");
    expect(screen.queryByText("Matriz")).toBeNull();
    vi.unstubAllGlobals();
  });

  it("o filtro é uma linha clicável, sem caixa de marcar, e Limpar filtros volta ao padrão", async () => {
    const com = { ...comMatriz(), facetas: { tipos: [{ valor: "cpf", n: 2 }], forcas: [], papeis: [], decisoes: [] } };
    const get = vi.spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path === "/entre-casos/casos") return [caso("a"), caso("b")] as never;
      if (path === "/entre-casos") return com as never;
      if (path === "/entre-casos/chave") return { ...com, chaves: [] } as never;
      return { usuario: null } as never;
    });
    render(
      <Envoltorio url="/?chave=cpf:1">
        <AuthProvider>
          <EntreCasos />
          <Endereco />
        </AuthProvider>
      </Envoltorio>,
    );
    const url = () => new URLSearchParams(screen.getByTestId("url").textContent ?? "");
    const tipo = await screen.findByRole("button", { name: /^CPF/ });
    expect(screen.queryByRole("button", { name: /Limpar filtro/ })).toBeNull();
    fireEvent.click(tipo);
    expect([url().get("tipos"), url().get("chave")]).toEqual(["cpf", "cpf:1"]);
    // mudar as sugestões fecha a chave aberta: as provas só se leem de novo a pedido
    fireEvent.click(screen.getByRole("button", { name: "Sugestões não confirmadas" }));
    expect([url().get("sugestoes"), url().get("chave")]).toEqual(["1", null]);
    fireEvent.click(screen.getByRole("button", { name: "Limpar filtros (2)" }));
    expect([url().get("tipos"), url().get("sugestoes")]).toEqual([null, null]);
    expect(get).toHaveBeenCalled();
  });

  it("na página, um caso marcado vira foco e só abre provas quem pede", async () => {
    const get = vi.spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path === "/entre-casos/casos") return [caso("a"), caso("b"), caso("c")] as never;
      if (path === "/entre-casos") return chaves(2, ["a", "b", "c"]) as never;
      return { usuario: null } as never;
    });
    render(
      <AuthProvider>
        <EntreCasos />
      </AuthProvider>,
      { wrapper: Envoltorio },
    );
    expect(await screen.findByText("Clique numa linha para ver as provas de cada caso")).toBeTruthy();
    await screen.findByText("CPF 1");
    fireEvent.click(screen.getByRole("button", { name: "Casos: todos (3)" }));
    fireEvent.click(screen.getByRole("button", { name: "Só B" }));
    await waitFor(() => expect(get.mock.calls.at(-1)?.[1]).toMatchObject({ foco: "b", casos: undefined, forcas: "forte,media", facetas: true }));
    expect(get.mock.calls.map((c) => c[0])).not.toContain("/entre-casos/chave");
  });
});

describe("miniaturas", () => {
  const anexo = (id: number, tipo: string, nome: string) => ({ id, tipo, nome, sha256: null });
  const prova = (anexos: ReturnType<typeof anexo>[]): Prova => ({
    item: 7,
    sha256: null,
    tipo_item: "imagem",
    quando: null,
    conversa_id: null,
    conversa: null,
    remetente: null,
    trecho: null,
    origem: null,
    anexos,
    visuais: anexos.map((a) => a.id),
    link: null,
    fonte: null,
    registro: null,
  });
  const fontes = () => [...document.querySelectorAll("img, video")].map((x) => x.getAttribute("src"));

  it("na tabela, a imagem vem do primeiro caso que a tem; se falhar, fica o ícone e o original não é pedido", () => {
    const r: ChaveCruzada = {
      tipo: "arquivo",
      chave: "AB",
      exibir: "AB",
      uso: "arquivo:AB",
      forca: "media",
      casos: [
        { slug: "a", gravado: ["foto.jpg"], miniatura: null, papeis: [] },
        { slug: "b", gravado: [], miniatura: 5, papeis: [] },
      ],
      pares: [],
    };
    const { container } = render(<DadoDaChave c={r} />);
    expect(fontes()).toEqual(["/api/anexos/5/miniatura?caso=b"]);
    fireEvent.error(container.querySelector("img")!);
    expect(container.querySelector("[data-sem-miniatura]")).toBeTruthy();
    expect(fontes()).toEqual([]);
  });

  it("na prova, mostra até quatro no caso dela e só pede o original ao ampliar; Escape fecha", () => {
    render(
      <ul>
        <UmaProva p={prova([1, 2, 3, 4, 5].map((i) => anexo(i, "imagem", `f${i}.jpg`)))} slug="b" nomeDoCaso="B" />
      </ul>,
    );
    expect(fontes()).toEqual([1, 2, 3, 4].map((i) => `/api/anexos/${i}/miniatura?caso=b`));
    fireEvent.click(screen.getByRole("button", { name: "Ver mais 1 anexos" }));
    expect(fontes()).toHaveLength(5);
    fireEvent.click(screen.getByRole("button", { name: "Ampliar f1.jpg" }));
    expect(screen.getByText("f1.jpg · #7 · B")).toBeTruthy();
    expect(screen.getByRole("img", { name: "f1.jpg" }).getAttribute("src")).toBe("/api/anexos/1/arquivo?caso=b");
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByText("f1.jpg · #7 · B")).toBeNull();
  });

  it("na imagem, o zoom anda de 25 em 25 por botão e tecla, sem pedir o original de novo", () => {
    render(
      <ul>
        <UmaProva p={prova([anexo(1, "imagem", "f.jpg")])} slug="b" />
      </ul>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Ampliar f.jpg" }));
    const img = screen.getByRole("img", { name: "f.jpg" });
    Object.defineProperty(img, "naturalWidth", { value: 800 });
    fireEvent.load(img);
    const barra = within(screen.getByRole("toolbar", { name: "Zoom da imagem" }));
    const botao = (name: string) => barra.getByRole("button", { name });
    expect(botao("Largura").getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(botao("Aumentar"));
    expect(barra.getByRole("status").textContent).toBe("125%");
    expect(img.style.width).toBe("1000px");
    for (let i = 0; i < 20; i++) fireEvent.keyDown(document, { key: "+" });
    expect(barra.getByRole("status").textContent).toBe("400%");
    expect(botao("Aumentar").hasAttribute("disabled")).toBe(true);
    for (let i = 0; i < 20; i++) fireEvent.keyDown(document, { key: "-" });
    expect(img.style.width).toBe("200px");
    expect(botao("Diminuir").hasAttribute("disabled")).toBe(true);
    fireEvent.click(botao("Inteira"));
    expect(img.style.width).toBe("");
    expect(screen.getByRole("img", { name: "f.jpg" })).toBe(img);
    expect(img.getAttribute("src")).toBe("/api/anexos/1/arquivo?caso=b");
  });

  it("vídeo toca no caso dele; PDF mostra a capa e o link; figurinha é o próprio arquivo", () => {
    render(
      <ul>
        <UmaProva p={prova([anexo(1, "video", "v.mp4"), anexo(2, "documento", "d.pdf"), anexo(3, "figurinha", "s.webp")])} slug="b" />
      </ul>,
    );
    const ampliar = (nome: string) => fireEvent.click(screen.getByRole("button", { name: `Ampliar ${nome}` }));
    const fechar = () => fireEvent.click(screen.getByRole("button", { name: "Fechar" }));
    ampliar("v.mp4");
    expect(document.querySelector("video")!.getAttribute("src")).toBe("/api/anexos/1/video/arquivo?caso=b");
    fechar();
    ampliar("d.pdf");
    expect(screen.getByRole("link", { name: /Abrir o arquivo/ }).getAttribute("href")).toBe("/api/anexos/2/arquivo?caso=b");
    fechar();
    ampliar("s.webp");
    expect(screen.getByRole("img", { name: "s.webp" }).getAttribute("src")).toBe("/api/anexos/3/arquivo?caso=b");
  });

  it("prova sem anexo com miniatura fica como antes", () => {
    const { container } = render(
      <ul>
        <UmaProva p={prova([])} slug="b" />
      </ul>,
    );
    expect(container.querySelector("img, button")).toBeNull();
  });
});
