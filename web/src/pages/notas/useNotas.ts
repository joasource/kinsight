// Estado da página Notas: filtros e nota aberta na URL, contas, lista em páginas e a nota inteira.
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useEffect, useMemo } from "react";
import { api } from "@/api/client";
import type { ContaNotas, ListaNotas, LocalNota, NotaCompleta, NotaResumo } from "@/api/types";
import { useAlvoDeMarcador, useBuscaNaUrl, useEstadoNaUrl } from "@/lib/acervoUrl";

export const POR_PAGINA = 100;

export function useNotas() {
  const { params, ir } = useEstadoNaUrl();
  const conta = params.get("conta") ?? "";
  const q = params.get("q") ?? "";
  const itemParam = Number.parseInt(params.get("item") ?? "", 10);
  const item = Number.isFinite(itemParam) ? itemParam : null;
  const conversa = params.get("conversa");
  const [texto, setTexto] = useBuscaNaUrl(q, ir);

  const contas = useQuery({ queryKey: ["marcadores", "notas", "contas"], queryFn: () => api.get<{ contas: ContaNotas[] }>("/notas/contas") });
  // link de conversa de acervo: o servidor diz a conta (e o item, se houver)
  const local = useQuery({
    queryKey: ["notas", "localizar", conversa],
    queryFn: () => api.get<LocalNota>("/notas/localizar", { conversa: conversa! }),
    enabled: !!conversa,
    retry: false,
  });
  useEffect(() => {
    if (local.data)
      ir({ conta: local.data.conta != null ? String(local.data.conta) : null, item: local.data.item ? String(local.data.item) : null, conversa: null }, true);
    else if (local.isError) ir({ conversa: null }, true);
  }, [local.data, local.isError, ir]);

  const filtros = { conta: conta || undefined, q: q || undefined };
  const lista = useInfiniteQuery({
    queryKey: ["marcadores", "notas", "lista", filtros],
    initialPageParam: 0,
    queryFn: ({ pageParam }) => api.get<ListaNotas>("/notas", { ...filtros, pagina: pageParam, limite: POR_PAGINA }),
    getNextPageParam: (ult, todas) => (todas.length * POR_PAGINA < ult.total ? todas.length : undefined),
    enabled: !conversa,
  });
  const itens = useMemo<NotaResumo[]>(() => lista.data?.pages.flatMap((p) => p.itens) ?? [], [lista.data]);
  const total = lista.data?.pages[0]?.total ?? 0;
  const nota = useQuery({
    queryKey: ["marcadores", "notas", "nota", item],
    queryFn: () => api.get<NotaCompleta>(`/notas/${item}`),
    enabled: item != null,
    retry: false,
  });
  const marcacao = useAlvoDeMarcador(item, [conta, q], "Abra uma nota ou selecione notas");
  return { params, ir, conta, q, item, texto, setTexto, contas, local, lista, itens, total, nota, ...marcacao };
}
