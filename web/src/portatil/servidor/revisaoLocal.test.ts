// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from "vitest";
import { type BlocoExplorador, type MetaExplorador, juntarBlocos } from "../listas";
import { errosDoContrato } from "./contrato";
import { facetasDoFiltro } from "./facetas";
import { idsDoFiltro, itemDaLinha } from "./itens";
import { marcadoresDoCaso, metaDoCaso } from "./metas";
import { esquecerMarcasEmMemoria } from "../persistencia/marcasArmazenadas";
import { aplicarLote, aplicarMarcadores, apagarMarcadorLocal, criarMarcadorLocal, editarMarcadorLocal, esquecerEstadoLocal, estadoLocal } from "./revisaoLocal";

const META = {
  total: 3,
  blocos: 1,
  tipos: ["texto"],
  apps: [],
  remetentes: [],
  marcadores: ["Pagamento"],
  marcadores_info: [{ cor: "#C80000", comentario: "Dinheiro" }],
  marcadores_paleta: [],
  fontes: [],
  contas: [],
  tconvs: [],
  status: [],
  cats: [],
  imgs: [],
  triagens: [],
  transcricoes: [],
  exts: [],
  conversas: { "1": "C" },
  com_midia: 0,
} as unknown as MetaExplorador;
const n = 3;
const bloco = {
  ts: ["2024-03-10 09:00:00", "2024-03-10 09:01:00", "2024-03-10 09:02:00"],
  id: [10, 11, 12],
  conv: [1, 1, 1],
  tipo: [0, 0, 0],
  app: Array(n).fill(null),
  de: Array(n).fill(null),
  tit: Array(n).fill(0),
  rel: Array(n).fill(null),
  apag: Array(n).fill(0),
  anexo: Array(n).fill(0),
  marc: [[0], [], []],
  previa: ["a", "b", "c"],
  arq: Array(n).fill(null),
  mrel: [2, null, null],
  ver: [1, 0, 0],
} as unknown as BlocoExplorador;
const t = juntarBlocos(META, [bloco]);
const q = (s = "") => new URLSearchParams(s);
const ids = (s: string) => idsDoFiltro(t, META, q(s)).ids;

beforeEach(() => {
  window.localStorage.clear();
  esquecerEstadoLocal();
  esquecerMarcasEmMemoria();
});

describe("revisão local do leitor", () => {
  it("minha relevância e verificado valem por cima do analista, sem apagá-lo, e aparecem nos filtros e nas facetas", () => {
    expect(aplicarLote(t, META, { ids: [11, 10], relevancia: 3, verificado: true })).toEqual({ ok: { ok: true, n: 2 } });
    expect(itemDaLinha(t, META, 0)).toMatchObject({ relevancia: 3, verificado: true }); // o analista tinha dado 2
    expect(itemDaLinha(t, META, 1)).toMatchObject({ relevancia: 3, verificado: true });
    expect(itemDaLinha(t, META, 2)).toMatchObject({ relevancia: null, verificado: false });
    expect(ids("relevancia_min=3")).toEqual([10, 11]);
    expect(ids("verificado=true")).toEqual([10, 11]);
    expect(ids("com_relevancia=false")).toEqual([12]);
    expect(facetasDoFiltro(t, META, q("campos=relevancia_min")).campos.relevancia_min).toEqual([{ valor: "3", n: 2 }]);
    expect(t.mrel[0]).toBe(2); // a tabela do pacote não foi mexida
    // limpar a relevância (null) vale por cima da do analista
    aplicarLote(t, META, { ids: [10], relevancia: null });
    expect(itemDaLinha(t, META, 0).relevancia).toBeNull();
  });

  it("marcadores do leitor: criar, pôr, tirar, renomear, cor, apagar; aparecem nas etiquetas do item, no filtro e na lista com a tecla", () => {
    expect(criarMarcadorLocal(META, { nome: "Meu", cor: "#00AA00" })).toMatchObject({ ok: { nome: "Meu", cor: "#00AA00", tecla: "4", tecla_de: null } });
    expect(criarMarcadorLocal(META, { nome: "meu" })).toMatchObject({ status: 400 }); // já existe (sem diferença de caixa)
    expect(aplicarMarcadores(t, META, { ids: [10, 11, 99], marcadores: ["Meu"] })).toEqual({ ok: { ok: true, ids: [10, 11] } });
    expect(aplicarMarcadores(t, META, { ids: [10, 11], marcadores: ["Meu"] })).toEqual({ ok: { ok: true, ids: [] } }); // já tinham
    expect(itemDaLinha(t, META, 0).tags).toEqual(["Pagamento", "Meu"]); // o do analista primeiro
    expect(ids("tag=Meu")).toEqual([10, 11]);
    expect(ids("com_tag=false")).toEqual([12]);
    const lista = marcadoresDoCaso(t, META);
    expect(errosDoContrato("ListaMarcadores", lista)).toEqual([]);
    expect(lista.marcadores.map((m) => [m.nome, m.n, m.tecla])).toEqual([
      ["Pagamento", 1, null],
      ["Meu", 2, "4"],
    ]);
    expect(metaDoCaso(t, META, "X").tags).toEqual(["Pagamento", "Meu"]);

    expect(aplicarMarcadores(t, META, { ids: [10], marcadores: ["Meu"], remover: true })).toEqual({ ok: { ok: true, ids: [10] } });
    expect(editarMarcadorLocal(META, "Meu", { nome: "Meu 2", cor: "#112233" })).toMatchObject({ ok: { nome: "Meu 2", cor: "#112233", n: 1 } });
    expect(itemDaLinha(t, META, 1).tags).toEqual(["Meu 2"]);
    expect(apagarMarcadorLocal(META, "Meu 2")).toEqual({ ok: { ok: true, n: 1 } });
    expect(itemDaLinha(t, META, 1).tags).toEqual([]);
  });

  it("o marcador do analista não se mexe, com a explicação; marcador que não existe é 404", () => {
    expect(aplicarMarcadores(t, META, { ids: [10], marcadores: ["pagamento"], remover: true })).toMatchObject({
      status: 400,
      erro: expect.stringContaining("do analista"),
    });
    expect(aplicarLote(t, META, { ids: [10], adicionar_tag: "Pagamento" })).toMatchObject({ status: 400 });
    expect(criarMarcadorLocal(META, { nome: "Pagamento" })).toMatchObject({ status: 400 });
    expect(editarMarcadorLocal(META, "Pagamento", { cor: "#000000" })).toMatchObject({ status: 400 });
    expect(apagarMarcadorLocal(META, "Pagamento")).toMatchObject({ status: 400 });
    expect(aplicarMarcadores(t, META, { ids: [10], marcadores: ["Nada"] })).toMatchObject({ status: 404 });
    expect(aplicarLote(t, META, { ids: [] })).toMatchObject({ status: 422 });
  });

  it("fica guardado no armazém e volta na visita seguinte", () => {
    criarMarcadorLocal(META, { nome: "Meu" });
    aplicarLote(t, META, { ids: [12], relevancia: 1, adicionar_tag: "Meu" });
    esquecerEstadoLocal(); // outra visita: relê do armazém
    expect(estadoLocal().itens["12"]).toEqual({ rel: 1 });
    expect(estadoLocal().marcas.itens["12"]).toEqual(["Meu"]);
    expect(itemDaLinha(t, META, 2)).toMatchObject({ relevancia: 1, tags: ["Meu"] });
  });

  it("os marcadores ficam na chave própria kinsight.marcas.<pacote>, no formato v2; a relevância continua no bloco de escolhas", () => {
    criarMarcadorLocal(META, { nome: "Meu", cor: "#00AA00" });
    aplicarMarcadores(t, META, { ids: [10], marcadores: ["Meu"] });
    aplicarLote(t, META, { ids: [10], relevancia: 3 });
    const proprio = JSON.parse(window.localStorage.getItem("kinsight.marcas.sem-id") ?? "null");
    expect(proprio).toMatchObject({ versao: 2, pacote: "sem-id", marcadores: [{ nome: "Meu", cor: "#00AA00" }], itens: { "10": ["Meu"] } });
    const bloco = JSON.parse(window.localStorage.getItem("kinsight.revisao.v1") ?? "null");
    expect(bloco.marcas).toBeUndefined();
    expect(bloco.itens["10"]).toEqual({ rel: 3 });
    esquecerEstadoLocal();
    esquecerMarcasEmMemoria(); // outra visita
    expect(estadoLocal().marcas.itens).toEqual({ "10": ["Meu"] });
  });
  it("migra as marcas que estavam dentro do bloco antigo kinsight.revisao.v1", () => {
    window.localStorage.setItem(
      "kinsight.revisao.v1",
      JSON.stringify({
        versao: 1,
        pacote: "sem-id",
        itens: { "11": { ver: true } },
        marcas: { versao: 1, pacote: "sem-id", marcadores: [{ nome: "Velho", cor: "#112233" }], itens: { "11": ["Velho"] } },
      }),
    );
    expect(estadoLocal().marcas.itens).toEqual({ "11": ["Velho"] });
    expect(JSON.parse(window.localStorage.getItem("kinsight.marcas.sem-id") ?? "null")).toMatchObject({ versao: 2, itens: { "11": ["Velho"] } });
    expect(estadoLocal().itens["11"]).toEqual({ ver: true });
  });
});
