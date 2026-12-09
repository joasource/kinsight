// Ids das fontes: o pacote de agora grava o id do caso de cada fonte (`meta.fontes_ids`, na ordem de `meta.fontes`); o anterior
// não, e vale a posição + 1. A coluna da fonte guarda o índice nessa lista (0 quando o pacote tem uma só e a coluna foi omitida).

import type { MetaExplorador } from "../listas";

export const idDaFonte = (meta: MetaExplorador, indice: number | null): number => meta.fontes_ids?.[indice ?? 0] ?? (indice ?? 0) + 1;

/** O índice da fonte de id `id` (o contrário de `idDaFonte`), ou -1. */
export function indiceDaFonte(meta: MetaExplorador, id: number): number {
  const k = meta.fontes_ids?.indexOf(id) ?? -1;
  return k >= 0 ? k : meta.fontes_ids ? -1 : id - 1;
}

/** Os rótulos das fontes: a coluna é omitida quando o pacote tem uma fonte só (não é faceta), e a lista vem vazia. */
export const rotulosDeFonte = (meta: MetaExplorador): string[] =>
  meta.fontes.length ? meta.fontes : meta.fontes_ids?.length ? meta.fontes_ids.map((id) => `fonte #${id}`) : ["Fonte do pacote"];
