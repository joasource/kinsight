import clsx from "clsx";
import type { EventoAcervo } from "@/api/types";
import { DIAS_SEMANA, semanasDoMes } from "./dias";

/** O mês em grade (domingo a sábado) com os eventos de cada dia, feita à mão. Eventos de vários dias aparecem só no dia em que
 *  começam. No celular a célula mostra só a contagem (o toque no dia leva à lista dele); no PC, até três títulos. */
export default function Mes({
  mes,
  eventos,
  aberto,
  pc,
  onDia,
  onEvento,
}: {
  mes: string;
  eventos: EventoAcervo[];
  aberto: number | null;
  pc: boolean;
  onDia: (dia: string) => void;
  onEvento: (id: number) => void;
}) {
  const por = new Map<string, EventoAcervo[]>();
  for (const e of eventos) if (e.dia) por.set(e.dia, [...(por.get(e.dia) ?? []), e]);
  return (
    <div className="p-2" role="grid" aria-label="Mês" data-testid="calendario-mes">
      <div className="grid grid-cols-7 gap-px text-center text-xs text-faint" role="row">
        {DIAS_SEMANA.map((d) => (
          <div key={d} role="columnheader" className="py-1 capitalize">
            {d}
          </div>
        ))}
      </div>
      <div className="grid grid-cols-7 gap-px rounded-lg border border-border bg-border">
        {semanasDoMes(mes).flatMap((semana, i) =>
          semana.map((dia, j) => {
            if (!dia) return <div key={`${i}-${j}`} className="min-h-12 bg-surface-2/50" />;
            const doDia = por.get(dia) ?? [];
            return (
              <div
                key={dia}
                role="gridcell"
                data-dia={dia}
                className={clsx(
                  "flex min-h-12 flex-col gap-0.5 bg-surface p-1 text-left",
                  pc && "min-h-24",
                  doDia.length > 0 && "cursor-pointer hover:bg-surface-3",
                )}
                onClick={() => doDia.length > 0 && onDia(dia)}
              >
                <span className="text-xs font-medium text-muted">{Number(dia.slice(8))}</span>
                {pc ? (
                  <>
                    {doDia.slice(0, 3).map((e) => (
                      <button
                        key={e.id}
                        className={clsx(
                          "truncate rounded px-1 text-left text-xs",
                          e.id === aberto ? "bg-accent text-white" : "bg-accent-soft text-accent hover:bg-accent/20",
                        )}
                        title={e.titulo}
                        onClick={(ev) => {
                          ev.stopPropagation();
                          onEvento(e.id);
                        }}
                      >
                        {e.hora ? `${e.hora} ` : ""}
                        {e.titulo}
                      </button>
                    ))}
                    {doDia.length > 3 && <span className="px-1 text-xs text-faint">+{doDia.length - 3}</span>}
                  </>
                ) : (
                  doDia.length > 0 && <span className="rounded bg-accent-soft px-1 text-center text-xs text-accent">{doDia.length}</span>
                )}
              </div>
            );
          }),
        )}
      </div>
    </div>
  );
}
