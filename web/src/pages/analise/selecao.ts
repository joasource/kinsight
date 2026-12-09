import { useMutation } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api } from "@/api/client";
import type { AudioItem, IdsItens } from "@/api/types";
import { useToast } from "@/components/ui";
import type { Filtros } from "@/lib/filtros";

/** Seleção como no gerenciador de arquivos (igual ao Explorador): Ctrl+clique marca um, Shift+clique um intervalo
 * (se ele passa por linhas não carregadas, os números vêm do servidor, na mesma ordem). A âncora é o último item
 * clicado ou destacado: o menu e a galeria também a movem (``ancorar``). */
export function useSelecao({
  filtros,
  ordem,
  direcao,
  linhas,
  itens,
  indice,
  porSignificado,
  podeEditar,
  destacar,
}: {
  filtros: Filtros;
  ordem: string;
  direcao: "asc" | "desc";
  linhas: (AudioItem | undefined)[];
  itens: AudioItem[];
  indice: Map<number, number>;
  porSignificado: boolean;
  podeEditar: boolean;
  destacar: (id: number | null) => void;
}) {
  const toast = useToast();
  const [marcados, setMarcados] = useState<Set<number>>(new Set());
  // Só filtro de verdade limpa a seleção (destacar um item também muda o endereço).
  const chaveFiltros = JSON.stringify(filtros);
  useEffect(() => setMarcados(new Set()), [chaveFiltros]);

  const ancora = useRef<number | null>(null);
  const ancorar = (id: number) => {
    ancora.current = id;
  };
  const somar = (ids: number[]) => setMarcados((m) => new Set([...m, ...ids]));
  const alternarMarca = (id: number, shift: boolean) => {
    const a = ancora.current != null ? (indice.get(ancora.current) ?? -1) : -1;
    const b = indice.get(id) ?? -1;
    if (shift && a >= 0 && b >= 0) {
      const [i0, i1] = [Math.min(a, b), Math.max(a, b)];
      const faixa: number[] = [];
      for (let k = i0; k <= i1; k++) if (linhas[k]) faixa.push(linhas[k]!.id);
      if (faixa.length === i1 - i0 + 1 || porSignificado) somar(faixa);
      else
        api
          .get<IdsItens>("/audios/ids", { ...filtros, ordem, direcao })
          .then((r) => somar(r.ids.slice(i0, i1 + 1)))
          .catch((e) => toast(e instanceof Error ? e.message : "Erro", "erro"));
      return;
    }
    setMarcados((m) => {
      const n = new Set(m);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
    ancora.current = id;
  };
  const cliqueLinha = (e: React.MouseEvent, id: number) => {
    if (e.shiftKey || e.ctrlKey || e.metaKey) {
      window.getSelection()?.removeAllRanges();
      alternarMarca(id, e.shiftKey);
      return;
    }
    ancora.current = id;
    destacar(id);
  };
  const todos = useMutation({
    mutationFn: () => api.get<IdsItens>("/audios/ids", { ...filtros }),
    onSuccess: (r) => setMarcados(new Set(r.ids)),
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const selecionarTodos = () => {
    if (podeEditar && !porSignificado) todos.mutate();
    else setMarcados(new Set(itens.map((i) => i.id)));
  };
  return { marcados, setMarcados, ancorar, alternarMarca, cliqueLinha, todos, selecionarTodos };
}
