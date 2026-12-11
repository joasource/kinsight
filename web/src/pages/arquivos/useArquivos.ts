// O que as duas telas de Arquivos (PC e celular) fazem igual: o estado na URL (raiz, pasta, arquivo aberto, busca, ordem),
// as raízes, a pasta em páginas e a seleção que as teclas de marcador alcançam. Abrir pasta e arquivo EMPILHA no histórico
// (o botão Voltar volta de pasta em pasta); só a busca digitada e os acertos automáticos substituem.
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "@/api/client";
import type { AudioItem, LocalArquivos, PastaArquivos, RaizArquivos } from "@/api/types";
import { useAuth } from "@/lib/auth";
import { useEstadoQueReinicia } from "@/lib/reinicia";
import { useTeclasMarcadores } from "@/pages/conversas/marcar";

export const POR_PAGINA = 100;
const BLOCO = 40; // o visualizador pede os itens de 40 em 40 (o bloco do aberto, o anterior e o seguinte)
export type Linha = { tipo: "pasta"; nome: string; caminho: string; n: number; tamanho: number } | { tipo: "arquivo"; id: number };

export function useArquivos() {
  const { podeEditar } = useAuth();
  const [params, setParams] = useSearchParams();
  const raiz = params.get("raiz") ?? "";
  const caminho = params.get("caminho") ?? "";
  const q = params.get("q") ?? "";
  const tipo = params.get("tipo") ?? "";
  const ordem = params.get("ordem") ?? "nome";
  const itemParam = Number.parseInt(params.get("item") ?? "", 10);
  const item = Number.isFinite(itemParam) ? itemParam : null;
  const conversa = params.get("conversa");
  const [texto, setTexto] = useState(q);

  const ir = useCallback(
    (novo: Record<string, string | null>, substituir = false) =>
      setParams(
        (p) => {
          const n = new URLSearchParams(p);
          for (const [k, v] of Object.entries(novo)) {
            if (v) n.set(k, v);
            else n.delete(k);
          }
          return n;
        },
        { replace: substituir },
      ),
    [setParams],
  );
  useEffect(() => {
    const t = setTimeout(() => texto !== q && ir({ q: texto || null }, true), 300);
    return () => clearTimeout(t);
  }, [texto, q, ir]);

  const raizes = useQuery({ queryKey: ["marcadores", "arquivos", "raizes"], queryFn: () => api.get<{ raizes: RaizArquivos[] }>("/arquivos/raizes") });
  // link de conversa de acervo (ou só de item): o servidor diz a raiz e a pasta
  const preciso = !raiz && (conversa != null || item != null);
  const local = useQuery({
    queryKey: ["arquivos", "localizar", conversa, item],
    queryFn: () => api.get<LocalArquivos>("/arquivos/localizar", conversa ? { conversa, ...(item ? { item } : {}) } : { item }),
    enabled: preciso,
    retry: false,
  });
  useEffect(() => {
    if (local.data)
      ir(
        {
          raiz: local.data.raiz,
          caminho: local.data.caminho || null,
          item: local.data.item ? String(local.data.item) : item ? String(item) : null,
          conversa: null,
        },
        true,
      );
  }, [local.data, ir, item]);
  const lista = raizes.data?.raizes;
  useEffect(() => {
    if (!raiz && !preciso && lista?.length) ir({ raiz: lista[0].id }, true);
  }, [raiz, preciso, lista, ir]);

  const filtros = { raiz, caminho: caminho || undefined, q: q || undefined, tipo: tipo || undefined, ordem };
  const pasta = useInfiniteQuery({
    queryKey: ["marcadores", "arquivos", "pasta", filtros],
    initialPageParam: 0,
    queryFn: ({ pageParam }) => api.get<PastaArquivos>("/arquivos/pasta", { ...filtros, pagina: pageParam, limite: POR_PAGINA }),
    getNextPageParam: (ult, todas) => (todas.length * POR_PAGINA < ult.total ? todas.length : undefined),
    enabled: !!raiz,
    retry: false,
  });
  const itens = useMemo(() => pasta.data?.pages.flatMap((p) => p.itens) ?? [], [pasta.data]);
  const pastas = useMemo(() => pasta.data?.pages[0]?.pastas ?? [], [pasta.data]);
  const total = pasta.data?.pages[0]?.total ?? 0;
  const linhas = useMemo<Linha[]>(
    () => [...pastas.map((p) => ({ tipo: "pasta" as const, ...p })), ...itens.map((a) => ({ tipo: "arquivo" as const, id: a.id }))],
    [pastas, itens],
  );

  const [sel, setSel] = useEstadoQueReinicia(JSON.stringify([raiz, caminho, q, tipo]), () => new Set<number>());
  const alvo = useMemo(() => (sel.size ? [...sel] : item != null ? [item] : []), [sel, item]);
  useTeclasMarcadores(alvo, podeEditar, "Abra um arquivo ou selecione arquivos");

  // O visualizador: os itens (no formato da Análise) em volta do arquivo aberto, pedidos em blocos para não refazer a cada passo.
  const posicao = item != null ? itens.findIndex((f) => f.id === item) : -1;
  const janela = useMemo(() => {
    if (item == null) return { ini: 0, ids: [] as number[] };
    if (posicao < 0) return { ini: 0, ids: [item] };
    const ini = Math.max(0, (Math.floor(posicao / BLOCO) - 1) * BLOCO);
    return { ini, ids: itens.slice(ini, ini + 3 * BLOCO).map((f) => f.id) };
  }, [item, posicao, itens]);
  const chaveJanela = janela.ids.join(",");
  const itensJanela = useQuery({
    queryKey: ["marcadores", "arquivos", "itens", chaveJanela],
    queryFn: () => api.get<{ itens: AudioItem[] }>("/arquivos/itens", { ids: chaveJanela }),
    enabled: janela.ids.length > 0,
    placeholderData: (anterior) => anterior,
  });
  // abrir EMPILHA (o Voltar fecha o arquivo); fechar e passar pelas setas substituem
  const abrirArquivo = useCallback((id: number | null, substituir = false) => ir({ item: id ? String(id) : null }, substituir || id == null), [ir]);

  return {
    janela,
    itensJanela: itensJanela.data?.itens ?? [],
    abrirArquivo,
    podeEditar,
    params,
    ir,
    raiz,
    caminho,
    q,
    tipo,
    ordem,
    item,
    texto,
    setTexto,
    raizes,
    pasta,
    itens,
    pastas,
    total,
    linhas,
    sel,
    setSel,
    alvo,
    local,
  };
}
