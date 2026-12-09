import { useCallback, useEffect, useMemo, useState } from "react";
import { urlAnexo } from "@/api/client";
import type { AudioItem } from "@/api/types";
import { useToast } from "@/components/ui";
import { blocoCarregado } from "@/lib/analise";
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
}: {
  sel: number | null;
  linhas: (AudioItem | undefined)[];
  itens: AudioItem[];
  indice: Map<number, number>;
  pedir: (a: number, b: number, fixar?: boolean) => void;
  destacar: (id: number | null) => void;
  setParam: (k: string, v: string | null) => void;
  setLateral: (id: number | null) => void;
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
  const idxAberta = aberta && !aberta.lista ? (indice.get(aberta.item) ?? -1) : -1;
  const blocoAberta = useMemo(() => {
    const [ini, fim] = blocoCarregado(linhas, idxAberta);
    return { ini, fim, itens: linhas.slice(ini, fim) as AudioItem[] };
  }, [linhas, idxAberta]);
  useEffect(() => {
    if (idxAberta >= 0) pedir(idxAberta - 40, idxAberta + 40);
  }, [idxAberta, pedir]);
  const maisAberta = useCallback(() => pedir(blocoAberta.fim, blocoAberta.fim + 40), [pedir, blocoAberta.fim]);
  return { aberta, setAberta, abrir, trocarAberta, trocarAbertaRel, fecharAberta, blocoAberta, maisAberta };
}
