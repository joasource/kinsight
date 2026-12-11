import clsx from "clsx";
import { Repeat } from "lucide-react";
import type { EventoAcervo } from "@/api/types";
import { ChipsMarcadores } from "@/components/Marcadores";
import { RelBadge } from "@/components/ui";
import { SeloOrigem } from "@/pages/emails/Lista";
import { useToqueLongo } from "@/lib/toque";
import { diaExtenso } from "./dias";

function Linha({
  e,
  ativo,
  marcado,
  calendario,
  onClique,
  onSegurar,
}: {
  e: EventoAcervo;
  ativo: boolean;
  marcado: boolean;
  calendario: boolean;
  onClique: (ev: React.MouseEvent) => void;
  onSegurar?: () => void;
}) {
  const toque = useToqueLongo(() => onSegurar?.());
  return (
    <div
      {...(onSegurar ? toque : {})}
      role="option"
      aria-selected={ativo}
      data-evento={e.id}
      data-marcada={marcado}
      onClick={onClique}
      className={clsx(
        "flex cursor-pointer gap-3 border-b border-border/50 px-3 py-2 text-left",
        marcado ? "bg-accent/15" : ativo ? "bg-accent-soft" : "hover:bg-surface-3",
      )}
    >
      <span className="w-20 shrink-0 text-xs tabular-nums text-muted">{e.dia_inteiro ? "dia inteiro" : (e.hora ?? "")}</span>
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1.5">
          <span className="min-w-0 truncate text-sm font-medium">{e.titulo}</span>
          {e.repete && <Repeat className="size-3 shrink-0 text-faint" aria-label="Repete" />}
        </div>
        <div className="flex items-center gap-1 overflow-hidden whitespace-nowrap text-xs text-faint">
          {e.local && <span className="truncate">{e.local}</span>}
          {calendario && <span className="truncate">· {e.calendario}</span>}
          {e.apagado && <SeloOrigem tom="perigo">apagado</SeloOrigem>}
          <RelBadge n={e.relevancia ?? e.relevancia_ia} compacto />
          <ChipsMarcadores nomes={e.marcadores} />
        </div>
      </div>
    </div>
  );
}

/** Agenda cronológica agrupada por dia (os eventos sem data, no fim). O dia vem pronto do servidor. */
export default function Agenda({
  eventos,
  aberto,
  marcados,
  mostrarCalendario,
  podeEditar,
  onClique,
  onSegurar,
}: {
  eventos: EventoAcervo[];
  aberto: number | null;
  marcados: Set<number>;
  mostrarCalendario: boolean;
  podeEditar: boolean;
  onClique: (e: EventoAcervo, ev: React.MouseEvent) => void;
  onSegurar: (e: EventoAcervo) => void;
}) {
  const grupos: { dia: string | null; itens: EventoAcervo[] }[] = [];
  for (const e of eventos) {
    const ult = grupos[grupos.length - 1];
    if (ult && ult.dia === e.dia) ult.itens.push(e);
    else grupos.push({ dia: e.dia, itens: [e] });
  }
  return (
    <div role="listbox" aria-label="Eventos">
      {grupos.map((g) => (
        <section key={g.dia ?? "sem"} aria-label={g.dia ?? "Sem data"}>
          <h3 className="sticky top-0 z-10 border-b border-border bg-surface-2 px-3 py-1 text-xs font-semibold text-muted" data-dia={g.dia ?? ""}>
            {g.dia ? diaExtenso(g.dia) : "Sem data"}
          </h3>
          {g.itens.map((e) => (
            <Linha
              key={e.id}
              e={e}
              ativo={e.id === aberto}
              marcado={marcados.has(e.id)}
              calendario={mostrarCalendario}
              onClique={(ev) => onClique(e, ev)}
              onSegurar={podeEditar ? () => onSegurar(e) : undefined}
            />
          ))}
        </section>
      ))}
    </div>
  );
}
