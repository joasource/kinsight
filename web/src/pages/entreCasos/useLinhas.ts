import { useState } from "react";
import type { CruzamentoEntreCasos } from "@/api/types";
import type { Escolhas } from "./comum";

const aVista = (linha: HTMLTableRowElement | null) => linha?.scrollIntoView?.({ block: "nearest" });

/** Linhas de uma tabela de mesa: clique e Enter escolhem; as setas só movem o cursor. */
export function useCursorDeLinhas(ids: string[], escolhida: string | null, escolher: (id: string) => void) {
  const [cursor, setCursor] = useState<string | null>(null);
  const atual = [cursor, escolhida].find((u) => u !== null && ids.includes(u)) ?? ids[0];
  const abrir = (id: string) => {
    setCursor(id);
    escolher(id);
  };
  return (id: string) => ({
    // o detalhe abre embaixo e encolhe a lista: a linha escolhida tem de continuar à vista
    ref: id === escolhida ? aVista : undefined,
    "data-chave": id,
    tabIndex: id === atual ? 0 : -1,
    "aria-current": id === escolhida || undefined,
    onClick: () => abrir(id),
    onFocus: () => setCursor(id),
    onKeyDown: (ev: React.KeyboardEvent<HTMLTableRowElement>) => {
      if (ev.key === "Enter") abrir(id);
      else if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
        const vizinha = (ev.key === "ArrowDown" ? ev.currentTarget.nextElementSibling : ev.currentTarget.previousElementSibling) as HTMLElement | null;
        vizinha?.focus();
      } else return;
      ev.preventDefault();
    },
  });
}

/** Linhas de chave da mesa (tabela e linha do tempo). O cursor das setas é só da tela: ler provas grava auditoria, então
 * isso fica para o clique e o Enter. */
export function useLinhas(r: CruzamentoEntreCasos, e: Escolhas, mudar: (m: Partial<Escolhas>) => void) {
  return useCursorDeLinhas(
    r.chaves.map((c) => c.uso),
    e.chave,
    (chave) => mudar({ chave }),
  );
}

export const CLASSE_DA_LINHA = "cursor-pointer scroll-mt-10 align-top focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent";
