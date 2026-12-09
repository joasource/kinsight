// Trilha das etapas no topo da Central: um bloco por etapa, com a barra e o quanto falta; clicar leva ao cartão (e
// o abre, se estava recolhido). No celular, a trilha rola na horizontal.
import clsx from "clsx";
import { AlertTriangle, Check } from "lucide-react";
import { Barra } from "@/components/Tarefas";
import { num } from "@/lib/format";
import type { Etapa } from "./etapas";

export type BlocoTrilha = { etapa: Etapa; n: number; curto: string; titulo: string; feito: number; total: number; falta: number; alerta?: boolean };

function estado(b: BlocoTrilha): string {
  if (b.falta > 0) return `falta ${num(b.falta)}`;
  if (b.alerta) return "a conferir";
  if (!b.total) return "nada a fazer";
  return "feito";
}

export function Trilha({ blocos, ir }: { blocos: BlocoTrilha[]; ir: (e: Etapa) => void }) {
  return (
    <nav aria-label="Etapas do processamento">
      <ol className="flex gap-1.5 overflow-x-auto pb-1">
        {blocos.map((b) => {
          const feito = !b.alerta && b.total > 0 && b.falta === 0;
          // na largura do nome: no PC as nove cabem; onde não cabem (celular), a trilha rola
          return (
            <li key={b.etapa} className="flex-auto shrink-0">
              <button
                type="button"
                className="w-full rounded-lg border border-border bg-surface px-2 py-1.5 text-left hover:border-accent"
                title={`${b.n}. ${b.titulo}: ${estado(b)}`}
                aria-label={`${b.n}. ${b.titulo}: ${estado(b)}`}
                onClick={() => ir(b.etapa)}
              >
                <span className="flex items-center gap-1 text-xs font-medium">
                  <span className="tabular-nums text-faint">{b.n}</span>
                  <span className="whitespace-nowrap">{b.curto}</span>
                  {feito && <Check className="ml-auto size-3 shrink-0 text-ok" />}
                  {b.alerta && <AlertTriangle className="ml-auto size-3 shrink-0 text-warn" />}
                </span>
                <span className="mt-1 block">
                  <Barra feito={b.feito} total={b.total || 1} />
                </span>
                <span className={clsx("mt-0.5 block whitespace-nowrap text-[11px] tabular-nums", b.falta > 0 || b.alerta ? "text-accent" : "text-faint")}>
                  {estado(b)}
                </span>
              </button>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
