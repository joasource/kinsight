import clsx from "clsx";
import { MapPin } from "lucide-react";
import type { RegistroAtividade } from "@/api/types";
import { ChipsMarcadores } from "@/components/Marcadores";
import { RelBadge } from "@/components/ui";
import { useToqueLongo } from "@/lib/toque";
import { diaExtenso } from "@/pages/calendario/dias";
import { SeloOrigem } from "@/pages/emails/Lista";

export const GRUPOS: Record<string, string> = {
  pesquisa: "Pesquisas",
  navegacao: "Navegação",
  video: "Vídeos",
  maps: "Maps",
  app: "Uso de apps",
  voz: "Gravações de voz",
  outra: "Outras",
};

function Registro({
  r,
  ativo,
  marcado,
  onClique,
  onSegurar,
}: {
  r: RegistroAtividade;
  ativo: boolean;
  marcado: boolean;
  onClique: (ev: React.MouseEvent) => void;
  onSegurar?: () => void;
}) {
  const toque = useToqueLongo(() => onSegurar?.());
  return (
    <div
      {...(onSegurar ? toque : {})}
      role="option"
      aria-selected={ativo}
      data-registro={r.id}
      data-marcada={marcado}
      onClick={onClique}
      className={clsx(
        "flex cursor-pointer gap-3 border-b border-border/50 px-3 py-2 text-left",
        marcado ? "bg-accent/15" : ativo ? "bg-accent-soft" : "hover:bg-surface-3",
      )}
    >
      <span className="w-16 shrink-0 text-xs tabular-nums text-muted">{r.hora?.slice(0, 8) ?? ""}</span>
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1.5">
          <span className="chip shrink-0 text-[0.6875rem]">{r.produto}</span>
          <span className="min-w-0 truncate text-sm font-medium">{r.titulo}</span>
          {r.vezes != null && r.vezes > 1 && <span className="shrink-0 text-xs text-faint">×{r.vezes}</span>}
          {r.lugar && <MapPin className="size-3.5 shrink-0 text-accent" aria-label="Lugar consultado" />}
        </div>
        <div className="flex items-center gap-1 overflow-hidden whitespace-nowrap text-xs text-faint">
          {(r.dominio || r.trecho) && <span className="truncate">{r.dominio ?? r.trecho}</span>}
          {r.apagado && <SeloOrigem tom="perigo">apagado</SeloOrigem>}
          <RelBadge n={r.relevancia ?? r.relevancia_ia} compacto />
          <ChipsMarcadores nomes={r.marcadores} />
        </div>
      </div>
    </div>
  );
}

/** Linha do tempo agrupada por dia (no fuso do caso; os registros sem data, no fim). O dia vem pronto do servidor. */
export default function Linha({
  registros,
  aberto,
  marcados,
  podeEditar,
  onClique,
  onSegurar,
}: {
  registros: RegistroAtividade[];
  aberto: number | null;
  marcados: Set<number>;
  podeEditar: boolean;
  onClique: (r: RegistroAtividade, ev: React.MouseEvent) => void;
  onSegurar: (r: RegistroAtividade) => void;
}) {
  const grupos: { dia: string | null; itens: RegistroAtividade[] }[] = [];
  for (const r of registros) {
    const ult = grupos[grupos.length - 1];
    if (ult && ult.dia === r.dia) ult.itens.push(r);
    else grupos.push({ dia: r.dia, itens: [r] });
  }
  return (
    <div role="listbox" aria-label="Registros de atividade">
      {grupos.map((g) => (
        <section key={g.dia ?? "sem"} aria-label={g.dia ?? "Sem data"}>
          <h3 className="sticky top-0 z-10 border-b border-border bg-surface-2 px-3 py-1 text-xs font-semibold text-muted" data-dia={g.dia ?? ""}>
            {g.dia ? diaExtenso(g.dia) : "Sem data"}
          </h3>
          {g.itens.map((r) => (
            <Registro
              key={r.id}
              r={r}
              ativo={r.id === aberto}
              marcado={marcados.has(r.id)}
              onClique={(ev) => onClique(r, ev)}
              onSegurar={podeEditar ? () => onSegurar(r) : undefined}
            />
          ))}
        </section>
      ))}
    </div>
  );
}
