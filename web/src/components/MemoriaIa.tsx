import { useQuery } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, Sparkles } from "lucide-react";
import { useState } from "react";
import { api } from "@/api/client";
import type { MemoriaConversa } from "@/api/types";

/** Memória que a IA construiu ao ler a conversa: resumo, pessoas e assuntos em aberto. */
export default function MemoriaIa({ conversa }: { conversa: number }) {
  const [aberto, setAberto] = useState(false);
  const { data } = useQuery({
    queryKey: ["memoria", conversa],
    queryFn: () => api.get<MemoriaConversa | null>(`/llm/conversas/${conversa}/memoria`),
  });
  const m = data?.memoria;
  if (!m || (!m.resumo && !m.pessoas.length && !m.fios_abertos.length)) return null;
  return (
    <div className="mt-3 rounded-xl border border-accent-2/30 bg-accent-2/5 px-3 py-2 text-sm">
      <button className="flex w-full items-center gap-1.5 text-left text-xs font-medium text-accent-2" onClick={() => setAberto((a) => !a)}>
        {aberto ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}
        <Sparkles className="size-3.5" /> Memória da IA sobre esta conversa
        <span className="ml-auto font-normal text-faint">
          {m.pessoas.length} pessoas · {m.fios_abertos.length} assuntos em aberto
        </span>
      </button>
      {!aberto && m.resumo && <div className="mt-1 line-clamp-2 text-xs text-muted">{m.resumo}</div>}
      {aberto && (
        <div className="mt-2 space-y-3 fade-in">
          {m.resumo && <p className="leading-relaxed text-muted">{m.resumo}</p>}
          {m.pessoas.length > 0 && (
            <div>
              <div className="label mb-1">Pessoas</div>
              <ul className="space-y-0.5 text-xs">
                {m.pessoas.map((p, i) => (
                  <li key={i}>
                    <b className="text-text">{p.nome}</b> <span className="text-muted">— {p.papel}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {m.fios_abertos.length > 0 && (
            <div>
              <div className="label mb-1">Assuntos em aberto (ao fim da conversa)</div>
              <ul className="list-disc space-y-0.5 pl-4 text-xs text-muted">
                {m.fios_abertos.map((f, i) => (
                  <li key={i}>{f}</li>
                ))}
              </ul>
            </div>
          )}
          <div className="text-[0.6875rem] text-faint">Gerada automaticamente (análise #{data?.analise_id}); confira nos áudios.</div>
        </div>
      )}
    </div>
  );
}
