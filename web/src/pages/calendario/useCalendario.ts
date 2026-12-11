// Estado da página Calendário: visão, filtros e evento aberto na URL; calendários, a lista por dia e o mês.
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useRef } from "react";
import { api } from "@/api/client";
import type { Calendarios, EventoAcervo, ListaEventos, LocalEvento } from "@/api/types";
import { useAlvoDeMarcador, useBuscaNaUrl, useEstadoNaUrl } from "@/lib/acervoUrl";
import { limitesDoMes, mesDoDia } from "./dias";

export const POR_PAGINA = 200;
const MAX_MES = 1000;

export function useCalendario() {
  const { params, ir } = useEstadoNaUrl();
  const visao = params.get("visao") === "mes" ? "mes" : "lista";
  const calendario = params.get("calendario") ?? "";
  const de = params.get("de") ?? "";
  const ate = params.get("ate") ?? "";
  const q = params.get("q") ?? "";
  const itemParam = Number.parseInt(params.get("item") ?? "", 10);
  const item = Number.isFinite(itemParam) ? itemParam : null;
  const conversa = params.get("conversa");
  const [texto, setTexto] = useBuscaNaUrl(q, ir);

  const calendarios = useQuery({ queryKey: ["marcadores", "calendario", "calendarios"], queryFn: () => api.get<Calendarios>("/calendario/calendarios") });
  const mes = params.get("mes") ?? mesDoDia(calendarios.data?.ultimo_dia ?? new Date().toISOString().slice(0, 10));

  // link de conversa ou de item de acervo: o servidor diz o calendário, o dia e o item; a lista passa a mostrar o dia do evento
  const entrou = useRef(conversa != null || (item != null && !de && !ate && !calendario && !params.get("mes")));
  const local = useQuery({
    queryKey: ["calendario", "localizar", conversa, item],
    queryFn: () => api.get<LocalEvento>("/calendario/localizar", conversa ? { conversa } : { item: item! }),
    enabled: conversa != null || entrou.current,
    retry: false,
  });
  useEffect(() => {
    if (!entrou.current || !(local.data || local.isError)) return;
    entrou.current = false;
    const d = local.data?.dia ?? null;
    ir({ calendario: local.data ? String(local.data.calendario) : null, de: d, ate: d, mes: d ? mesDoDia(d) : null, conversa: null }, true);
  }, [local.data, local.isError, ir]);

  const filtros = { calendario: calendario || undefined, q: q || undefined };
  const lista = useInfiniteQuery({
    queryKey: ["marcadores", "calendario", "lista", filtros, de, ate],
    initialPageParam: 0,
    queryFn: ({ pageParam }) =>
      api.get<ListaEventos>("/calendario/eventos", { ...filtros, de: de || undefined, ate: ate || undefined, pagina: pageParam, limite: POR_PAGINA }),
    getNextPageParam: (ult, todas) => (todas.length * POR_PAGINA < ult.total ? todas.length : undefined),
    enabled: visao === "lista" && !conversa && !entrou.current,
  });
  const eventos = useMemo<EventoAcervo[]>(() => lista.data?.pages.flatMap((p) => p.itens) ?? [], [lista.data]);
  const total = lista.data?.pages[0]?.total ?? 0;

  const limites = limitesDoMes(mes);
  const doMes = useQuery({
    queryKey: ["marcadores", "calendario", "mes", filtros, mes],
    queryFn: () => api.get<ListaEventos>("/calendario/eventos", { ...filtros, ...limites, limite: MAX_MES }),
    enabled: visao === "mes" && !conversa && !entrou.current,
  });
  // o evento aberto: o da lista ou do mês já carregado; fora deles, busca o dia dele
  const noRecorte = useMemo(() => [...eventos, ...(doMes.data?.itens ?? [])].find((e) => e.id === item) ?? null, [eventos, doMes.data, item]);
  const doDia = useQuery({
    queryKey: ["marcadores", "calendario", "item", item],
    queryFn: () => api.get<ListaEventos>("/calendario/eventos", { item: item!, limite: 1 }),
    enabled: item != null && !noRecorte,
  });
  const aberto = noRecorte ?? doDia.data?.itens.find((e) => e.id === item) ?? null;
  const marcacao = useAlvoDeMarcador(item, [visao, calendario, de, ate, q, mes], "Abra um evento ou selecione eventos");
  return {
    params,
    ir,
    visao,
    calendario,
    de,
    ate,
    q,
    item,
    mes,
    texto,
    setTexto,
    calendarios,
    local,
    lista,
    eventos,
    total,
    doMes,
    doDia,
    aberto,
    ...marcacao,
  };
}
