// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import type { CaixasEmail, FioAbertoEmail, ListaMarcadores, MensagemEmail } from "@/api/types";
import { esquecerMarcasEmMemoria } from "./persistencia/marcasArmazenadas";
import { aplicarMarcadores, criarMarcadorLocal, esquecerEstadoLocal } from "./servidor/revisaoLocal";
import { alvoDasMarcas, analisarBusca, buscaVazia, dia, fioDaCategoria, localizar, mensagemPassa, responderEmails, type FioDoPacote } from "./emails";

const msg = (o: Partial<MensagemEmail>): MensagemEmail =>
  ({
    id: 1,
    conta_id: 1,
    fonte_id: 1,
    ts_utc: "2024-02-10T12:00:00Z",
    assunto: "Contrato novo",
    de: "joao@exemplo.com",
    de_nome: "João Silva",
    de_titular: false,
    para: ["maria@exemplo.com"],
    cc: [],
    cco: ["oculto@exemplo.com"],
    rotulos: ["Important"],
    marcadores: [],
    texto: "Segue o contrato assinado.",
    anexos: [],
    copias: [{ id: 1, conta_id: 1, fonte_id: 1 }],
    ...o,
  }) as MensagemEmail;
const contas = [{ id: 1, numero: "joao.conta", email: "joao@exemplo.com", rotulo: "Pessoal", n: 1 }];

describe("busca de e-mails no pacote (a mesma de emails/busca.py)", () => {
  it("lê operadores, aspas, datas e termos livres", () => {
    const b = analisarBusca('de:joao assunto:"Contrato novo" tem:anexo depois:01/02/2024 antes:2024-03-01 rotulo:x palavra "duas partes"');
    expect([b.de, b.assunto, b.temAnexo, b.depois, b.antes, b.rotulo]).toEqual([["joao"], ["Contrato novo"], true, "2024-02-01", "2024-03-01", ["x"]]);
    expect(b.termos).toEqual(["palavra", "duas partes"]);
    expect(analisarBusca("antes:32/13/2024 tem:foto").termos).toEqual(["tem:foto"]);
    expect(buscaVazia(analisarBusca(""))).toBe(true);
    expect(dia("29/02/2023")).toBeNull();
  });
  it("filtra a mensagem; o Cco não é pesquisado como destinatário", () => {
    const m = msg({});
    const passa = (q: string) => mensagemPassa(m, analisarBusca(q), contas);
    expect(passa("assunto:contrato")).toBe(true);
    expect(passa("contrato")).toBe(true);
    expect(passa("joao assunto:contrato")).toBe(true);
    expect(passa("de:silva")).toBe(true); // sem acento nem caixa
    expect(passa("oculto@exemplo.com")).toBe(false);
    expect(passa("tem:anexo")).toBe(false);
    expect(passa("depois:2024-03-01")).toBe(false);
    expect(passa("antes:2024-03-01 rotulo:important conta:joao.conta")).toBe(true);
    expect(passa("conta:outra")).toBe(false);
  });
  it("categoria Principal é o que não tem categoria (ou é Pessoal)", () => {
    const f = (cats: string[]) => ({ cats }) as FioDoPacote;
    expect(fioDaCategoria(f([""]), "Principal")).toBe(true);
    expect(fioDaCategoria(f(["Pessoal"]), "Principal")).toBe(true);
    expect(fioDaCategoria(f(["Promoções"]), "Principal")).toBe(false);
    expect(fioDaCategoria(f(["Promoções"]), "Promoções")).toBe(true);
  });
});

describe("responderEmails", () => {
  const fio = (n: string, b: number, ids: number[], extra: Partial<FioDoPacote> = {}) =>
    ({
      fio: n,
      b,
      ids,
      ids_recente: [ids[ids.length - 1]],
      contas: [1],
      pastas: ["entrada"],
      rotulos: [],
      marcadores: [],
      cats: [""],
      convs: [7],
      h: 0,
      ...extra,
    }) as FioDoPacote;
  const aberto = (n: string, m: MensagemEmail[]) => ({ fio: n, assunto: "x", por_assunto: false, mensagens: m }) as FioAbertoEmail;
  beforeEach(() => {
    window.K = {
      dados: {
        "/emails/caixas": { contas },
        "/portatil/emails": { itens: [fio("a", 0, [1]), fio("b", 0, [2], { pastas: ["enviados"] }), fio("c", 1, [3], { cats: ["Promoções"] })] },
        "/portatil/emails/bloco/0": {
          a: aberto("a", [msg({ id: 1 })]),
          b: aberto("b", [msg({ id: 2, assunto: "Outro", texto: "nada", copias: [{ id: 2, conta_id: 1, fonte_id: 1 }] })]),
        },
        "/portatil/emails/bloco/1": { c: aberto("c", [msg({ id: 3, assunto: "Oferta" })]) },
        "/portatil/emails/html/0": { "original:3": { item_id: 3, html: "<p>oi</p>", tem_html: true } },
      },
    };
  });
  afterEach(() => {
    window.K = undefined;
  });
  const ctx = { carregar: async () => false };
  const pede = (c: string, q = "") => responderEmails(c, new URLSearchParams(q), ctx);

  it("lista com filtro, página e sem os campos só do pacote", async () => {
    const todos = (await pede("/emails"))!.corpo as { total: number; itens: Record<string, unknown>[] };
    expect(todos.total).toBe(3);
    expect(todos.itens[0]).not.toHaveProperty("b");
    expect(((await pede("/emails", "pasta=enviados"))!.corpo as { total: number }).total).toBe(1);
    expect(((await pede("/emails", "categoria=Promoções"))!.corpo as { total: number }).total).toBe(1);
    expect(((await pede("/emails", "categoria=Principal"))!.corpo as { total: number }).total).toBe(2);
    expect(((await pede("/emails", "inicio=1&limite=1"))!.corpo as { itens: unknown[] }).itens).toHaveLength(1);
  });
  it("busca lendo os blocos", async () => {
    const r = (await pede("/emails", "busca=assunto:oferta"))!.corpo as { total: number; itens: { fio: string }[] };
    expect(r.itens.map((x) => x.fio)).toEqual(["c"]);
    expect(((await pede("/emails", "busca=nada-disso"))!.corpo as { total: number }).total).toBe(0);
  });
  it("fio, original e localizar; o que falta é 404", async () => {
    expect(((await pede("/emails/fio/a"))!.corpo as FioAbertoEmail).fio).toBe("a");
    expect((await pede("/emails/fio/zzz"))!.status).toBe(404);
    expect(((await pede("/emails/3/original"))!.corpo as { tem_html: boolean }).tem_html).toBe(true);
    expect((await pede("/emails/1/original"))!.status).toBe(404);
    expect(await localizar(ctx, 2, null)).toMatchObject({ fio: "b", item_id: 2 });
    expect(await localizar(ctx, null, 7)).toMatchObject({ fio: "a" });
    expect(await localizar(ctx, 99, null)).toBeNull();
  });
  it("sem o Explorador: marcadores do analista e de quem lê, e as marcas por cima da lista, do fio, das caixas e da busca", async () => {
    esquecerEstadoLocal();
    localStorage.clear();
    window.K!.carga = { "/portatil/emails": "dados/emails/lista.js" };
    window.K!.dados["/emails/caixas"] = { contas, marcadores: [{ nome: "Prova", cor: "#f00", n: 1 }] };
    window.K!.dados["/portatil/emails/marcadores"] = { marcadores: [{ nome: "Prova", cor: "#f00", comentario: null }], paleta: ["#f00"] };
    const { meta, t } = await alvoDasMarcas(ctx);
    expect(t.id).toEqual([1, 2, 3]);
    expect("erro" in criarMarcadorLocal(meta, { nome: "prova" })).toBe(true); // nome do analista não se repete
    criarMarcadorLocal(meta, { nome: "Meu" });
    expect(aplicarMarcadores(t, meta, { ids: [2, 99], marcadores: ["Meu"] })).toEqual({ ok: { ok: true, ids: [2] } });
    const m = (await pede("/marcadores"))!.corpo as ListaMarcadores;
    expect(m.marcadores).toMatchObject([
      { nome: "Prova", tecla: null, n: 1 },
      { nome: "Meu", n: 1 },
    ]);
    expect(m.marcadores[1].tecla).toBe("4"); // 0 a 3 são da relevância
    const filtrada = (await pede("/emails", "marcador=Meu"))!.corpo as { itens: { fio: string; marcadores: string[] }[] };
    expect(filtrada.itens).toMatchObject([{ fio: "b", marcadores: ["Meu"] }]);
    expect(((await pede("/emails", "busca=marcador:meu"))!.corpo as { total: number }).total).toBe(1);
    expect(((await pede("/emails/fio/b"))!.corpo as FioAbertoEmail).mensagens[0].marcadores).toEqual(["Meu"]);
    expect(((await pede("/emails/caixas"))!.corpo as CaixasEmail).marcadores.map((x) => [x.nome, x.n])).toEqual([
      ["Prova", 1],
      ["Meu", 1],
    ]);
    // o que o pacote gravou não muda
    expect((window.K!.dados["/emails/caixas"] as CaixasEmail).marcadores).toHaveLength(1);
    window.K!.dados["/portatil/explorador"] = {};
    expect(await pede("/marcadores")).toBeNull(); // com a tabela, quem responde é a Análise
    esquecerEstadoLocal();
    localStorage.clear();
  });
  it("sem o Explorador: marcador do analista adotado some de lista, fio, caixas e filtro; a cópia (com os itens) fica", async () => {
    esquecerEstadoLocal();
    esquecerMarcasEmMemoria();
    localStorage.clear();
    window.K!.carga = { "/portatil/emails": "dados/emails/lista.js" };
    window.K!.dados["/emails/caixas"] = { contas, marcadores: [{ nome: "Prova", cor: "#f00", n: 2 }] };
    window.K!.dados["/portatil/emails"] = {
      itens: [
        { ...(window.K!.dados["/portatil/emails"] as { itens: FioDoPacote[] }).itens[0], marcadores: ["Prova"] },
        { ...(window.K!.dados["/portatil/emails"] as { itens: FioDoPacote[] }).itens[1], marcadores: ["Prova"] },
        (window.K!.dados["/portatil/emails"] as { itens: FioDoPacote[] }).itens[2],
      ],
    };
    window.K!.dados["/portatil/emails/marcadores"] = { marcadores: [{ nome: "Prova", cor: "#f00", comentario: null, itens: [1, 2, 99] }], paleta: [] };
    // pacote só de e-mails: t.marc sai de `itens` (o id 99 não é de nenhum fio e fica de fora)
    const { meta, t } = await alvoDasMarcas(ctx);
    expect(t.id).toEqual([1, 2, 3]);
    expect(t.marc).toEqual([[0], [0], []]);
    expect(meta.marcadores_info).toEqual([{ cor: "#f00", comentario: null }]);
    expect(aplicarMarcadores(t, meta, { ids: [1], marcadores: ["prova"], remover: true })).toEqual({ ok: { ok: true, ids: [1] } });
    const m = (await pede("/marcadores"))!.corpo as ListaMarcadores;
    expect(m.marcadores).toMatchObject([{ nome: "Prova", n: 1, comentario: expect.stringContaining("Era do analista") }]);
    const filtrada = (await pede("/emails", "marcador=Prova"))!.corpo as { itens: { fio: string; marcadores: string[] }[] };
    expect(filtrada.itens).toMatchObject([{ fio: "b", marcadores: ["Prova"] }]); // sem duplicar: o original está escondido
    expect(((await pede("/emails/caixas"))!.corpo as CaixasEmail).marcadores.map((x) => [x.nome, x.n])).toEqual([["Prova", 1]]);
    esquecerEstadoLocal();
    esquecerMarcasEmMemoria();
    localStorage.clear();
  });
  it("sem o módulo no pacote, não responde (cai no 404 do adaptador)", async () => {
    window.K = { dados: {} };
    expect(await pede("/emails")).toBeNull();
  });
});
