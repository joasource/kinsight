// Filtros por pessoa, identificador e arquivo (hash) da Análise do pacote (21.4, 3e). O dado vem em fatias que só se leem quando o
// filtro é usado (export/portatil/mascaras.py); aqui cada um vira uma máscara de linhas (`Uint8Array`, como a busca por texto) guardada
// em `t.mascarasItens`, sob uma chave de nome próprio (`pessoa:12`, `ident:cpf:123…`, `sha:ab01…`). Ao contrário do texto, que cai na
// prévia enquanto a máscara não chega, estes não têm plano B: enquanto a fatia carrega ninguém passa e a tela diz "Procurando…".
// As contagens por opção são fixas (o total de cada pessoa vem no índice): a máscara só existe depois de escolhida.

import { chavePrefixo } from "./buscaItens";
import type { TabelaExplorador } from "./listas";

/** Fatia de hashes ou de identificadores: valor → ids em diferença. */
export type FatiaValores = Record<string, number[]>;
/** Os dados de uma pessoa: as conversas dela no pacote e os itens que a citam fora dessas conversas (em diferença). */
export interface DadosPessoa {
  conversas: number[];
  itens: number[];
}

/** Como o navegador chega aos dados: injetado para o teste não depender de `window`. */
export interface FonteMascaras {
  pessoa(id: number): Promise<DadosPessoa | null>;
  identificador(tipo: string, valor: string): Promise<FatiaValores | null>;
  hash(prefixo2: string): Promise<FatiaValores | null>;
}

export const chaveMascara = {
  pessoa: (id: number | string) => `pessoa:${id}`,
  identificador: (valor: string) => `ident:${valor}`,
  sha: (hash: string) => `sha:${hash}`,
};

/** O tipo do identificador como parte do nome da fatia (`nome_seguro` em mascaras.py). */
export const nomeSeguro = (tipo: string): string => tipo.toLowerCase().replace(/[^a-z0-9_]/g, "_");

/** Menor hash aceito: abaixo disso casaria itens demais para dizer alguma coisa. */
export const MIN_HASH = 8;

/** O hash digitado como o índice o guarda (hexadecimal minúsculo, até 64 caracteres: o SHA-256 inteiro), ou null se não serve (curto ou não
 * hexadecimal). Aceita SHA-256 ou MD5 inteiros ou o começo deles (8 caracteres em diante). */
export function normalizarHash(texto: string): string | null {
  const h = texto.trim().toLowerCase();
  return /^[0-9a-f]+$/.test(h) && h.length >= MIN_HASH ? h.slice(0, 64) : null;
}

/** "tipo:valor" do identificador, ou null se não tem as duas partes. */
export function partirIdentificador(texto: string): { tipo: string; valor: string } | null {
  const i = texto.indexOf(":");
  if (i < 1 || i === texto.length - 1) return null;
  return { tipo: texto.slice(0, i), valor: texto.slice(i + 1) };
}

/** O que o Explorador do pacote leva dos filtros por pessoa e identificador (a meta da tabela, que vai junto da página): quem tem itens e se há
 * fatias de identificador. Vazio quando o pacote não tem o Explorador. */
export function filtrosDeMascaraDoPacote(): { pessoas: Set<number>; identificadores: boolean } {
  const meta = window.K?.dados?.["/portatil/explorador"] as { pessoas?: { id: number }[]; identificadores_itens?: boolean } | undefined;
  return { pessoas: new Set((meta?.pessoas ?? []).map((p) => p.id)), identificadores: !!meta?.identificadores_itens };
}

export function decodificar(dif: number[]): number[] {
  const ids: number[] = [];
  let a = 0;
  for (let i = 0; i < dif.length; i++) ids.push((a = i === 0 ? dif[0] : a + dif[i]));
  return ids;
}

const linhasDoId = new WeakMap<TabelaExplorador, Map<number, number>>();
function porId(t: TabelaExplorador): Map<number, number> {
  let m = linhasDoId.get(t);
  if (!m) linhasDoId.set(t, (m = new Map(t.id.map((id, i) => [id, i]))));
  return m;
}

/** As linhas da tabela dos itens `ids` (os que não estão na tabela não contam: o recorte já os tirou). */
export function mascaraDeIds(t: TabelaExplorador, ids: Iterable<number>): Uint8Array {
  const m = new Uint8Array(t.n);
  const mapa = porId(t);
  for (const id of ids) {
    const i = mapa.get(id);
    if (i !== undefined) m[i] = 1;
  }
  return m;
}

/** Pessoa: os itens das conversas dela (expandidos pelas linhas da tabela) mais os que a citam. É o filtro da interface: cita a pessoa
 * ou é de conversa com ela. */
export function mascaraPessoa(t: TabelaExplorador, d: DadosPessoa): Uint8Array {
  const m = mascaraDeIds(t, decodificar(d.itens));
  const conv = new Set(d.conversas);
  if (conv.size) for (let i = 0; i < t.n; i++) if (conv.has(t.conv[i])) m[i] = 1;
  return m;
}

/** Hash: os itens cujo SHA-256 ou MD5 (do item ou de um anexo) começa pelo que foi digitado (ou é ele inteiro). */
export function mascaraHash(t: TabelaExplorador, fatia: FatiaValores | null, hash: string): Uint8Array {
  const ids: number[] = [];
  // A chave é o hash inteiro (pacote da etapa 8 da Análise igual) ou, nos anteriores, os 16 primeiros caracteres: casa nos dois sentidos.
  if (fatia) for (const [p, dif] of Object.entries(fatia)) if (p.startsWith(hash) || hash.startsWith(p)) ids.push(...decodificar(dif));
  return mascaraDeIds(t, ids);
}

export function mascaraIdentificador(t: TabelaExplorador, fatia: FatiaValores | null, valor: string): Uint8Array {
  return mascaraDeIds(t, fatia?.[valor] ? decodificar(fatia[valor]) : []);
}

/** Resolve a máscara de uma chave (`pessoa:`, `ident:`, `sha:`) lendo só a fatia que ela pede. Guarda o que já leu. */
export class MotorMascaras {
  private lidas = new Map<string, Promise<unknown>>();
  constructor(private fonte: FonteMascaras) {}

  private uma<T>(chave: string, ler: () => Promise<T>): Promise<T> {
    let p = this.lidas.get(chave);
    if (!p) this.lidas.set(chave, (p = ler()));
    return p as Promise<T>;
  }

  async resolver(chave: string, t: TabelaExplorador): Promise<Uint8Array> {
    const [tipo, ...resto] = chave.split(":");
    const valor = resto.join(":");
    if (tipo === "pessoa") {
      const d = await this.uma(chave, () => this.fonte.pessoa(Number(valor)));
      return d ? mascaraPessoa(t, d) : new Uint8Array(t.n);
    }
    if (tipo === "ident") {
      const p = partirIdentificador(valor);
      if (!p) return new Uint8Array(t.n);
      const fatia = await this.uma(`i:${nomeSeguro(p.tipo)}/${chavePrefixo(p.valor)}`, () => this.fonte.identificador(p.tipo, p.valor));
      return mascaraIdentificador(t, fatia, p.valor);
    }
    if (tipo === "sha") {
      const fatia = await this.uma(`h:${valor.slice(0, 2)}`, () => this.fonte.hash(valor.slice(0, 2)));
      return mascaraHash(t, fatia, valor);
    }
    return new Uint8Array(t.n);
  }
}
