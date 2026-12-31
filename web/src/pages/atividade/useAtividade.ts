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
  // Item que chegou pelo link e não está nas páginas já carregadas: carrega as seguintes até achá-lo (com teto). Só esse:
  // depois que o analista abre outro, busca ou muda o filtro, o registro aberto pode ficar fora do resultado, e procurá-lo
  // baixava a atividade inteira. O link não traz busca.
  const procurado = useRef<{ item: number | null; filtros: string | null }>({ item: q ? null : item, filtros: null });
  const chave = JSON.stringify(filtros);
  const entrando = entrou.current; // lido no desenho: enquanto o servidor localiza o item, os filtros ainda vão mudar
  const pronta = lista.data != null && !lista.isPlaceholderData;
  const { hasNextPage, isFetching, isFetchNextPageError, fetchNextPage } = lista;
  const paginas = lista.data?.pages.length ?? 0;
  useEffect(() => {
    const p = procurado.current;
    if (p.item == null || entrando || !pronta) return;
    p.filtros ??= chave;
    if (item !== p.item || chave !== p.filtros || itens.some((r) => r.id === p.item)) p.item = null;
    else if (hasNextPage && !isFetching && !isFetchNextPageError && paginas < 50) void fetchNextPage();
  }, [item, chave, itens, entrando, pronta, hasNextPage, isFetching, isFetchNextPageError, paginas, fetchNextPage]);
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
