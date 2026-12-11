// Estado da página Fotos: filtros e foto aberta na URL, a galeria em páginas, o resumo por mês e a janela de itens do visualizador.
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "@/api/client";
import type { AudioItem, FiltrosFotos, FotoAcervo, LocalFotos, PaginaFotos } from "@/api/types";
import { useAlvoDeMarcador, useBuscaNaUrl, useEstadoNaUrl } from "@/lib/acervoUrl";

export const POR_PAGINA = 120;
const BLOCO = 40; // o visualizador pede os itens de 40 em 40 (o bloco do aberto, o anterior e o seguinte)

export function useFotos() {
  const { params, ir } = useEstadoNaUrl();
  const origem = params.get("origem") ?? "";
  const conta = params.get("conta") ?? "";
  const album = params.get("album") ?? "";
  const tipo = params.get("tipo") ?? "";
  const de = params.get("de") ?? "";
  const ate = params.get("ate") ?? "";
  const gps = params.get("gps") === "1";
  const lugar = params.get("lugar") === "1";
  const apagadas = params.get("apagadas") === "1";
  const ordem = params.get("ordem") === "antigas" ? "antigas" : "recentes";
  const q = params.get("q") ?? "";
  const itemParam = Number.parseInt(params.get("item") ?? "", 10);
  const item = Number.isFinite(itemParam) ? itemParam : null;
  const conversa = params.get("conversa");
  const [texto, setTexto] = useBuscaNaUrl(q, ir);

  const filtros = useQuery({ queryKey: ["marcadores", "fotos-acervo", "filtros"], queryFn: () => api.get<FiltrosFotos>("/fotos-acervo/filtros") });
  // link de conversa de acervo: o servidor diz a origem e a conta (o item vem na própria URL)
  const local = useQuery({
    queryKey: ["fotos-acervo", "localizar", conversa],
    queryFn: () => api.get<LocalFotos>("/fotos-acervo/localizar", { conversa: conversa! }),
    enabled: !!conversa,
    retry: false,
  });
  useEffect(() => {
    if (local.data) ir({ origem: local.data.origem, conta: local.data.conta != null ? String(local.data.conta) : null, conversa: null }, true);
    else if (local.isError) ir({ conversa: null }, true);
  }, [local.data, local.isError, ir]);

  const consulta = {
    origem: origem || undefined,
    conta: conta || undefined,
    album: album || undefined,
    tipo: tipo || undefined,
    de: de || undefined,
    ate: ate || undefined,
    com_gps: gps || undefined,
    com_lugar: lugar || undefined,
    apagadas: apagadas || undefined,
    q: q || undefined,
    ordem,
  };
  const lista = useInfiniteQuery({
    queryKey: ["marcadores", "fotos-acervo", "lista", consulta],
    initialPageParam: 0,
    queryFn: ({ pageParam }) => api.get<PaginaFotos>("/fotos-acervo", { ...consulta, pagina: pageParam, limite: POR_PAGINA }),
    getNextPageParam: (ult, todas) => (todas.length * POR_PAGINA < ult.total ? todas.length : undefined),
    enabled: !conversa,
  });
  const fotos = useMemo<FotoAcervo[]>(() => lista.data?.pages.flatMap((p) => p.itens) ?? [], [lista.data]);
  const primeira = lista.data?.pages[0];
  const marcacao = useAlvoDeMarcador(item, [origem, conta, album, tipo, de, ate, gps, lugar, apagadas, q, ordem], "Abra uma foto ou selecione fotos");

  // O visualizador: os itens (no formato da Análise) em volta da foto aberta, pedidos em blocos para não refazer a cada passo.
  const posicao = item != null ? fotos.findIndex((f) => f.id === item) : -1;
  const janela = useMemo(() => {
    if (item == null) return { ini: 0, ids: [] as number[] };
    if (posicao < 0) return { ini: 0, ids: [item] };
    const ini = Math.max(0, (Math.floor(posicao / BLOCO) - 1) * BLOCO);
    return { ini, ids: fotos.slice(ini, ini + 3 * BLOCO).map((f) => f.id) };
  }, [item, posicao, fotos]);
  const chaveJanela = janela.ids.join(",");
  const itensJanela = useQuery({
    queryKey: ["marcadores", "fotos-acervo", "itens", chaveJanela],
    queryFn: () => api.get<{ itens: AudioItem[] }>("/fotos-acervo/itens", { ids: chaveJanela }),
    enabled: janela.ids.length > 0,
    placeholderData: (anterior) => anterior,
  });
  // qual das mídias do item está aberta (a Live Photo tem a foto e o vídeo); vale só para o item em que foi escolhida
  const [midia, setMidia] = useState<{ item: number | null; k: number }>({ item: null, k: 0 });
  const k = midia.item === item ? midia.k : 0;
  const setK = useCallback((n: { item: number; k: number }) => setMidia(n), []);
  const abrirFoto = useCallback((id: number | null) => ir({ item: id ? String(id) : null }), [ir]);
  return {
    params,
    ir,
    origem,
    conta,
    album,
    tipo,
    de,
    ate,
    gps,
    lugar,
    apagadas,
    ordem,
    q,
    item,
    texto,
    setTexto,
    filtros,
    local,
    lista,
    fotos,
    total: primeira?.total ?? 0,
    meses: primeira?.meses ?? [],
    janela,
    itensJanela: itensJanela.data?.itens ?? [],
    k,
    setK,
    abrirFoto,
    ...marcacao,
  };
}
