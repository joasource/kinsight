import { describe, expect, it } from "vitest";
import fixture from "./busca.fixture.json";
import { type Fatia, type Fonte, MAX_BLOCOS_FRASE, MotorBusca, chavePrefixo, quebrar } from "./buscaItens";
import { type MetaExplorador, juntarBlocos } from "./listas";

// Itens: id → texto. O índice é montado aqui como o exportador monta (palavra → ids em diferença, fatia pelo prefixo).
function montar(
  itens: Record<number, { conv: number; texto: string; de?: number }>,
  conversas: Record<string, string> = { "1": "Grupo do trabalho", "2": "Família" },
) {
  const ids = Object.keys(itens).map(Number);
  const meta: MetaExplorador = {
    total: ids.length,
    blocos: 1,
    tipos: ["texto"],
    apps: ["whatsapp"],
    remetentes: ["Marcos Pinto", "Ana"],
    marcadores: [],
    marcadores_info: [],
    marcadores_paleta: [],
    fontes: [],
    contas: [],
    tconvs: [],
    status: [],
    cats: [],
    imgs: [],
    triagens: [],
    analisados: 0,
    com_voz: 0,
    exts: [],
    transcricoes: [],
    com_rev: 0,
    verificados: 0,
    midia_pacote: false,
    so_miniatura_backup: 0,
    pessoas: [],
    identificadores_itens: false,
    hashes: false,
    com_midia: 0,
    conversas,
  };
  const t = juntarBlocos(meta, [
    {
      ts: ids.map(() => "2024-01-01T10:00:00Z"),
      id: ids,
      conv: ids.map((i) => itens[i].conv),
      tipo: ids.map(() => 0),
      app: ids.map(() => 0),
      de: ids.map((i) => itens[i].de ?? null),
      tit: ids.map(() => 0),
      rel: ids.map(() => null),
      apag: ids.map(() => 0),
      anexo: ids.map(() => 0),
      marc: ids.map(() => []),
      previa: ids.map((i) => itens[i].texto.slice(0, 20)),
      arq: ids.map(() => null),
    },
  ]);
  const fatias = new Map<string, Fatia>();
  const porPalavra = new Map<string, number[]>();
  for (const id of ids) for (const p of new Set(quebrar(itens[id].texto))) porPalavra.set(p, [...(porPalavra.get(p) ?? []), id]);
  for (const [p, lista] of porPalavra) {
    const o = [...lista].sort((a, b) => a - b);
    const f = fatias.get(chavePrefixo(p)) ?? {};
    f[p] = [o[0], ...o.slice(1).map((x, k) => x - o[k])];
    fatias.set(chavePrefixo(p), f);
  }
  const lidas: string[] = [];
  const conversasLidas: number[] = [];
  const fonte: Fonte = {
    async fatia(pre) {
      lidas.push(pre);
      return fatias.get(pre) ?? null;
    },
    async textosDaConversa(conv) {
      conversasLidas.push(conv);
      return new Map(ids.filter((i) => itens[i].conv === conv).map((i) => [i, itens[i].texto]));
    },
  };
  const achar = async (q: string) => {
    const r = await new MotorBusca(fonte).buscar(q, t, meta);
    return { ...r, ids: r.mascara ? ids.filter((_, i) => r.mascara![i]) : null };
  };
  return { t, meta, fonte, lidas, conversasLidas, achar };
}

describe("quebra em palavras (a mesma do exportador)", () => {
  it("bate com o Python em todos os textos da fixture", () => {
    for (const c of fixture) {
      expect([...new Set(quebrar(c.texto))].sort(), c.texto).toEqual(c.palavras);
      expect([...new Set(quebrar(c.texto).map(chavePrefixo))].sort(), c.texto).toEqual(c.prefixos);
    }
  });
});

describe("busca por item", () => {
  const base = {
    1: { conv: 1, texto: "Pagamento da obra amanhã, depósito na conta da Marta" },
    2: { conv: 1, texto: "O pagamento já foi feito. Casa branca no fim da rua" },
    3: { conv: 2, texto: "Casa na praia, branca e azul", de: 0 },
    4: { conv: 2, texto: "nada a ver" },
  };
  it("acha palavra do fim de texto longo, por começo de palavra, sem acento nem caixa", async () => {
    const { achar } = montar(base);
    expect((await achar("MART")).ids).toEqual([1]);
    expect((await achar("deposito")).ids).toEqual([1]);
    expect((await achar("pagament")).ids).toEqual([1, 2]);
  });
  it("E entre palavras e OU entre termos (E liga mais forte)", async () => {
    const { achar } = montar(base);
    expect((await achar("pagamento obra")).ids).toEqual([1]);
    expect((await achar("obra OU praia")).ids).toEqual([1, 3]);
    expect((await achar("pagament NÃO obra")).ids).toEqual([2]);
    expect((await achar("pagament -obra")).ids).toEqual([2]);
    expect((await achar("pagamento feito OU praia")).ids).toEqual([2, 3]);
  });
  it("frase entre aspas é conferida na ordem das palavras", async () => {
    const { achar, conversasLidas } = montar(base);
    const r = await achar('"casa branca"');
    expect(r.ids).toEqual([2]); // o 3 tem as duas palavras, mas não seguidas
    expect(r.fraseNaoConferida).toBe(false);
    expect(conversasLidas.length).toBeGreaterThan(0);
  });
  it("acima do limite de blocos a frase fica só com as palavras no mesmo item e avisa", async () => {
    const { t, meta, fonte } = montar({ 1: { conv: 1, texto: "casa branca" }, 2: { conv: 2, texto: "branca casa" } });
    expect(MAX_BLOCOS_FRASE).toBe(40);
    const r = await new MotorBusca(fonte, 1).buscar('"casa branca"', t, meta); // 2 conversas = 2 blocos > 1
    expect(Array.from(r.mascara!)).toEqual([1, 1]);
    expect(r.fraseNaoConferida).toBe(true);
  });
  it("o nome do remetente e da conversa também contam", async () => {
    const { achar } = montar(base);
    expect((await achar("marcos")).ids).toEqual([3]);
    expect((await achar("família")).ids).toEqual([3, 4]);
    expect((await achar("familia praia")).ids).toEqual([3]);
  });
  it("termo curto é ignorado com aviso; consulta vazia não restringe; carrega só a fatia usada", async () => {
    const { achar, lidas } = montar(base);
    const r = await achar("x pagamento");
    expect(r.ignorados).toEqual(["x"]);
    expect(r.ids).toEqual([1, 2]);
    expect(lidas).toEqual([chavePrefixo("pagamento")]);
    expect((await achar("  ")).mascara).toBeNull();
  });
});
