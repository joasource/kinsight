import { CHAVES, type Filtros } from "@/lib/filtros";

// Filtro combinado (o "Filtro Combinado" do IPED): blocos de filtros juntados com E/OU/NÃO, num parâmetro só da URL
// (``combinado``, JSON). Vale junto com os demais filtros da barra (E). O servidor confere e monta o SQL
// (kinsight.query.ler_combinado); aqui só o formato, a descrição em texto e a edição da árvore.

/** Bloco: uma cópia dos filtros (parâmetros da URL) de um pronto, de um salvo ou de uma condição avulsa. */
export type Bloco = { f: Record<string, string>; r?: string; n?: 1 };
/** Grupo: "todos de" (e) ou "qualquer de" (ou). */
export type Grupo = { o: "e" | "ou"; i: No[]; n?: 1 };
export type No = Bloco | Grupo;

export const MAX_BLOCOS = 20;
export const MAX_NIVEIS = 3;

export const ehBloco = (no: No): no is Bloco => "f" in no;

const ehNo = (v: unknown): v is No => {
  if (!v || typeof v !== "object") return false;
  const o = v as Record<string, unknown>;
  if ("f" in o) return !!o.f && typeof o.f === "object";
  return (o.o === "e" || o.o === "ou") && Array.isArray(o.i) && o.i.every(ehNo);
};

/** O combinado da URL como grupo (um bloco sozinho vira um grupo "todos de" com ele); ``null`` se ilegível. */
export function lerCombinado(texto: string | undefined | null): Grupo | null {
  if (!texto) return null;
  try {
    const v: unknown = JSON.parse(texto);
    if (!ehNo(v)) return null;
    return ehBloco(v) ? { o: "e", i: [v] } : v;
  } catch {
    return null;
  }
}

export const textoCombinado = (g: Grupo): string => JSON.stringify(g);

/** Os filtros da barra (sem a busca por significado e sem o próprio combinado) como bloco. */
export function blocoDe(f: Filtros, rotulo?: string): Bloco | null {
  const out: Record<string, string> = {};
  for (const k of CHAVES) if (k !== "modo" && k !== "combinado" && k !== "pendente" && f[k]) out[k] = f[k]!;
  if (f.modo && f.modo !== "exata") delete out.q; // a busca por significado não entra num bloco
  return Object.keys(out).length ? { f: out, ...(rotulo ? { r: rotulo } : {}) } : null;
}

export function contarBlocos(no: No): number {
  return ehBloco(no) ? 1 : no.i.reduce((s, x) => s + contarBlocos(x), 0);
}

/** Profundidade de grupos (o de fora conta 1). */
export function niveis(no: No): number {
  return ehBloco(no) ? 0 : 1 + Math.max(0, ...no.i.map(niveis));
}

/** Os blocos na ordem em que aparecem (a mesma das contagens do servidor). */
export function blocos(no: No): Bloco[] {
  return ehBloco(no) ? [no] : no.i.flatMap(blocos);
}

/** A expressão em texto: "pix OU (conversa E NÃO madrugada)". ``nomeBloco`` descreve o bloco sem rótulo. */
export function descrever(no: No, nomeBloco: (b: Bloco) => string, dentro = false): string {
  let t: string;
  if (ehBloco(no)) t = no.r || nomeBloco(no);
  else {
    const partes = no.i.map((x) => descrever(x, nomeBloco, true));
    t = partes.join(no.o === "e" ? " E " : " OU ");
    if ((dentro || no.n) && partes.length > 1) t = `(${t})`;
  }
  return no.n ? `NÃO ${t}` : t;
}

// ─── Edição pelo caminho (índices a partir do grupo de fora) ───

export type Caminho = number[];

export function trocar(g: Grupo, cam: Caminho, fn: (no: No) => No | null): Grupo {
  if (!cam.length) return fn(g) as Grupo;
  const [k, ...resto] = cam;
  const filho = g.i[k];
  const novo = resto.length ? (ehBloco(filho) ? filho : trocar(filho, resto, fn)) : fn(filho);
  const i = novo ? g.i.map((x, j) => (j === k ? novo : x)) : g.i.filter((_, j) => j !== k);
  return { ...g, i };
}

export const tirar = (g: Grupo, cam: Caminho) => trocar(g, cam, () => null);
export const negar = (g: Grupo, cam: Caminho) =>
  trocar(g, cam, (no) => {
    const { n, ...resto } = no;
    return n ? (resto as No) : { ...no, n: 1 };
  });
export const juntar = (g: Grupo, cam: Caminho, no: No) => trocar(g, cam, (x) => (ehBloco(x) ? x : { ...x, i: [...x.i, no] }));

/** Tira os grupos vazios (um grupo sem nada não vale no servidor); o de fora fica. */
export function limparVazios(g: Grupo): Grupo {
  const i = g.i.map((x) => (ehBloco(x) ? x : limparVazios(x))).filter((x) => ehBloco(x) || x.i.length > 0);
  return { ...g, i };
}

// ─── Combinados salvos (preferência "filtros.combinados", do usuário, por caso) ───

export type CombinadoSalvo = { caso: string; nome: string; combinado: string; texto: string };

const SEP = "|";

export function lerCombinadoSalvo(texto: string): CombinadoSalvo | null {
  const a = texto.indexOf(SEP);
  const b = texto.indexOf(SEP, a + 1);
  if (a < 0 || b < 0) return null;
  const combinado = texto.slice(b + 1);
  if (!lerCombinado(combinado)) return null;
  return { caso: texto.slice(0, a), nome: texto.slice(a + 1, b), combinado, texto };
}

/** Texto gravado na preferência: "caso|nome|json" (o nome perde o "|"). */
export function combinadoParaTexto(nome: string, g: Grupo, caso: string): string | null {
  const limpo = nome.replaceAll(SEP, "/").replace(/\s+/g, " ").trim().slice(0, 60);
  return limpo && contarBlocos(g) ? [caso, limpo, textoCombinado(g)].join(SEP) : null;
}

export function combinadosDoCaso(lista: readonly string[], caso: string | undefined): CombinadoSalvo[] {
  return lista.map(lerCombinadoSalvo).filter((s): s is CombinadoSalvo => !!s && s.caso === (caso ?? ""));
}

/** Mesma expressão (o JSON pode vir com as chaves em outra ordem). */
export function mesmoCombinado(a: string | undefined, b: string | undefined): boolean {
  if (!a || !b) return !a && !b;
  const ga = lerCombinado(a);
  const gb = lerCombinado(b);
  return !!ga && !!gb && JSON.stringify(normal(ga)) === JSON.stringify(normal(gb));
}

function normal(no: No): unknown {
  if (ehBloco(no)) return [Object.entries(no.f).sort(([x], [y]) => x.localeCompare(y)), no.r ?? "", no.n ?? 0];
  return [no.o, no.n ?? 0, no.i.map(normal)];
}
