// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "@/api/client";
import type { CasoDoCruzamento, ChaveCruzada, CruzamentoEntreCasos, MensagemCasada, OndeAparece } from "@/api/types";
import { AuthProvider } from "@/lib/auth";
import { Envoltorio, resposta } from "@/test/util";
import EntreCasos, { SemOQueCruzar } from "./EntreCasos";
import { casosEscolhidos, comEscolhas, emPalavras, lerEscolhas, resumoDoPapel } from "./entreCasos/comum";
import { Detalhe, linksDaProva } from "./entreCasos/Detalhe";
import { Chave } from "./entreCasos/Lista";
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
    expect(titulos()).toEqual(["Dado em comum", "Força", "A", "B", "C", "Decisão"]);
    expect(screen.getByRole("columnheader", { name: "Força" }).getAttribute("aria-sort")).toBe("descending");
    expect(screen.getAllByText("conversou com")).toHaveLength(2); // o papel mais forte de cada caso
    expect(screen.queryByText("na agenda")).toBeNull();
    rerender(tabela(["a", "b", "c", "d", "e"]));
    expect(titulos()).toEqual(["Dado em comum", "Força", "Aparece em", "Decisão"]);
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
