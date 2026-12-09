import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { api } from "@/api/client";
import type { PosicaoItem } from "@/api/types";
import { useIrParaItem } from "@/components/IrParaItem";
import { useToast } from "@/components/ui";
import type { Filtros } from "@/lib/filtros";

/** Posição do item destacado no resultado e a busca por itens que o analista pediu (Ir para item, Destacar na tabela). */
export function useProcurarItem({
  filtros,
  ordem,
  direcao,
  sel,
  indice,
  carregando,
  porSignificado,
  total,
  pedir,
  destacar,
  irSemFiltros,
}: {
  filtros: Filtros;
  ordem: string;
  direcao: "asc" | "desc";
  sel: number | null;
  indice: Map<number, number>;
  carregando: boolean;
  porSignificado: boolean;
  total: number;
  pedir: (a: number, b: number, fixar?: boolean) => void;
  destacar: (id: number | null) => void;
  irSemFiltros: (id: number) => void;
}) {
  const toast = useToast();
  // Item destacado fora do que já veio (Ir para item, relacionamento, endereço com ?audio=): o servidor diz a posição
  // dele no resultado, a página dela é pedida e a tabela rola até lá.
  const procurarPos = sel != null && !indice.has(sel) && !carregando && !porSignificado && total > 0;
  const posQ = useQuery({
    queryKey: ["audios", "posicao", filtros, ordem, direcao, sel],
    queryFn: () => api.get<PosicaoItem>("/audios/posicao", { ...filtros, ordem, direcao, id: sel! }),
    enabled: procurarPos,
    staleTime: 30_000,
  });
  const idx = sel == null ? -1 : (indice.get(sel) ?? (procurarPos ? (posQ.data?.posicao ?? -1) : -1));
  useEffect(() => {
    if (idx >= 0) pedir(idx - 50, idx + 50, true);
  }, [idx, pedir]);
  // Destacar pedido pelo analista (Ir para item, Destacar na tabela): se o item não está no resultado, avisa e
  // oferece tirar os filtros (filtro que muda e tira o destacado do resultado não avisa).
  const procurado = useRef<number | null>(null);
  const procurar = (id: number) => {
    procurado.current = id;
    destacar(id);
  };
  const irParaItem = useIrParaItem(procurar);
  // sem lista de dependências de propósito: confere a cada render, quando o resultado ou a posição chegam
  useEffect(() => {
    const id = procurado.current;
    if (id == null || id !== sel || carregando) return;
    if (indice.has(id) || (posQ.data?.posicao ?? null) != null) procurado.current = null;
    else if (porSignificado || posQ.data) {
      procurado.current = null;
      toast(
        porSignificado
          ? `O item #${id} não está entre os resultados carregados da busca por significado.`
          : `O item #${id} não está no resultado com os filtros atuais.`,
        "erro",
        { rotulo: "Tirar filtros e ir", fazer: () => irSemFiltros(id) },
      );
    }
  });
  return { idx, procurar, irParaItem };
}
