import { useCallback, useEffect, useRef, useState } from "react";
import type { AudioItem } from "@/api/types";
import type { Filtros } from "@/lib/filtros";
import type { AbaRel } from "./Item";
import { alvoDoMenu, type MenuAlvo } from "./MenuItem";
import type { MenuAnexoAlvo, MenuOcorrenciaAlvo } from "./MenuRel";
import { filtrarPelaCelula } from "./Tabela";

/** Menus de contexto da Análise: o do item (tabela, galeria e relacionamentos), o do anexo e o da ocorrência. */
export function useMenus({
  marcados,
  ancorar,
  sel,
  destacar,
  setLateral,
  set,
  nomeDoPainel,
}: {
  marcados: Set<number>;
  ancorar: (id: number) => void;
  sel: number | null;
  destacar: (id: number | null) => void;
  setLateral: (id: number | null) => void;
  set: (patch: Partial<Filtros>) => void;
  nomeDoPainel: (id: string) => string;
}) {
  const [menu, setMenu] = useState<MenuAlvo | null>(null);
  const [menuAnexo, setMenuAnexo] = useState<MenuAnexoAlvo | null>(null);
  const [menuOcorrencia, setMenuOcorrencia] = useState<MenuOcorrenciaAlvo | null>(null);
  // Menu do item (clique direito): vale para os selecionados se o clicado está entre eles; senão destaca o clicado e
  // vale só para ele. Pelo teclado (Shift+F10 ou a tecla Menu) abre no destacado, embaixo da linha dele.
  const fecharMenu = useCallback(() => setMenu(null), []);
  const abrirMenu = (x: number, y: number, a: AudioItem) => {
    if (!marcados.has(a.id)) {
      ancorar(a.id);
      if (a.id !== sel) destacar(a.id);
    }
    setMenu({ x, y, item: a, ids: alvoDoMenu(marcados, a.id) });
  };
  // Clique direito num item de relacionamento: abre ele no visualizador (como o clique) e o menu vale só para ele;
  // Ctrl + clique direito filtra pela célula, como na tabela.
  const menuRel = (aba: AbaRel) => (e: React.MouseEvent, a: AudioItem, lista: AudioItem[]) => {
    if (e.ctrlKey || e.metaKey) {
      const col = (e.target as HTMLElement).closest("[data-col]")?.getAttribute("data-col");
      if (col) filtrarPelaCelula(col, a, set);
      return;
    }
    setLateral(a.id === sel ? null : a.id);
    setMenu({ x: e.clientX, y: e.clientY, item: a, ids: [a.id], rel: { rotulo: nomeDoPainel(`rel.${aba}`), lista } });
  };
  const menuPeloTeclado = useRef(0);
  useEffect(() => {
    // a tecla Menu (e o Shift+F10 em alguns sistemas) ainda manda o menu do navegador depois do nosso
    const h = (e: MouseEvent) => {
      if (Date.now() - menuPeloTeclado.current < 1000) e.preventDefault();
    };
    document.addEventListener("contextmenu", h, true);
    return () => document.removeEventListener("contextmenu", h, true);
  }, []);
  return { menu, menuAnexo, setMenuAnexo, menuOcorrencia, setMenuOcorrencia, fecharMenu, abrirMenu, menuRel, menuPeloTeclado };
}
