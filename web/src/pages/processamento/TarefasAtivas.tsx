import { Link } from "react-router-dom";
import { Barra, textoProgresso, useTarefasAtivas } from "@/components/Tarefas";

/** Tarefas ativas do caso, menos as ``exceto`` (as que já aparecem no cartão da etapa delas). */
export function TarefasAtivas({ exceto = [] }: { exceto?: number[] }) {
  const { data: todas } = useTarefasAtivas();
  const data = todas?.filter((t) => !exceto.includes(t.id));
  if (!data?.length) return null;
  return (
    <section className="card divide-y divide-border">
      {data.map((t) => (
        <Link key={t.id} to={`/tarefas/${t.id}`} className="block px-4 py-2.5 hover:bg-surface-2">
          <div className="flex items-center justify-between gap-2 text-sm">
            <span className="truncate font-medium">{t.titulo}</span>
            <span className="shrink-0 text-xs text-muted">{t.estado === "fila" ? "na fila" : textoProgresso(t)}</span>
          </div>
          <div className="mt-1.5">
            <Barra feito={t.feito} total={t.total} indeterminada={t.estado === "fila" || !t.total} />
          </div>
        </Link>
      ))}
    </section>
  );
}
