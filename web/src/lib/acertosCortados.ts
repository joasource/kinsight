import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { api } from "@/api/client";
import type { AudioItem } from "@/api/types";
import { useAtraso } from "@/lib/atraso";

const NENHUM: ReadonlySet<number> = new Set();

/** A busca dentro da conversa roda no navegador e não vê o que foi cortado dos textos enormes: para esses itens, quem
 * responde é o servidor. Sem texto cortado na lista, nada é consultado. */
export function useAcertosCortados(itens: AudioItem[] | undefined, busca: string): ReadonlySet<number> {
  const cortado = useMemo(() => !!itens?.some((a) => a.anexos?.some((n) => n.extracoes?.some((e) => e.texto_total))), [itens]);
  const q = useAtraso(busca.trim(), 300);
  const r = useQuery({
    queryKey: ["acertos-cortados", q],
    queryFn: () => api.get<{ itens: number[] }>("/audios/acertos-cortados", { q }),
    enabled: cortado && !!q,
  });
  // Só vale para o texto que está digitado agora (não o da consulta anterior).
  const ids = cortado && q === busca.trim() ? r.data?.itens : undefined;
  return useMemo(() => (ids?.length ? new Set(ids) : NENHUM), [ids]);
}
