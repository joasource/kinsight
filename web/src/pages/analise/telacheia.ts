import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { urlAnexo } from "@/api/client";
import type { AudioItem } from "@/api/types";
import { useToast } from "@/components/ui";
import { blocoCarregado, recolocar } from "@/lib/analise";
import { documentoDoItem, midiasDoItem, type Aberta } from "./Midia";

/** Mídia em tela cheia da Análise (duplo clique ou Enter): foto, vídeo e áudio abrem nela; documento, numa aba nova.
 * Com ``lista`` (aberta de um relacionamento), ← → andam por ela sem mudar o destacado. */
export function useTelaCheia({
  sel,
  linhas,
  itens,
  indice,
  pedir,
  destacar,
  setParam,
  setLateral,
  filtro,
}: {
  sel: number | null;
  linhas: (AudioItem | undefined)[];
  itens: AudioItem[];
  indice: Map<number, number>;
  pedir: (a: number, b: number, fixar?: boolean) => void;
  destacar: (id: number | null) => void;
  setParam: (k: string, v: string | null) => void;
  setLateral: (id: number | null) => void;
  /** Filtros, busca e ordem de agora: o item aberto só é mantido fora do resultado enquanto eles não mudam. */
  filtro: string;
}) {
  const toast = useToast();
  const [aberta, setAberta] = useState<(Aberta & { lista?: AudioItem[] }) | null>(null);
  // Pelo menu de um relacionamento, ``lista`` é a da aba: o destacado não muda e ← → andam por ela.
  const abrir = (id: number, lista?: AudioItem[]) => {
    const a = (lista ?? itens).find((i) => i.id === id);
    if (!a) return;
    if (!lista && id !== sel) destacar(id);
    if (midiasDoItem(a).length) return setAberta({ item: id, k: 0, lista });
    const doc = documentoDoItem(a);
    if (doc) window.open(urlAnexo(doc.id), "_blank", "noopener");
    else toast(`O item #${id} não tem foto, vídeo, áudio nem documento para abrir.`, "erro");
  };
  const trocarAberta = useCallback(
    (n: Aberta) => {
      setAberta(n);
      setParam("audio", String(n.item));
    },
    [setParam],
  );
  const listaAberta = aberta?.lista;
  const trocarAbertaRel = useCallback(
    (n: Aberta) => {
      setAberta({ ...n, lista: listaAberta });
      setLateral(n.item === sel ? null : n.item);
    },
    [listaAberta, sel, setLateral],
  );
  const fecharAberta = useCallback(() => setAberta(null), []);
  // Tela cheia pelo resultado: ← → andam pelo trecho já carregado em volta do item, e as páginas vizinhas vão sendo
  // pedidas (nos dois sentidos) conforme ele anda.
  // Revisado na própria tela cheia, o item pode sair do filtro: fica na posição em que estava até se andar para outro.
  const id = aberta && !aberta.lista ? aberta.item : null;
  const achado = id != null ? indice.get(id) : undefined;
  const visto = useRef<{ item: AudioItem; i: number; filtro: string } | null>(null);
  const atual = achado != null ? linhas[achado] : undefined;
  if (achado != null && atual) visto.current = { item: atual, i: achado, filtro };
  const v = visto.current;
  const guardado = achado == null && v && v.item.id === id && v.filtro === filtro ? v : null;
  const idxAberta = achado ?? guardado?.i ?? -1;
  const blocoAberta = useMemo(() => {
    const todas = guardado ? recolocar(linhas, guardado.i, guardado.item) : linhas;
    const [ini, fim] = blocoCarregado(todas, idxAberta);
    return { ini, fim, itens: todas.slice(ini, fim) as AudioItem[] };
  }, [linhas, idxAberta, guardado]);
  useEffect(() => {
    if (idxAberta >= 0) pedir(idxAberta - 40, idxAberta + 40);
  }, [idxAberta, pedir]);
  const maisAberta = useCallback(() => pedir(blocoAberta.fim, blocoAberta.fim + 40), [pedir, blocoAberta.fim]);
  return { aberta, setAberta, abrir, trocarAberta, trocarAbertaRel, fecharAberta, blocoAberta, maisAberta, foraDoFiltro: !!guardado };
}
