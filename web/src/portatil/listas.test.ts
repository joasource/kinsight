import { describe, expect, it } from "vitest";
import type { IdentificadorCitado, ListaIdentificadores } from "@/api/types";
import {
  type TabelaExplorador,
  casaTexto,
  dataLocal,
  duracaoCurta,
  filtrarApagados,
  filtrarContatos,
  filtrarFatos,
  filtrarFios,
  filtrarIdentificadores,
  filtrarLigacoes,
  filtrarLinha,
} from "./listas";

const i = (o: Partial<IdentificadorCitado>): IdentificadorCitado => ({
  tipo: "telefone",
  valor_norm: "5527999990001",
  exibir: "+55 (27) 99999-0001",
  exemplo: "27 99999-0001",
  itens: 3,
  conversas: 1,
  fontes: 1,
  fontes_ids: [1],
  so_servico: false,
  primeira: null,
  ultima: null,
  decisao: null,
  nota: null,
  ligacoes: [],
  ligacoes_total: 0,
  ...o,
});
const lista: ListaIdentificadores = {
  total: 4,
  cortado: false,
  ocultos_servico: 0,
  por_tipo: {},
  situacao: { com_texto: 9, lidos: 9, pendentes: 0, ocorrencias: 4 },
  rotulos: { telefone: "Telefone", cpf: "CPF", email: "E-mail" },
  identificadores: [
    i({ fontes: 2, conversas: 2, ligacoes_total: 1 }),
    i({ tipo: "cpf", valor_norm: "12345678909", exibir: "123.456.789-09", exemplo: "123.456.789-09", decisao: "confirmado" }),
    i({ tipo: "email", valor_norm: "a@b.com", exibir: "a@b.com", exemplo: "A@B.com", so_servico: true }),
    i({ tipo: "cpf", valor_norm: "98765432100", exibir: "987.654.321-00", exemplo: "98765432100", decisao: "descartado" }),
  ],
};
const f = (q: string) => filtrarIdentificadores(lista, new URLSearchParams(q));

describe("filtrarIdentificadores", () => {
  it("padrão: esconde os de serviço e diz quantos", () => {
    const r = f("");
    expect(r.identificadores).toHaveLength(3);
    expect(r.ocultos_servico).toBe(1);
    expect(r.por_tipo).toEqual({ telefone: 1, cpf: 2 });
    expect(f("servico=true").ocultos_servico).toBe(0);
    expect(f("servico=true").identificadores).toHaveLength(4);
  });
  it("tipo, decisão, onde aparece e ligados", () => {
    expect(f("tipos=cpf").total).toBe(2);
    expect(f("decisao=pendente").total).toBe(1);
    expect(f("decisao=confirmado").identificadores[0].valor_norm).toBe("12345678909");
    expect(f("min_fontes=2").total).toBe(1);
    expect(f("min_conversas=2").total).toBe(1);
    expect(f("ligados=true").total).toBe(1);
  });
  it("busca pelo valor como aparece e só pelos dígitos", () => {
    expect(f("q=a@b").total).toBe(0); // o de serviço fica oculto
    expect(f("q=a@b&servico=true").total).toBe(1);
    expect(f("q=123.456").total).toBe(1);
    expect(f("q=99999").total).toBe(1);
  });
  it("limite corta e avisa", () => {
    const r = f("limite=1");
    expect(r.identificadores).toHaveLength(1);
    expect(r.cortado).toBe(true);
    expect(r.total).toBe(3);
  });
});

describe("filtrarFatos e filtrarLinha", () => {
  const fato = (o: Record<string, unknown>) =>
    ({
      id: 1,
      tipo: "transacao",
      descricao: "Pagamento de R$ 5.000",
      valor: "5 mil",
      valor_num: 5000,
      trecho: "vou pagar",
      partes: [{ texto: "Paulo" }],
      estado: "sugerido",
      ...o,
    }) as never;
  const lista = {
    itens: [fato({}), fato({ id: 2, tipo: "evento", descricao: "Encontro", valor: null, valor_num: null, trecho: null, partes: [], estado: "confirmado" })],
    total: 2,
    soma_valores: 5000,
  };
  it("fatos: tipo, estado, busca (descrição, valor, trecho e partes) e soma refeita", () => {
    expect(filtrarFatos(lista, new URLSearchParams("tipo=evento")).total).toBe(1);
    expect(filtrarFatos(lista, new URLSearchParams("estado=confirmado")).itens[0].descricao).toBe("Encontro");
    expect(filtrarFatos(lista, new URLSearchParams("busca=paulo")).total).toBe(1);
    expect(filtrarFatos(lista, new URLSearchParams("busca=5 mil")).soma_valores).toBe(5000);
    expect(filtrarFatos(lista, new URLSearchParams("tipo=evento")).soma_valores).toBeNull();
    expect(filtrarFatos(lista, new URLSearchParams("estado=descartado")).total).toBe(0);
  });
  const ev = (o: Record<string, unknown>) => ({ tipo: "fato", subtipo: "transacao", estado: "sugerido", id: 1, ...o }) as never;
  const linha = { itens: [ev({}), ev({ subtipo: "evento", estado: "confirmado" }), ev({ tipo: "audio", subtipo: null, estado: null })], total: 3 };
  it("linha do tempo: tipos só para fatos, itens de relevância alta e só confirmados", () => {
    expect(filtrarLinha(linha, new URLSearchParams("")).total).toBe(3);
    expect(filtrarLinha(linha, new URLSearchParams("audios=false")).total).toBe(2);
    expect(filtrarLinha(linha, new URLSearchParams("tipos=evento")).total).toBe(2); // o fato de evento e o item
    expect(filtrarLinha(linha, new URLSearchParams("so_confirmados=true")).total).toBe(2); // o confirmado e o item
  });
});

describe("filtrarFios", () => {
  const fio = (o: Record<string, unknown>) => ({ id: 1, situacao: "aberto", estado: "pendente", ...o }) as never;
  const lista = { itens: [fio({}), fio({ id: 2, situacao: "encerrado" }), fio({ id: 3, estado: "descartado" }), fio({ id: 4, estado: "acompanhar" })] };
  it("sem decisão pedida, os descartados ficam de fora; com ela, só a decisão", () => {
    expect(filtrarFios(lista, new URLSearchParams("")).itens.map((f) => f.id)).toEqual([1, 2, 4]);
    expect(filtrarFios(lista, new URLSearchParams("estado=descartado")).itens.map((f) => f.id)).toEqual([3]);
    expect(filtrarFios(lista, new URLSearchParams("situacao=aberto&estado=acompanhar")).itens.map((f) => f.id)).toEqual([4]);
    expect(filtrarFios(lista, new URLSearchParams("situacao=encerrado")).itens.map((f) => f.id)).toEqual([2]);
  });
});

describe("contatos, ligações e apagados", () => {
  const nomes = { "1": "Contato Um" };
  const lig = (o: Record<string, unknown>) =>
    ({ id: 1, conversa_id: 1, ts: null, app: "whatsapp", de_titular: 1, parte: "Fulana", texto: "Ligação feita", ...o }) as never;
  const ligs = [lig({}), lig({ id: 2, de_titular: 0, app: "telefone", parte: "+55 27 99999-1234" }), lig({ id: 3, de_titular: null, conversa_id: null })];
  it("ligações: direção, aplicativo e busca por nome, número ou conversa", () => {
    const f = (o: object) => filtrarLigacoes(ligs, { q: "", direcao: "todas", app: "", nomes, ...o }).map((l) => l.id);
    expect(f({})).toEqual([1, 2, 3]);
    expect(f({ direcao: "feitas" })).toEqual([1]);
    expect(f({ direcao: "recebidas" })).toEqual([2]);
    expect(f({ app: "telefone" })).toEqual([2]);
    expect(f({ q: "9999-1234" })).toEqual([2]);
    expect(f({ q: "99991234" })).toEqual([2]);
    expect(f({ q: "contato um" })).toEqual([1, 2]);
  });
  it("apagados: tipo, como e busca na prévia", () => {
    const itens = [
      { id: 1, tipo: "texto", como: "apagado", previa: "Vou pagar amanhã", remetente: "Ana", conversa_id: 1 },
      { id: 2, tipo: "imagem", como: "recuperado", previa: null, remetente: null, conversa_id: null },
    ] as never;
    const f = (o: object) => filtrarApagados(itens, { q: "", tipo: "", como: "", nomes, ...o }).map((a) => a.id);
    expect(f({ tipo: "imagem" })).toEqual([2]);
    expect(f({ como: "apagado" })).toEqual([1]);
    expect(f({ q: "AMANHA" })).toEqual([1]);
  });
  it("contatos: app e busca por nome ou valor de identificador", () => {
    const itens = [
      { id: 1, app: "telefone", nome: "João da Silva", grupo: null, ids: [{ tipo: "telefone", valor: "+55 27 91111-1111", categoria: null }] },
      { id: 2, app: "whatsapp", nome: "Maria", grupo: "Família", ids: [{ tipo: "email", valor: "maria@x.com", categoria: null }] },
    ] as never;
    expect(filtrarContatos(itens, { q: "joao", app: "" }).map((c) => c.id)).toEqual([1]);
    expect(filtrarContatos(itens, { q: "27911111111", app: "" }).map((c) => c.id)).toEqual([1]);
    expect(filtrarContatos(itens, { q: "911111111", app: "" }).map((c) => c.id)).toEqual([1]);
    expect(filtrarContatos(itens, { q: "familia", app: "whatsapp" }).map((c) => c.id)).toEqual([2]);
    expect(filtrarContatos(itens, { q: "", app: "whatsapp" })).toHaveLength(1);
  });
  it("formatos de data e duração", () => {
    expect(dataLocal("2024-03-10 09:02:00")).toBe("10/03/2024 09:02");
    expect(dataLocal(null)).toBe("—");
    expect(duracaoCurta(155)).toBe("2 min 35 s");
    expect(duracaoCurta(3725)).toBe("1 h 02 min 05 s");
    expect(duracaoCurta(7)).toBe("7 s");
  });
});

describe("casaTexto (busca do pacote, plano B sem índice)", () => {
  // Só `busca` e `mascaras` entram na conta.
  const t = { busca: ["pagamento da obra", "pagamento feito", "casa branca"], mascaras: new Map() } as unknown as TabelaExplorador;
  const ids = (q: string) => [0, 1, 2].filter((i) => casaTexto(t, i, q));
  it("usa a gramática única: acento/caixa, OU, aspas e NÃO em maiúsculas", () => {
    expect(ids("PAGAMENT")).toEqual([0, 1]);
    expect(ids("pagament NÃO obra")).toEqual([1]);
    expect(ids("pagament -obra")).toEqual([1]);
    expect(ids("obra OU casa")).toEqual([0, 2]);
    expect(ids('"casa branca"')).toEqual([2]);
  });
  it("não em minúsculas é palavra comum e termo de 1 letra não restringe", () => {
    expect(ids("pagamento não")).toEqual([]);
    expect(ids("x")).toEqual([0, 1, 2]);
  });
});
