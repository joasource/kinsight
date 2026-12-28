import { useState } from "react";
import type { CruzamentoEntreCasos } from "@/api/types";
import type { Escolhas } from "./comum";

const aVista = (linha: HTMLTableRowElement | null) => linha?.scrollIntoView?.({ block: "nearest" });

/** Linhas de chave da mesa (tabela e linha do tempo): clique e Enter abrem as provas; as setas só movem o cursor. */
export function useLinhas(r: CruzamentoEntreCasos, e: Escolhas, mudar: (m: Partial<Escolhas>) => void) {
  // O cursor das setas é só da tela: ler provas grava auditoria, então isso fica para o clique e o Enter.
  const [cursor, setCursor] = useState<string | null>(null);
  const atual = [cursor, e.chave].find((u) => r.chaves.some((c) => c.uso === u)) ?? r.chaves[0]?.uso;
  const abrir = (uso: string) => {
    setCursor(uso);
    mudar({ chave: uso });
  };
  return (uso: string) => ({
    // as provas abrem embaixo e encolhem a lista: a linha escolhida tem de continuar à vista
    ref: uso === e.chave ? aVista : undefined,
    "data-chave": uso,
    tabIndex: uso === atual ? 0 : -1,
    "aria-current": uso === e.chave || undefined,
    onClick: () => abrir(uso),
    onFocus: () => setCursor(uso),
    onKeyDown: (ev: React.KeyboardEvent<HTMLTableRowElement>) => {
      if (ev.key === "Enter") abrir(uso);
      else if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
        const vizinha = (ev.key === "ArrowDown" ? ev.currentTarget.nextElementSibling : ev.currentTarget.previousElementSibling) as HTMLElement | null;
        vizinha?.focus();
      } else return;
      ev.preventDefault();
    },
  });
}

export const CLASSE_DA_LINHA = "cursor-pointer scroll-mt-10 align-top focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent";
