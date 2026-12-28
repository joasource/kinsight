// O que o analista escolheu na mesa do cruzamento (guardado na URL) e o que isso deixa das listas que a página recebe.
// Tudo é feito no navegador: o servidor manda o cruzamento inteiro numa consulta.
import type { ArquivoCruzado, Cruzamento, Dialogo, MomentoForaDoPadrao, NumeroCruzado } from "@/api/types";
import { porConversa } from "./Arquivos";
import { type Fontes, nomeDialogo } from "./comum";
import { aparelhosDo, casaNumero } from "./Numeros";
import { VISOES, type Visao } from "./paineis";

export const FILTROS_DE_NUMERO = ["conversa", "tres", "agenda"] as const;
export type FiltroDeNumero = (typeof FILTROS_DE_NUMERO)[number];

export type Escolhas = {
  ver: Visao;
  /** Fontes marcadas: só o que está em todas elas. */
  fontes: number[];
  /** Linha escolhida (``n:``, ``d:``, ``a:`` ou ``m:``), a que o detalhe mostra. */
  sel: string | null;
  q: string;
  numeros: FiltroDeNumero[];
  faltam: boolean;
  tipos: string[];
};

const lista = (v: string | null) => (v ? [...new Set(v.split(",").filter(Boolean))] : []);

export function lerEscolhas(sp: URLSearchParams): Escolhas {
  const ver = sp.get("ver") as Visao;
  return {
    ver: VISOES.includes(ver) ? ver : "numeros",
    fontes: lista(sp.get("fontes"))
      .map(Number)
      .filter((n) => Number.isInteger(n) && n > 0)
      .sort((a, b) => a - b),
    sel: sp.get("sel") || null,
    q: sp.get("q") ?? "",
    numeros: FILTROS_DE_NUMERO.filter((f) => lista(sp.get("num")).includes(f)),
    faltam: sp.get("faltam") === "1",
    tipos: lista(sp.get("tipos")),
  };
}

/** A URL com as mudanças, sem os valores padrão. */
export function comEscolhas(sp: URLSearchParams, m: Partial<Escolhas>): URLSearchParams {
  const p = new URLSearchParams(sp);
  const por = (chave: string, v: string | null) => (v ? p.set(chave, v) : p.delete(chave));
  if (m.ver !== undefined) por("ver", m.ver === "numeros" ? null : m.ver);
  if (m.fontes !== undefined) por("fontes", m.fontes.join(","));
  if (m.sel !== undefined) por("sel", m.sel);
  if (m.q !== undefined) por("q", m.q);
  if (m.numeros !== undefined) por("num", m.numeros.join(","));
  if (m.faltam !== undefined) por("faltam", m.faltam ? "1" : null);
  if (m.tipos !== undefined) por("tipos", m.tipos.join(","));
  return p;
}

export const SEM_FILTROS: Partial<Escolhas> = { fontes: [], q: "", numeros: [], faltam: false, tipos: [] };

/** Quantos filtros há para limpar. */
export const filtrosLigados = (e: Escolhas) => [e.fontes.length, e.q.trim(), e.numeros.length, e.faltam, e.tipos.length].filter(Boolean).length;

const emTodas = (ids: number[], marcadas: number[]) => marcadas.every((f) => ids.includes(f));

export const fontesDoNumero = (n: NumeroCruzado) => Object.keys(n.por_fonte).map(Number);
export const fontesDoArquivo = (a: ArquivoCruzado) => [...new Set(a.itens.map((i) => i.fonte_id))].sort((x, y) => x - y);

export function atendeNumero(n: NumeroCruzado, filtro: FiltroDeNumero, fontes: Fontes, marcadas: number[]): boolean {
  if (filtro === "agenda") return Object.values(n.por_fonte).some((d) => d.contato);
  if (filtro === "tres") return aparelhosDo(n, fontes) > 2;
  // dentro de um par, "conversa em 2+" é conversa nas duas do par (a contagem do mapa)
  if (marcadas.length === 2) return marcadas.every((f) => n.por_fonte[String(f)]?.conversas.length);
  return aparelhosDo(n, fontes, true) > 1;
}

export function resumoDialogo(d: Dialogo) {
  const datas = (v: (string | null)[]) => v.filter((x): x is string => !!x).sort();
  return {
    faltam: d.lados.reduce((a, l) => a + l.so_no_periodo, 0),
    fora: d.lados.reduce((a, l) => a + l.so_neste - l.so_no_periodo, 0),
    de: datas(d.lados.map((l) => l.de))[0] ?? null,
    ate: datas(d.lados.map((l) => l.ate)).at(-1) ?? null,
  };
}

export function resumoArquivo(a: ArquivoCruzado) {
  const conversas = porConversa(a.itens);
  return {
    conversas,
    ocorrencias: a.itens.length,
    primeira:
      a.itens
        .map((i) => i.ts_local)
        .filter((x): x is string => !!x)
        .sort()[0] ?? null,
  };
}

/** As listas da página: ``escopo`` é o que está nas fontes marcadas; ``achado``, o que os filtros deixam. */
export function filtrar(c: Cruzamento, fontes: Fontes, e: Escolhas) {
  const m = e.fontes;
  const escopo = {
    numeros: (c.numeros ?? []).filter((n) => emTodas(fontesDoNumero(n), m)),
    grupos: (c.grupos ?? []).filter((d) => emTodas(d.fontes, m)),
    entre: (c.entre_aparelhos ?? []).filter((d) => emTodas(d.fontes, m)),
    arquivos: (c.arquivos ?? []).filter((a) => emTodas(fontesDoArquivo(a), m)),
  };
  const buscados = escopo.numeros.filter((n) => casaNumero(n, e.q));
  const comFalta = (d: Dialogo) => !e.faltam || resumoDialogo(d).faltam > 0;
  return {
    escopo,
    /** Base das contagens dos filtros de número: a busca vale, os próprios filtros não. */
    buscados,
    achado: {
      numeros: buscados.filter((n) => e.numeros.every((f) => atendeNumero(n, f, fontes, m))),
      grupos: escopo.grupos.filter(comFalta),
      entre: escopo.entre.filter(comFalta),
      arquivos: escopo.arquivos.filter((a) => !e.tipos.length || e.tipos.includes(a.tipo)),
    },
  };
}

/** O total que o servidor conhece para as fontes marcadas: nenhuma ou um par. Com outra marcação ele não existe, e o que
 * a página recebeu (cortado) não pode passar por total. */
export function totalDoEscopo(c: Cruzamento, marcadas: number[], campo: "numeros" | "arquivos"): number | null {
  if (!marcadas.length) return (campo === "numeros" ? c.numeros_total : c.arquivos_total) ?? 0;
  if (marcadas.length !== 2) return null;
  return c.pares?.find((p) => p.a === marcadas[0] && p.b === marcadas[1])?.[campo] ?? null;
}

export type Ordem = { coluna: string; desc: boolean };

/** Ordena sem perder a ordem do servidor nos empates; o que não tem valor vai para o fim nos dois sentidos. */
export function ordenar<T>(linhas: T[], valor: (x: T) => number | string | null, desc: boolean): T[] {
  const sinal = desc ? -1 : 1;
  return [...linhas].sort((a, b) => {
    const [x, y] = [valor(a), valor(b)];
    if (x === null || y === null) return Number(x === null) - Number(y === null);
    return sinal * (typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y), "pt-BR"));
  });
}

export const chaveMomento = (m: MomentoForaDoPadrao) => `m:${m.tipo}|${m.inicio_ts}|${m.unidades.map((u) => u.id).join(".")}`;
export const chaveNumero = (n: NumeroCruzado) => `n:${n.numero}`;
export const chaveDialogo = (d: Dialogo) => `d:${d.dialogo_id}`;
export const chaveArquivo = (a: ArquivoCruzado) => `a:${a.sha256}`;

export const nomeDoNumero = (n: NumeroCruzado) => n.rotulo ?? Object.values(n.por_fonte).flatMap((d) => d.nomes)[0] ?? null;
export { nomeDialogo };
