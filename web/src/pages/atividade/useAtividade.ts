// Estado da página Atividade: filtros e registro aberto na URL, a linha do tempo em páginas e o resumo por produto.
import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useRef } from "react";
import { api } from "@/api/client";
import type { LocalAtividade, PaginaAtividade, RegistroAtividade } from "@/api/types";
import { useAlvoDeMarcador, useBuscaNaUrl, useEstadoNaUrl } from "@/lib/acervoUrl";

export const POR_PAGINA = 200;

export function useAtividade() {
  const { params, ir } = useEstadoNaUrl();
  const produto = params.get("produto") ?? "";
  const grupo = params.get("grupo") ?? "";
  const de = params.get("de") ?? "";
  const ate = params.get("ate") ?? "";
  const q = params.get("q") ?? "";
  const lugares = params.get("lugares") === "1";
  const todos = params.get("todos") === "1";
  const itemParam = Number.parseInt(params.get("item") ?? "", 10);
  const item = Number.isFinite(itemParam) ? itemParam : null;
  const conversa = params.get("conversa");
  const [texto, setTexto] = useBuscaNaUrl(q, ir);

  // link de conversa ou de item de acervo (sem filtros na URL): o servidor diz o produto, o dia e se o corte padrão o esconderia
  const entrou = useRef(conversa != null || (item != null && !produto && !grupo && !de && !ate && !q));
  const local = useQuery({
    queryKey: ["atividade", "localizar", conversa, item],
    queryFn: () => api.get<LocalAtividade>("/atividade/localizar", item != null ? { item } : { conversa: conversa! }), // com o item, o dia dele
    enabled: conversa != null || entrou.current,
    retry: false,
  });
  useEffect(() => {
    if (!entrou.current || !(local.data || local.isError)) return;
    entrou.current = false;
    const d = local.data;
    ir(
      {
        produto: d && !item ? d.produto : null,
        de: d?.dia ?? null,
        ate: d?.dia ?? null,
        todos: d?.todos ? "1" : null,
        conversa: null,
      },
      true,
    );
  }, [local.data, local.isError, item, ir]);

  const filtros = {
    produto: produto || undefined,
    grupo: grupo || undefined,
    de: de || undefined,
    ate: ate || undefined,
    q: q || undefined,
    so_lugares: lugares || undefined,
    todos: todos || undefined,
  };
  const lista = useInfiniteQuery({
    queryKey: ["marcadores", "atividade", "lista", filtros],
    initialPageParam: 0,
    queryFn: ({ pageParam }) => api.get<PaginaAtividade>("/atividade", { ...filtros, pagina: pageParam, limite: POR_PAGINA }),
    getNextPageParam: (ult, todas) => (todas.length * POR_PAGINA < ult.total ? todas.length : undefined),
    enabled: !conversa && !entrou.current,
    placeholderData: keepPreviousData, // o resumo por produto não some enquanto o filtro novo carrega
  });
  const itens = useMemo<RegistroAtividade[]>(() => lista.data?.pages.flatMap((p) => p.itens) ?? [], [lista.data]);
  // item de um link que não está nas páginas já carregadas: carrega as seguintes até achá-lo (com teto)
  const falta = item != null && !itens.some((r) => r.id === item);
  const { hasNextPage, isFetching, isFetchNextPageError, fetchNextPage } = lista;
  const paginas = lista.data?.pages.length ?? 0;
  useEffect(() => {
    if (falta && hasNextPage && !isFetching && !isFetchNextPageError && paginas < 50) void fetchNextPage();
  }, [falta, hasNextPage, isFetching, isFetchNextPageError, paginas, fetchNextPage]);
  const primeira = lista.data?.pages[0];
  const marcacao = useAlvoDeMarcador(item, [produto, grupo, de, ate, q, lugares, todos], "Abra um registro ou selecione registros");
  return {
    params,
    ir,
    produto,
    grupo,
    de,
    ate,
    q,
    lugares,
    todos,
    item,
    texto,
    setTexto,
    local,
    lista,
    itens,
    total: primeira?.total ?? 0,
    produtos: primeira?.produtos ?? [],
    grupos: primeira?.grupos ?? [],
    escondidos: primeira?.escondidos ?? 0,
    aberto: itens.find((r) => r.id === item) ?? null,
    ...marcacao,
  };
}
