// Painel em blocos: ordem, largura e visibilidade de cada bloco e de cada aba, a partir das preferências
// (lib/preferencias.ts, chaves painel.*). Só a lógica, sem React; os blocos se registram em pages/painel/*.tsx.

/** Largura do bloco em sextos da grade (no computador largo; abaixo disso todos ocupam a linha inteira). */
export const LARGURAS = [2, 3, 4, 6] as const;
export type Largura = (typeof LARGURAS)[number];
export const ROTULO_LARGURA: Record<Largura, string> = { 2: "⅓", 3: "½", 4: "⅔", 6: "Inteira" };

/** Id da aba montada pela pessoa com blocos de várias abas. */
export const MINHA = "minha";

/** Posição na ordem guardada; o que nunca foi ordenado (ou é novo numa versão) segue a ordem do código, no fim. */
export function ordenar<T extends { id: string }>(itens: readonly T[], ordem: readonly string[]): T[] {
  const pos = (id: string, i: number) => (ordem.includes(id) ? ordem.indexOf(id) : 1000 + i);
  return itens
    .map((x, i) => ({ x, p: pos(x.id, i) }))
    .sort((a, b) => a.p - b.p)
    .map((a) => a.x);
}

/** Troca a posição de ``id`` para ``destino`` entre ``ids`` e devolve a nova ordem guardada: as outras abas
 * (ids fora de ``ids``) ficam como estavam; a ordem relativa entre abas não importa. */
export function mover(ordem: readonly string[], ids: readonly string[], id: string, destino: number): string[] {
  const nova = ids.filter((x) => x !== id);
  nova.splice(Math.max(0, Math.min(destino, nova.length)), 0, id);
  return [...ordem.filter((x) => !ids.includes(x)), ...nova];
}

/** Largura escolhida (lista "id=N"), ou a padrão do bloco. */
export function largura(larguras: readonly string[], id: string, padrao: Largura): Largura {
  const n = Number(larguras.find((x) => x.startsWith(`${id}=`))?.slice(id.length + 1));
  return (LARGURAS as readonly number[]).includes(n) ? (n as Largura) : padrao;
}

/** Nova lista de larguras com a de ``id`` trocada (a padrão não fica guardada). */
export function comLargura(larguras: readonly string[], id: string, n: Largura, padrao: Largura): string[] {
  const resto = larguras.filter((x) => !x.startsWith(`${id}=`));
  return n === padrao ? resto : [...resto, `${id}=${n}`];
}

export const alternar = (lista: readonly string[], id: string) => (lista.includes(id) ? lista.filter((x) => x !== id) : [...lista, id]);
