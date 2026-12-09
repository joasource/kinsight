import { useQueries, type UseQueryResult } from "@tanstack/react-query";
import { useCallback, useRef, useState } from "react";
import { api } from "@/api/client";
import type { AudioItem, PaginaItens } from "@/api/types";
import type { Filtros } from "@/lib/filtros";
import { juntarPaginas, paginasEntre } from "@/lib/analise";

// Resultado da página Análise por janelas esparsas: ``linhas`` tem o tamanho do resultado inteiro, com as linhas
// ainda não carregadas vazias (a tabela e a galeria desenham um esqueleto nelas). Quem desenha pede as páginas da
// área à vista com ``pedir``; ir para um item longe pede a página dele (posição dada pelo servidor em
// /audios/posicao) sem carregar tudo o que vem antes. Ficam no máximo MAX_PAGINAS páginas ao mesmo tempo.

export const PAGINA = 200;
const MAX_PAGINAS = 30;

export type Linhas = {
  total: number;
  /** Uma posição por item do resultado; vazia (undefined) se a página dela não chegou. */
  linhas: (AudioItem | undefined)[];
  /** Posição de cada item carregado. */
  indice: Map<number, number>;
  /** Nenhuma página chegou ainda (filtro novo). */
  carregando: boolean;
  buscando: boolean;
  erro: Error | null;
};

function combinar(res: UseQueryResult<PaginaItens>[]): Linhas {
  const com = res.filter((r) => r.data);
  const total = com[0]?.data!.total ?? 0;
  const linhas = new Array<AudioItem | undefined>(total);
  const indice = new Map<number, number>();
  for (const r of com)
    r.data!.itens.forEach((a, k) => {
      const i = r.data!.offset + k;
      if (i >= total) return;
      linhas[i] = a;
      indice.set(a.id, i);
    });
  return {
    total,
    linhas,
    indice,
    carregando: !com.length && res.some((r) => r.isPending && !r.error),
    buscando: res.some((r) => r.isFetching),
    erro: (res.find((r) => r.error)?.error as Error | undefined) ?? null,
  };
}

export function useLinhas(filtros: Filtros, ordem: string, direcao: "asc" | "desc") {
  const chave = JSON.stringify([filtros, ordem, direcao]);
  const [pedidas, setPedidas] = useState({ chave, pags: [0] });
  // Páginas do item destacado: nunca saem (sem isso, rolar para longe soltaria a página dele e a tabela, ao achar
  // a posição de novo, pularia de volta).
  const fixas = useRef({ chave, pags: [] as number[] });
  const pags = pedidas.chave === chave ? pedidas.pags : [0];
  const r = useQueries({
    queries: pags.map((n) => ({
      queryKey: ["audios", "analise", filtros, ordem, direcao, n],
      queryFn: () => api.get<PaginaItens>("/audios", { ...filtros, ordem, direcao, offset: n * PAGINA, limit: PAGINA }),
      staleTime: 30_000,
    })),
    combine: combinar,
  });
  const { total, carregando } = r;
  /** Pede as páginas que cobrem as linhas de ``a`` a ``b`` (antes do total chegar, só a primeira existe);
   * ``fixar``: são as do item destacado, que ficam até ele mudar. */
  const pedir = useCallback(
    (a: number, b: number, fixar = false) => {
      const agora = paginasEntre(a, b, PAGINA, carregando ? b + 1 : total);
      if (fixar) fixas.current = { chave, pags: agora };
      const fixadas = fixas.current.chave === chave ? fixas.current.pags : [];
      setPedidas((p) => {
        const antes = p.chave === chave ? p.pags : [0];
        const novas = juntarPaginas(antes, [...new Set([...agora, ...fixadas])], MAX_PAGINAS);
        return novas === antes && p.chave === chave ? p : { chave, pags: novas };
      });
    },
    [chave, total, carregando],
  );
  return { ...r, pedir };
}
