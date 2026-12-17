// Estado da página Atividade do aparelho: filtros na URL, o painel e a linha do tempo em páginas.
import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { api } from "@/api/client";
import type { EventoAtividadeAparelho, LinhaDoTempoAtividadeAparelho, PainelAtividadeAparelho } from "@/api/types";
import { useBuscaNaUrl, useEstadoNaUrl } from "@/lib/acervoUrl";

export const POR_PAGINA = 200;

export function useAtividadeAparelho() {
  const { params, ir } = useEstadoNaUrl();
  const fonte = params.get("fonte") ?? "";
  const grupo = params.get("grupo") ?? "";
  const app = params.get("app") ?? "";
  const de = params.get("de") ?? "";
  const ate = params.get("ate") ?? "";
  const q = params.get("q") ?? "";
  const lacuna = params.get("lacuna") ?? "";
  const [texto, setTexto] = useBuscaNaUrl(q, ir);
  const base = { fonte: fonte || undefined, de: de || undefined, ate: ate || undefined };
  const painel = useQuery({
    queryKey: ["atividade-aparelho", "painel", base, lacuna],
    queryFn: () => api.get<PainelAtividadeAparelho>("/atividade-aparelho", { ...base, lacuna_h: lacuna || undefined }),
    placeholderData: keepPreviousData,
  });
  const filtros = { ...base, grupo: grupo || undefined, app: app || undefined, q: q || undefined };
  const lista = useInfiniteQuery({
    queryKey: ["atividade-aparelho", "eventos", filtros],
    initialPageParam: 0,
    queryFn: ({ pageParam }) => api.get<LinhaDoTempoAtividadeAparelho>("/atividade-aparelho/eventos", { ...filtros, pagina: pageParam, limite: POR_PAGINA }),
    getNextPageParam: (ult, todas) => (todas.length * POR_PAGINA < ult.total ? todas.length : undefined),
    placeholderData: keepPreviousData,
  });
  const eventos = useMemo<EventoAtividadeAparelho[]>(() => lista.data?.pages.flatMap((p) => p.eventos) ?? [], [lista.data]);
  const primeira = lista.data?.pages[0];
  return { ir, fonte, grupo, app, de, ate, q, lacuna, texto, setTexto, painel, lista, eventos, total: primeira?.total ?? 0, grupos: primeira?.grupos ?? [] };
}
