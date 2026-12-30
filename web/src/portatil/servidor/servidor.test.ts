// @vitest-environment jsdom
import { chaveMascara } from "../mascarasItens";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { type BlocoExplorador, type MetaExplorador, juntarBlocos } from "../listas";
import { errosDoContrato } from "./contrato";
import { contagemDoCombinado, filtrosProntos } from "./combinado";
import { clausulas, CombinadoInvalido, lerCombinado, linhasDoFiltro } from "./filtros";
import { FUSO_PADRAO, epochDeLocal, fusoDoPacote } from "./fuso";
import { linhaDoTempoDoFiltro, momentoDoItem, rotinaDoFiltro } from "./visuais";
import { api } from "@/api/client";
import { facetasDoFiltro, naImagemDoFiltro } from "./facetas";
import { detalheDoItem, idsDoFiltro, itemDaLinha, paginaDeItens, posicaoNoFiltro } from "./itens";
import { fontesDoCaso, marcadoresDoCaso, metaDoCaso } from "./metas";
import { responderEscritaAnalise } from "./index";
import { esquecerTabela } from "./tabela";
import { esquecerEstadoLocal } from "./revisaoLocal";
import { esquecerMarcasEmMemoria } from "../persistencia/marcasArmazenadas";

const META: MetaExplorador = {
  total: 5,
  blocos: 1,
  tipos: ["texto", "audio", "imagem"],
  apps: ["whatsapp", "telefone"],
  remetentes: ["Ana", "Bruno"],
  marcadores: ["Pagamento"],
  marcadores_info: [{ cor: "#C80000", comentario: "Dinheiro" }],
  marcadores_paleta: ["#660006"],
  fontes: ["Celular 1", "Celular 2"],
  contas: ["Titular", "Outra"],
  tconvs: ["individual", "grupo"],
  status: ["enviada"],
  cats: ["armas"],
  imgs: [],
  triagens: ["confirmado"],
  analisados: 1,
  com_voz: 0,
  exts: [],
  transcricoes: ["ok"],
  com_rev: 0,
  verificados: 1,
  midia_pacote: false,
  so_miniatura_backup: 0,
  pessoas: [],
  identificadores_itens: false,
  hashes: false,
  com_midia: 1,
  conversas: { "1": "Grupo Pagamentos", "2": "Cláudia" },
};
const n = 5;
const bloco: BlocoExplorador = {
  ts: ["2024-03-10 09:00:00", "2024-03-11 10:00:00", "2024-03-12 11:00:00", "2024-04-01 08:00:00", ""],
  id: [10, 11, 12, 13, 14],
  conv: [1, 1, 1, 2, 2],
  tipo: [0, 1, 2, 0, 0],
  app: [0, 0, 0, 1, 1],
  de: [0, 1, null, 1, null],
  tit: [0, 1, 0, 1, 0],
  rel: [3, null, 1, null, null],
  apag: [0, 0, 0, 0, 1],
  anexo: [0, 0, 1, 0, 0],
  marc: [[0], [], [], [], []],
  previa: ["Pix de R$ 500", "oi, tudo bem", "[imagem]", "oi", "sem data"],
  arq: [null, null, "midia/12_0.jpg", null, null],
  fonte: [0, 0, 0, 1, 1],
  conta: [0, 0, 0, 1, null],
  tconv: [1, 1, 1, 0, 0],
  stm: [0, null, null, null, null],
  cats: [[0], [], [], [], []],
  tri: [0, null, null, null, null],
  vz: Array(n).fill(null),
  mrel: [2, null, null, null, null],
  ver: [1, 0, 0, 0, 0],
  stt: [null, 0, null, null, null],
  dur: [null, 12.5, null, null, null],
  ext: [[], [], [], [], []],
  img: [[], [], [], [], []],
  dup: Array(n).fill(0),
  orig: Array(n).fill(null),
  smb: Array(n).fill(0),
  mid: Array(n).fill(null),
};
const t = juntarBlocos(META, [bloco]);
const q = (s = "") => new URLSearchParams(s);

describe("servidor emulado: /audios", () => {
  it("cada linha confere com o modelo AudioItem (campos, tipos, enums e nenhum campo a mais)", () => {
    const pagina = paginaDeItens(t, META, q());
    expect(errosDoContrato("PaginaItens", pagina)).toEqual([]);
  });

  it("traduz a linha: nomes, tags, categorias, triagem, ids de fonte e conta (posição + 1)", () => {
    const a = itemDaLinha(t, META, 0);
    expect(a).toMatchObject({
      id: 10,
      item_tipo: "texto",
      conversa_id: 1,
      conversa_nome: "Grupo Pagamentos",
      conversa_tipo: "grupo",
      remetente_nome: "Ana",
      remetente: null,
      relevancia: 2,
      de_titular: 0,
      llm_relevancia: 3,
      verificado: true,
      tags: ["Pagamento"],
      llm_categorias: ["armas"],
      llm_triagem: "confirmado",
      status_msg: "enviada",
      fonte_id: 1,
      conta_id: 1,
      conta_rotulo: "Titular",
      texto: "Pix de R$ 500",
      transcricao: null,
    });
    expect(itemDaLinha(t, META, 1)).toMatchObject({ item_tipo: "audio", transcricao: "oi, tudo bem", texto: null, duracao: 12.5, status_transcricao: "ok" });
    expect(itemDaLinha(t, META, 2)).toMatchObject({ tem_arquivo: true, remetente: null, de_titular: 0 });
    expect(itemDaLinha(t, META, 4)).toMatchObject({ deleted: true, ts_local: null, fonte_id: 2, conta_id: null });
  });

  it("ordem por data crescente com o item sem data no fim, e decrescente", () => {
    expect(paginaDeItens(t, META, q()).itens.map((i) => i.id)).toEqual([10, 11, 12, 13, 14]);
    expect(paginaDeItens(t, META, q("direcao=desc")).itens.map((i) => i.id)).toEqual([13, 12, 11, 10, 14]);
  });

  it("ordem por id", () => {
    expect(paginaDeItens(t, META, q("ordem=id&direcao=desc")).itens.map((i) => i.id)).toEqual([14, 13, 12, 11, 10]);
  });

  it("ordem por tipo e por conversa: empate pelo id na mesma direção, sem valor no fim", () => {
    // tipos: texto 10,13,14 · audio 11 · imagem 12 → em texto crescente: audio, imagem, texto
    expect(paginaDeItens(t, META, q("ordem=tipo")).itens.map((i) => i.id)).toEqual([11, 12, 10, 13, 14]);
    expect(paginaDeItens(t, META, q("ordem=tipo&direcao=desc")).itens.map((i) => i.id)).toEqual([14, 13, 10, 12, 11]);
    expect(paginaDeItens(t, META, q("ordem=conversa&direcao=desc")).itens.map((i) => i.id)).toEqual([14, 13, 12, 11, 10]);
    expect(paginaDeItens(t, META, q("ordem=duracao")).itens.map((i) => i.id)).toEqual([11, 10, 12, 13, 14]); // só o 11 tem duração
  });

  it("offset e limit paginam e o total é o da lista; limit passa de 1000 é cortado", () => {
    const p = paginaDeItens(t, META, q("offset=2&limit=2"));
    expect(p).toMatchObject({ total: 5, offset: 2 });
    expect(p.itens.map((i) => i.id)).toEqual([12, 13]);
    expect(paginaDeItens(t, META, q("offset=9")).itens).toEqual([]);
    expect(paginaDeItens(t, META, q("limit=99999")).itens).toHaveLength(5);
  });
});

describe("servidor emulado: filtros, ids, posição e facetas", () => {
  const ids = (s: string) => idsDoFiltro(t, META, q(s)).ids;
  it("cada parâmetro filtra como o servidor", () => {
    expect(ids("itens=audio")).toEqual([11]);
    expect(ids("itens=texto,imagem")).toEqual([10, 12, 13, 14]);
    expect(ids("tag=Pagamento")).toEqual([10]);
    expect(ids("com_tag=false")).toEqual([11, 12, 13, 14]);
    expect(ids("de=2024-03-11&ate=2024-03-12")).toEqual([11, 12]);
    expect(ids("de=2024-04-01")).toEqual([13]); // o item sem data nunca passa por um filtro de data
    expect(ids("llm_rel_min=3")).toEqual([10]);
    expect(ids("relevancia_min=2")).toEqual([10]);
    expect(ids("triagem=confirmado")).toEqual([10]);
    expect(ids("analisado=false")).toEqual([11, 13, 14]);
    expect(ids("verificado=true")).toEqual([10]);
    expect(ids("apagado=true")).toEqual([14]);
    expect(ids("remetentes=titular")).toEqual([11, 13]);
    expect(ids("com_remetente=false")).toEqual([12, 14]);
    expect(ids("fontes=2")).toEqual([13, 14]);
    expect(ids("conversas=2")).toEqual([13, 14]);
    expect(ids("tipos=individual")).toEqual([13, 14]);
    expect(ids("dur_min=10")).toEqual([11]);
    expect(ids("espelhado=false")).toEqual(ids("")); // nenhum item repetido neste pacote
    expect(ids("espelhado=true")).toEqual([]);
    expect(ids("dia_semana=0")).toEqual([10]); // 10/03/2024 foi domingo
  });

  it("hora que vira a meia-noite é um intervalo válido (22 a 5)", () => {
    const noite = juntarBlocos(META, [{ ...bloco, ts: ["2024-03-10 23:00:00", "2024-03-10 03:00:00", "2024-03-10 12:00:00", "2024-03-10 22:00:00", ""] }]);
    expect(idsDoFiltro(noite, META, q("hora_de=22&hora_ate=5")).ids).toEqual([11, 13, 10]);
    expect(idsDoFiltro(noite, META, q("hora_de=12&hora_ate=12")).ids).toEqual([12]);
  });

  it("valor que o servidor recusaria é ignorado; parâmetro sem dado no pacote não esconde nada", () => {
    expect(ids("relevancia_min=abc&conversas=x&dur_min=")).toEqual(ids(""));
    expect(ids("origem=iphone&localizado=true&sha256=abc&duplicatas=so")).toEqual(ids("")); // sha256 curto (menos de 8) é ignorado
  });

  it("posição e total; fora do resultado a posição é null mas o total continua", () => {
    expect(posicaoNoFiltro(t, META, q("id=12&itens=imagem,texto"))).toEqual({ posicao: 1, total: 4 });
    expect(posicaoNoFiltro(t, META, q("id=11&itens=imagem"))).toEqual({ posicao: null, total: 1 });
  });

  it("na imagem: itens e itens fora da Triagem por categoria, sem o próprio filtro", () => {
    const comImg = juntarBlocos({ ...META, imgs: ["arma", "droga"] }, [{ ...bloco, img: [[0], [0, 1], [], [], []] }]);
    const r = naImagemDoFiltro(comImg, { ...META, imgs: ["arma", "droga"] }, q("na_imagem=droga"));
    expect(errosDoContrato("NaImagem", r)).toEqual([]);
    expect(r.categorias).toEqual([
      { categoria: "arma", n: 2, fora_da_triagem: 1 }, // o 10 (relevância 3) está na Triagem; o 11 (sem análise) não
      { categoria: "droga", n: 1, fora_da_triagem: 1 },
    ]);
  });

  it("facetas: cada campo conta sem o próprio filtro e com os demais; ordem por frequência e depois valor", () => {
    const f = facetasDoFiltro(t, META, q("itens=texto&campos=itens,tag,fontes,mes,conversas"));
    expect(errosDoContrato("Facetas", f)).toEqual([]);
    expect(f.campos.itens).toEqual([
      { valor: "texto", n: 3 },
      { valor: "audio", n: 1 },
      { valor: "imagem", n: 1 },
    ]); // o filtro de tipo não zera os outros tipos
    expect(f.campos.tag).toEqual([{ valor: "Pagamento", n: 1 }]);
    expect(f.campos.fontes).toEqual([
      { valor: "2", n: 2 },
      { valor: "1", n: 1 },
    ]);
    expect(f.campos.mes.map((x) => x.valor)).toEqual(["2024-04", "2024-03"]);
    expect(f.campos.conversas).toEqual([
      { valor: "2", rotulo: "Cláudia", n: 2 },
      { valor: "1", rotulo: "Grupo Pagamentos", n: 1 },
    ]);
    expect(facetasDoFiltro(t, META, q("campos=nao_existe,itens")).campos).toHaveProperty("itens");
  });
});

describe("servidor emulado: filtro combinado e filtros prontos", () => {
  const comb = (no: unknown) => `combinado=${encodeURIComponent(JSON.stringify(no))}`;
  const bloco = (f: Record<string, string>, n = 0) => ({ f, ...(n ? { n } : {}) });
  const ids = (s: string) => idsDoFiltro(t, META, q(s)).ids;

  it("E, OU e NÃO entre blocos de filtros comuns, com grupos dentro de grupos", () => {
    expect(ids(comb({ o: "ou", i: [bloco({ itens: "audio" }), bloco({ tag: "Pagamento" })] }))).toEqual([10, 11]);
    expect(ids(comb({ o: "e", i: [bloco({ itens: "texto" }), bloco({ llm_rel_min: "1" }, 1)] }))).toEqual([13, 14]); // texto E NÃO relevância IA ≥ 1
    expect(ids(comb({ o: "ou", i: [bloco({ apagado: "true" }), { o: "e", i: [bloco({ itens: "imagem" }), bloco({ verificado: "false" })] }] }))).toEqual([
      12, 14,
    ]);
  });

  it("soma com E aos filtros da barra", () => {
    expect(ids(`${comb({ o: "ou", i: [bloco({ itens: "audio" }), bloco({ itens: "texto" })] })}&tag=Pagamento`)).toEqual([10]);
  });

  it("conta o resultado com a barra, só o combinado e cada bloco sozinho", () => {
    const c = contagemDoCombinado(t, META, q(`${comb({ o: "ou", i: [bloco({ itens: "audio" }), bloco({ itens: "texto" })] })}&tag=Pagamento`));
    expect(errosDoContrato("ContagemCombinado", c)).toEqual([]);
    expect(c).toEqual({ total: 1, sem_barra: 4, blocos: [1, 3] });
  });

  it("expressão mal formada é recusada com a explicação", () => {
    for (const ruim of [
      "nao json",
      "[]",
      '{"o":"xor","i":[]}',
      '{"o":"e","i":[]}',
      '{"f":{}}',
      `{"o":"e","i":[${Array(21).fill('{"f":{"itens":"audio"}}').join(",")}]}`,
    ])
      expect(() => lerCombinado(ruim), ruim).toThrow(CombinadoInvalido);
  });

  it("filtros prontos: os que valem no caso, com a contagem; os que dependem de dado que o pacote não tem ficam de fora", () => {
    const r = filtrosProntos(t, META);
    expect(errosDoContrato("FiltrosProntos", r)).toEqual([]);
    const por = Object.fromEntries(r.filtros.map((f) => [f.id, f.n]));
    expect(por).toMatchObject({ apagados: 1, "sem-marcador": 4, "nao-verificados": 4, "ia-nao-triados": 0 });
    expect(por).not.toHaveProperty("sem-miniaturas"); // nenhuma miniatura de backup no pacote
    expect(por).not.toHaveProperty("nao-localizados");
    expect(por).not.toHaveProperty("repetidas");
  });
});

describe("servidor emulado: rotina, linha do tempo e fuso", () => {
  it("o instante do horário local no fuso do caso (com o horário de verão que o Brasil teve até 2019)", () => {
    expect(epochDeLocal("2024-03-10 09:00:00", FUSO_PADRAO)).toBe(Date.UTC(2024, 2, 10, 12, 0, 0) / 1000); // UTC-3
    expect(epochDeLocal("2018-12-01 12:00:00", FUSO_PADRAO)).toBe(Date.UTC(2018, 11, 1, 14, 0, 0) / 1000); // verão: UTC-2
    expect(epochDeLocal("2024-03-10", FUSO_PADRAO)).toBeNull();
    expect(epochDeLocal("2024-03-10 09:00", "UTC")).toBe(Date.UTC(2024, 2, 10, 9, 0, 0) / 1000);
  });

  it("o fuso do caso vem do manifesto; sem ele, o padrão", () => {
    const w = window as unknown as { K?: { dados: Record<string, unknown> } };
    w.K = { dados: {} };
    expect(fusoDoPacote()).toBe(FUSO_PADRAO);
    w.K = { dados: { "/portatil/manifesto": { fuso: "America/Manaus" } } };
    expect(fusoDoPacote()).toBe("America/Manaus");
    expect(epochDeLocal("2024-03-10 09:00:00", "America/Manaus")).toBe(Date.UTC(2024, 2, 10, 13, 0, 0) / 1000);
    delete w.K;
  });

  it("rotina: grade dia × hora com o item sem data à parte, sem os filtros de dia e hora, e por fonte", () => {
    const r = rotinaDoFiltro(t, META, q("dia_semana=2&hora_de=1&hora_ate=1"));
    expect(errosDoContrato("Rotina", r)).toEqual([]);
    expect(r.total).toBe(4);
    expect(r.sem_data).toBe(1);
    expect(r.grade[0][9]).toBe(1); // domingo 10/03/2024, 9h
    expect(r.grade[1][10]).toBe(1); // segunda 11/03, 10h
    expect(r.fontes.map((f) => f.fonte)).toEqual([1, 2]);
  });

  it("linha do tempo: granularidade automática, intervalos vazios no meio, série por tipo ou fonte", () => {
    const l = linhaDoTempoDoFiltro(t, META, q(""), FUSO_PADRAO);
    expect(errosDoContrato("LinhaTempo", l)).toEqual([]);
    expect(l).toMatchObject({ granularidade: "dia", total: 4, sem_data: 1, serie: "tipo" });
    expect(l.intervalos).toHaveLength(23); // de 10/03 a 01/04
    expect(l.intervalos[0]).toMatchObject({ inicio: "2024-03-10T00:00", de: "2024-03-10", ate: "2024-03-10", n: 1, series: { texto: 1 } });
    expect(l.intervalos[1].t).toBe(Date.UTC(2024, 2, 11, 3, 0, 0) / 1000);
    expect(l.intervalos[3].n).toBe(0);
    const porFonte = linhaDoTempoDoFiltro(t, META, q("serie=fonte"), FUSO_PADRAO);
    expect(porFonte.intervalos[0].series).toEqual({ "1": 1 });
    expect(linhaDoTempoDoFiltro(t, META, q("de=2024-03-11&ate=2024-03-11"), FUSO_PADRAO).total).toBe(4); // sem o filtro de período
  });

  it("linha do tempo por semana (segunda a domingo) e por mês, com o último dia de cada intervalo", () => {
    const sem = linhaDoTempoDoFiltro(t, META, q("granularidade=semana"), FUSO_PADRAO);
    expect(sem.intervalos[0]).toMatchObject({ inicio: "2024-03-04T00:00", de: "2024-03-04", ate: "2024-03-10" }); // 10/03 é domingo
    const mes = linhaDoTempoDoFiltro(t, META, q("granularidade=mes"), FUSO_PADRAO);
    expect(mes.intervalos.map((x) => [x.de, x.ate, x.n])).toEqual([
      ["2024-03-01", "2024-03-31", 3],
      ["2024-04-01", "2024-04-30", 1],
    ]);
    expect(linhaDoTempoDoFiltro(t, META, q("itens=nao_existe"), FUSO_PADRAO)).toMatchObject({ intervalos: [], total: 0 });
  });
});

describe("servidor emulado: dados da etapa 8 (ids das fontes, origem, localizado, cópias)", () => {
  const META8 = { ...META, origens: ["midia", "avulso"], fontes_ids: [7, 9] };
  const t8 = juntarBlocos(META8, [{ ...bloco, loc: [1, 0, 0, 0, 0], org: [0, 0, 1, null, null], dpd: [null, null, null, 10, null] }]);
  const ids8 = (s: string) => idsDoFiltro(t8, META8, q(s)).ids;

  it("ids das fontes são os do caso, não a posição", () => {
    expect(itemDaLinha(t8, META8, 0).fonte_id).toBe(7);
    expect(itemDaLinha(t8, META8, 3).fonte_id).toBe(9);
    expect(fontesDoCaso(t8, META8, "").map((f) => [f.id, f.rotulo])).toEqual([
      [7, "Celular 1"],
      [9, "Celular 2"],
    ]);
    expect(ids8("fontes=9")).toEqual([13, 14]);
    expect(metaDoCaso(t8, META8, "X").contas.map((c) => c.fontes)).toEqual([[7], [9]]);
  });

  it("origem e localizado valem só em pacote que traz o dado; no anterior não escondem nada", () => {
    expect(ids8("origem=avulso&duplicatas=todas")).toEqual([12]);
    expect(ids8("localizado=true&duplicatas=todas")).toEqual([10]);
    expect(ids8("localizado=false&duplicatas=todas")).toEqual([11, 12, 13, 14]);
    expect(idsDoFiltro(t, META, q("origem=avulso&localizado=true")).ids).toEqual(idsDoFiltro(t, META, q("")).ids);
  });

  it("duplicatas: oculta a cópia cuja principal está no pacote (padrão), só as cópias, todas; com filtro de conversa ou fonte a principal tem de estar nele", () => {
    expect(ids8("")).toEqual([10, 11, 12, 14]); // o 13 é cópia do 10
    expect(ids8("duplicatas=todas")).toEqual([10, 11, 12, 13, 14]);
    expect(ids8("duplicatas=so")).toEqual([13]);
    expect(ids8("conversas=2")).toEqual([13, 14]); // a principal é da conversa 1, fora do filtro: a cópia aparece
    expect(ids8("conversas=1,2")).toEqual([10, 11, 12, 14]); // a principal está no filtro: a cópia continua escondida
    expect(ids8("fontes=9")).toEqual([13, 14]);
    // principal que ficou fora do pacote: a cópia é o único registro
    const sem = juntarBlocos(META8, [{ ...bloco, dpd: [null, null, null, 999, null] }]);
    expect(idsDoFiltro(sem, META8, q("")).ids).toEqual([10, 11, 12, 13, 14]);
  });

  it("com filtro de hash, a principal só esconde a cópia se também tiver o hash", () => {
    const hash = "ab".repeat(32);
    const sob = (mascara: number[]) => {
      const t = juntarBlocos(META8, [{ ...bloco, dpd: [null, null, null, 10, null] }]);
      t.mascarasItens.set(chaveMascara.sha(hash), Uint8Array.from(mascara));
      return idsDoFiltro(t, META8, q(`sha256=${hash}`)).ids;
    };
    expect(sob([0, 0, 0, 1, 0])).toEqual([13]); // só a cópia tem o hash
    expect(sob([1, 0, 0, 1, 0])).toEqual([10]);
  });

  it("facetas de conversa e fonte contam como se só ela estivesse marcada", () => {
    const f = facetasDoFiltro(t8, META8, q("campos=conversas,fontes"));
    expect(f.campos.conversas).toEqual([
      { valor: "1", rotulo: "Grupo Pagamentos", n: 3 },
      { valor: "2", rotulo: "Cláudia", n: 2 }, // a cópia só some se a principal for da mesma conversa: aqui não é
    ]);
    expect(f.campos.fontes).toEqual([
      { valor: "7", n: 3 },
      { valor: "9", n: 2 }, // com a fonte 9 marcada, a principal (fonte 7) está fora e a cópia aparece
    ]);
  });

  it("de qual item é cópia e as outras fontes: a principal e todas as cópias, menos o próprio item", async () => {
    expect(itemDaLinha(t8, META8, 3)).toMatchObject({ duplicata_de: 10, tambem_fontes: [] }); // o 13 é cópia do 10
    expect(itemDaLinha(t8, META8, 0)).toMatchObject({ duplicata_de: null, tambem_fontes: [9] }); // o 10 tem cópia na fonte 9
    (window as unknown as { LEITOR_FRAG: unknown }).LEITOR_FRAG = { c: { "1": { blocos: 0 }, "2": { blocos: 0 } }, b: {}, i: {} };
    const principal = (await detalheDoItem(t8, META8, 10))!;
    expect(principal.outras_fontes.map((x) => x.id)).toEqual([13]);
    const copia = (await detalheDoItem(t8, META8, 13))!;
    expect(copia.outras_fontes.map((x) => x.id)).toEqual([10]);
    expect(errosDoContrato("AudioDetalhe", copia)).toEqual([]);
    expect((await detalheDoItem(t8, META8, 11))!.outras_fontes).toEqual([]);
  });

  it("o combinado: bloco sem padrão de duplicatas (a cópia conta no bloco) e a barra com o padrão", () => {
    const comb = `combinado=${encodeURIComponent(JSON.stringify({ o: "ou", i: [{ f: { itens: "texto" } }] }))}`;
    expect(contagemDoCombinado(t8, META8, q(comb))).toEqual({ total: 2, sem_barra: 3, blocos: [3] }); // com a barra a cópia (13) some; sem ela e no bloco, conta
  });
});

describe("servidor emulado: /meta, /fontes, /marcadores", () => {
  it("conferem com o modelo e contam sobre a tabela", () => {
    const m = metaDoCaso(t, META, "Caso X");
    expect(errosDoContrato("Meta", m)).toEqual([]);
    expect(m).toMatchObject({ caso: "Caso X", total: 5, apagados: 1, tags: ["Pagamento"] });
    expect(m.periodo).toEqual({ de: "2024-03-10 09:00:00", ate: "2024-04-01 08:00:00" });
    expect(m.tipos_item).toEqual({ texto: 3, audio: 1, imagem: 1 });
    expect(m.contas.map((c) => [c.id, c.n, c.fontes])).toEqual([
      [1, 3, [1]],
      [2, 1, [2]],
    ]);
    const f = fontesDoCaso(t, META, "2026-11-13T00:00:00Z");
    expect(errosDoContrato("Fonte", f[0])).toEqual([]);
    expect(f.map((x) => [x.id, x.itens, x.conversas])).toEqual([
      [1, 3, 1],
      [2, 2, 1],
    ]);
    const mk = marcadoresDoCaso(t, META);
    expect(errosDoContrato("ListaMarcadores", mk)).toEqual([]);
    expect(mk.marcadores).toEqual([{ nome: "Pagamento", cor: "#C80000", comentario: "Dinheiro", tecla: null, n: 1 }]);
  });
});

describe("servidor emulado: pacote de uma fonte só", () => {
  it("a coluna omitida pelo exportador vira uma fonte única, com todos os itens", () => {
    const so = juntarBlocos({ ...META, fontes: [] }, [{ ...bloco, fonte: undefined, conta: undefined }]);
    const m = { ...META, fontes: [] };
    const f = fontesDoCaso(so, m, "");
    expect(f.map((x) => [x.id, x.itens, x.rotulo])).toEqual([[1, 5, "Fonte do pacote"]]);
    expect(errosDoContrato("Meta", metaDoCaso(so, m, "X"))).toEqual([]);
    expect(itemDaLinha(so, m, 3)).toMatchObject({ fonte_id: 1, conta_id: null });
  });
});

describe("servidor emulado: /audios/{id}", () => {
  beforeEach(() => {
    // O registro de blocos do leitor (`window.LEITOR_FRAG`) já com a conversa 1: o detalhe não precisa de arquivo.
    (window as unknown as { LEITOR_FRAG: unknown }).LEITOR_FRAG = {
      c: { "1": { blocos: 1 } },
      b: {
        "1-0": [
          {
            id: 10,
            tipo: "texto",
            texto: "Pix de R$ 500 completo",
            sha256: "ab",
            anexos: [
              {
                id: 5,
                seq: 0,
                tipo: "imagem",
                tem_arquivo: true,
                extr: [{ tipo: "ocr", rotulo: "Texto na imagem (OCR)", motor: "tesseract", texto: "R$ 500", conf: 0.9 }],
              },
            ],
          },
        ],
      },
      i: {},
    };
    vi.restoreAllMocks();
  });

  it("junta a linha ao item inteiro do leitor e confere com AudioDetalhe", async () => {
    const d = await detalheDoItem(t, META, 10);
    expect(d).not.toBeNull();
    expect(errosDoContrato("AudioDetalhe", d)).toEqual([]);
    expect(d).toMatchObject({ id: 10, texto: "Pix de R$ 500 completo", sha256: "ab", app: "whatsapp" });
    expect(d!.anexos).toHaveLength(1);
    expect(d!.anexos![0].extracoes).toMatchObject([{ anexo_id: 5, tipo: "ocr", texto: "R$ 500", confianca: 0.9, parametros: { motor: "tesseract" } }]);
  });

  it("vizinhos na conversa (4 de cada lado, só com data), respostas, IA e voz", async () => {
    (window as unknown as { LEITOR_FRAG: unknown }).LEITOR_FRAG = {
      c: { "1": { blocos: 1 }, "2": { blocos: 0 } },
      b: {
        "1-0": [
          { id: 10, tipo: "texto", texto: "a" },
          {
            id: 11,
            tipo: "audio",
            resposta: 10,
            voz: { voz: "Voz 1", pessoa: "Ana", sim: 0.9 },
            ia: { rel: 3, cats: ["armas"], resumo: "r", trechos: [{ texto: "t", confere: 1 }], triagem: "confirmado" },
            mencoes: [{ tipo: "cpf", valor: "1", confere: 1, entidade: "Ana" }],
            coment: { texto: "nota do analista", por: "ana", em: "2024-01-01" },
          },
          { id: 12, tipo: "imagem", resposta: 11 },
        ],
      },
      i: {},
    };
    const d = (await detalheDoItem(t, META, 11))!;
    expect(errosDoContrato("AudioDetalhe", d)).toEqual([]);
    expect(d.contexto_antes.map((x) => x.id)).toEqual([10]);
    expect(d.contexto_depois.map((x) => x.id)).toEqual([12]);
    expect(d.resposta_a?.id).toBe(10);
    expect(d.respondido_por.map((x) => x.id)).toEqual([12]);
    expect(d.llm).toMatchObject({ relevancia: 3, categorias: ["armas"], triagem: "confirmado", mencoes: [{ tipo: "cpf", entidade_nome: "Ana" }] });
    expect(d.falante).toMatchObject({ rotulo: "Voz 1", entidade: "Ana", similaridade: 0.9 });
    expect(d).toMatchObject({ nota: "nota do analista", revisado_por: "ana" });
    expect((await detalheDoItem(t, META, 14))!.contexto_antes).toEqual([]); // o item sem data não tem vizinhos
  });

  it("id que não está no pacote é null (a rota responde 404)", async () => {
    expect(await detalheDoItem(t, META, 999)).toBeNull();
  });
});

describe("servidor emulado: retorno do Google (detalhes, filtros, acessos)", () => {
  // 10 e-mail pessoal, 11 e-mail enviado, 12 arquivo compartilhado, 13 pesquisa, 14 lugar consultado
  const metaG: MetaExplorador = {
    ...META,
    apps: ["email", "google_atividade"],
    origens: ["google"],
    cats_gmail: ["Pessoal"],
    atividades: ["pesquisa"],
    com_det: true,
  };
  const g = juntarBlocos(metaG, [
    {
      ...bloco,
      app: [0, 0, null, 1, 1],
      tit: [0, 1, 0, 1, 0],
      org: [0, 0, 0, 0, 0],
      cgm: [0, null, null, null, null],
      comp: [0, 0, 1, 0, 0],
      ativ: [null, null, null, 0, null],
      lug: [0, 0, 0, 0, 1],
    },
  ]);
  const ids = (m: MetaExplorador, s: string) => idsDoFiltro(g, m, q(`ordem=id&${s}`)).ids;

  it("os quatro filtros e os prontos", () => {
    expect(ids(metaG, "categoria_gmail=Pessoal,Enviados")).toEqual([10, 11]);
    expect(ids(metaG, "categoria_gmail=Pessoal")).toEqual([10]);
    expect(ids(metaG, "compartilhado=true")).toEqual([12]);
    expect(ids(metaG, "atividade=pesquisa")).toEqual([13]);
    expect(ids(metaG, "lugar_consultado=true")).toEqual([14]);
    const prontos = filtrosProntos(g, metaG);
    expect(errosDoContrato("FiltrosProntos", prontos)).toEqual([]);
    const n = Object.fromEntries(prontos.filtros.map((f) => [f.id, f.n]));
    expect(n).toMatchObject({ "emails-pessoais": 2, "drive-compartilhados": 1, "pesquisas-google": 1, "lugares-consultados": 1 });
    expect(facetasDoFiltro(g, metaG, q("campos=categoria_gmail")).campos.categoria_gmail).toEqual([{ valor: "Pessoal", n: 1 }]);
  });

  it("conteúdo: a natureza do item sai do app e do tipo, em filtro, faceta e meta (espelha SQL_CONTEUDO)", () => {
    // 10 e-mail, 11 e-mail, 12 sem app, 13 e 14 atividade do Google
    expect(ids(metaG, "conteudo=email")).toEqual([10, 11]);
    expect(ids(metaG, "conteudo=atividade")).toEqual([13, 14]);
    expect(ids(metaG, "conteudo=conversa")).toEqual([12]);
    expect(ids(metaG, "conteudo=email,atividade&ordem=id")).toEqual([10, 11, 13, 14]);
    // a contagem ignora o próprio filtro: marcar e-mail não zera os outros
    const fac = facetasDoFiltro(g, metaG, q("campos=conteudo&conteudo=email")).campos.conteudo;
    expect(Object.fromEntries(fac.map((c) => [c.valor, c.n]))).toEqual({ email: 2, atividade: 2, conversa: 1 });
  });

  it("sem os detalhes no pacote nada é escondido e os prontos do Google não aparecem", () => {
    const sem = { ...metaG, com_det: false };
    expect(ids(sem, "categoria_gmail=Pessoal&compartilhado=true&atividade=pesquisa&lugar_consultado=true")).toEqual([10, 11, 12, 13, 14]);
    expect(filtrosProntos(g, sem).filtros.filter((f) => /emails|drive|pesquisas|lugares/.test(f.id))).toEqual([]);
  });

  it("detalhes, zip de origem e vínculo do anexo vêm do que o leitor gravou", async () => {
    (window as unknown as { LEITOR_FRAG: unknown }).LEITOR_FRAG = {
      c: { "1": { blocos: 1, zips_google: { "7": { nome: "interno_001.zip" } } } },
      b: {
        "1-0": [
          {
            id: 10,
            tipo: "texto",
            det: { gmail: { categoria: "Pessoal" } },
            google: { interno: 7 },
            origem: [{ arquivo: "externo.zip › interno_001.zip › a.mbox" }],
            anexos: [{ id: 5, seq: 0, tipo: "video", vinculo: "live" }],
          },
          { id: 11, tipo: "texto" },
        ],
      },
      i: {},
    };
    const d = (await detalheDoItem(t, META, 10))!;
    expect(errosDoContrato("AudioDetalhe", d)).toEqual([]);
    expect(d.container).toBe("interno_001.zip");
    expect(d.detalhes).toEqual({ gmail: { categoria: "Pessoal" }, origem: [{ arquivo: "externo.zip › interno_001.zip › a.mbox" }] });
    expect(d.anexos![0].vinculo).toBe("live");
    expect(await detalheDoItem(t, META, 11)).toMatchObject({ detalhes: null, container: null });
  });

  it("No mesmo momento: os acessos do intervalo, com as pontas; pacote sem eles não tem nenhum", async () => {
    const centro = epochDeLocal("2024-03-10 09:00:00", FUSO_PADRAO)!;
    const momento = { ep: [centro], id: [10], conv: [1], fonte: [1], f: [1] };
    const acesso = (id: number) => ({
      id,
      fonte_id: 1,
      fonte_rotulo: null,
      conta: "a@exemplo.com",
      ts_utc: "2024-03-10T12:00:00Z",
      ts_local: "2024-03-10 09:00:00",
      tipo: "login",
      tipo_original: "Login",
      ip: `10.0.0.${id}`,
      android_id: null,
      android_hex: null,
      aparelho: null,
      imeis: [],
      idfv: null,
      user_agent: null,
      agente: null,
      arquivo: null,
      item_id: null,
    });
    // 15 min antes e depois: as duas pontas entram, um segundo além não
    const acessos = { ep: [centro - 901, centro - 900, centro + 900, centro + 901], linhas: [1, 2, 3, 4].map(acesso) };
    const pedir = vi.spyOn(api, "get").mockImplementation((async (c: string) => (c === "/portatil/momento" ? momento : acessos)) as typeof api.get);
    const r = (await momentoDoItem(t, META, q("item=10"))).corpo as { total_acessos: number; acessos: { id: number }[] };
    expect(errosDoContrato("Momento", r)).toEqual([]);
    expect([r.total_acessos, r.acessos.map((a) => a.id)]).toEqual([2, [2, 3]]);
    pedir.mockImplementation((async (c: string) => {
      if (c === "/portatil/momento") return momento;
      throw new Error("ausente");
    }) as typeof api.get);
    expect((await momentoDoItem(t, META, q("item=10"))).corpo).toMatchObject({ acessos: [], total_acessos: 0 });
    pedir.mockRestore();
  });
});

describe("contrato", () => {
  it("recusa campo a mais, campo ausente, tipo errado e enum fora", () => {
    const ok = paginaDeItens(t, META, q()).itens[0];
    const ruim = { ...ok, extra_que_nao_existe: 1, texto: 3, item_tipo: "foto" } as Record<string, unknown>;
    delete ruim.id;
    const erros = errosDoContrato("AudioItem", ruim).join("\n");
    expect(erros).toContain("extra_que_nao_existe: campo que o modelo não tem");
    expect(erros).toContain("id: obrigatório ausente");
    expect(erros).toContain("texto:");
    expect(erros).toContain("item_tipo:");
  });
});

describe("servidor emulado: apagar marcador do analista", () => {
  it("DELETE /marcadores/{nome do analista} responde 200 com o número de itens dele e o some da lista", async () => {
    window.localStorage.clear();
    esquecerEstadoLocal();
    esquecerMarcasEmMemoria();
    esquecerTabela();
    vi.spyOn(api, "get").mockImplementation((async (c: string) => (c === "/portatil/explorador" ? META : bloco)) as typeof api.get);
    const r = await responderEscritaAnalise("DELETE", "/marcadores/Pagamento", {});
    expect(r).toEqual({ corpo: { ok: true, n: 1 } });
    expect(marcadoresDoCaso(t, META).marcadores).toEqual([]);
    expect((await responderEscritaAnalise("DELETE", "/marcadores/Nada", {}))?.status).toBe(404);
    esquecerEstadoLocal();
    esquecerMarcasEmMemoria();
    esquecerTabela();
    window.localStorage.clear();
    vi.restoreAllMocks();
  });
});

describe("OU, E e NÃO por valor", () => {
  const meta = { ...META, imgs: ["arma", "droga"] };
  const tabela = juntarBlocos(meta, [{ ...bloco, img: [[0], [0, 1], [1], [], []] }]);
  const linhas = (query: string) => linhasDoFiltro(clausulas(new URLSearchParams(query), tabela, meta), tabela.n);

  it("E exige cada valor, NÃO tira qualquer um deles e item sem o dado passa no NÃO", () => {
    expect(linhas("e_na_imagem=arma,droga")).toEqual([1]);
    expect(linhas("nao_na_imagem=arma")).toEqual([2, 3, 4]);
    expect(linhas("na_imagem=arma,droga&nao_na_imagem=droga")).toEqual([0]);
    expect(linhas("e_tag=Pagamento")).toEqual([0]);
    expect(linhas("nao_tag=Pagamento")).toEqual([1, 2, 3, 4]);
    expect(linhas("nao_itens=texto")).toEqual([1, 2]);
  });

  it("midia_ausente filtra, exclui, conta nas facetas e entra em meta.tipos_item", () => {
    const tabelaMa = juntarBlocos(META, [{ ...bloco, ma: [0, 1, 1, 0, 0] }]);
    const ls = (query: string) => linhasDoFiltro(clausulas(new URLSearchParams(query), tabelaMa, META), tabelaMa.n);
    expect(ls("itens=midia_ausente")).toEqual([1, 2]);
    expect(ls("nao_itens=midia_ausente")).toEqual([0, 3, 4]);
    expect(ls("itens=imagem&nao_itens=midia_ausente")).toEqual([]);
    expect(ls("itens=texto,midia_ausente")).toEqual([0, 1, 2, 3, 4]);
    const fac = facetasDoFiltro(tabelaMa, META, new URLSearchParams("campos=itens")).campos.itens;
    expect(Object.fromEntries(fac.map((x) => [x.valor, x.n]))).toMatchObject({ texto: 3, midia_ausente: 2, audio: 1, imagem: 1 });
    expect(metaDoCaso(tabelaMa, META, "Teste").tipos_item.midia_ausente).toBe(2);
    expect(metaDoCaso(t, META, "Teste").tipos_item.midia_ausente).toBeUndefined();
  });
});
