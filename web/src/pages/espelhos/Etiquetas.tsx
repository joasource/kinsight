import clsx from "clsx";
import { useState } from "react";
import type { GrupoRepetido } from "@/api/types";
import { PADROES } from "./padroes";

/** Etiquetas do conteúdo; passar o mouse, focar ou tocar mostra o motivo com os dados do próprio arquivo. */
export function Etiquetas({ padroes }: { padroes: GrupoRepetido["padroes"] }) {
  const [dica, setDica] = useState<{ texto: string; x: number; y: number } | null>(null);
  if (!padroes.length) return <span className="text-faint">—</span>;
  return (
    <span className="flex flex-wrap gap-1">
      {padroes.map((p) => {
        const mostrar = (el: HTMLElement) => {
          const r = el.getBoundingClientRect();
          setDica({ texto: p.motivo, x: Math.max(16, Math.min(r.left, window.innerWidth - 316)), y: r.bottom + 6 });
        };
        return (
          <button
            key={p.id}
            type="button"
            className={clsx("chip cursor-help", PADROES[p.id].cor)}
            aria-label={`${PADROES[p.id].rotulo}: ${p.motivo}`}
            onClick={(e) => {
              e.stopPropagation();
              mostrar(e.currentTarget);
            }}
            onMouseEnter={(e) => mostrar(e.currentTarget)}
            onFocus={(e) => mostrar(e.currentTarget)}
            onMouseLeave={() => setDica(null)}
            onBlur={() => setDica(null)}
          >
            {PADROES[p.id].rotulo}
          </button>
        );
      })}
      {dica && (
        <span
          role="tooltip"
          className="pointer-events-none fixed z-40 w-[300px] max-w-[calc(100vw-32px)] rounded-lg border border-border-strong bg-surface-3 px-3 py-2 text-xs whitespace-normal text-text shadow-xl"
          style={{ left: dica.x, top: dica.y }}
        >
          {dica.texto}
        </span>
      )}
    </span>
  );
}
