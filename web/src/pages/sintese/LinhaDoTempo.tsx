import clsx from "clsx";
import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import type { EventoLinha, TipoFato } from "@/api/types";
import { Carregando, Erro, RelBadge, Vazio } from "@/components/ui";
import { dataHora, num } from "@/lib/format";
import { COR_FATO, Refs, TIPOS_FATO, TipoChip } from "./comum";

// ─── Linha do tempo ──────────────────────────────────────────────────────────

export function AbaLinhaDoTempo({ onAudio }: { onAudio: (id: number) => void }) {
  const [tipos, setTipos] = useState<TipoFato[]>([]);
  const [audios, setAudios] = useState(true);
  const [soConf, setSoConf] = useState(false);
  const q = useQuery({
    queryKey: ["sintese-tempo", tipos, audios, soConf],
    queryFn: () => api.get<{ itens: EventoLinha[]; total: number }>("/sintese/linha-do-tempo", { tipos, audios, so_confirmados: soConf }),
  });
  const meses = useMemo(() => {
    const g: [string, EventoLinha[]][] = [];
    for (const e of q.data?.itens ?? []) {
      const m = e.ts_local ? e.ts_local.slice(0, 7) : "sem data";
      if (!g.length || g[g.length - 1][0] !== m) g.push([m, []]);
      g[g.length - 1][1].push(e);
    }
    return g;
  }, [q.data]);
  const alternar = (t: TipoFato) => setTipos((l) => (l.includes(t) ? l.filter((x) => x !== t) : [...l, t]));
  const nomeMes = (m: string) => (m === "sem data" ? "Sem data" : new Date(`${m}-15T12:00:00`).toLocaleDateString("pt-BR", { month: "long", year: "numeric" }));
  return (
    <div className="px-6 py-4">
      <div className="mb-4 flex flex-wrap items-center gap-2 text-sm">
        {Object.entries(TIPOS_FATO).map(([t, r]) => (
          <button
            key={t}
            onClick={() => alternar(t as TipoFato)}
            className={clsx("chip", tipos.includes(t as TipoFato) ? COR_FATO[t as TipoFato] + " bg-surface-2" : "text-faint")}
          >
            {r}
          </button>
        ))}
        <label className="ml-2 flex items-center gap-1.5 text-xs text-muted">
          <input type="checkbox" className="accent-[var(--accent)]" checked={audios} onChange={(e) => setAudios(e.target.checked)} />
          incluir áudios de relevância 3 sem fato extraído
        </label>
        <label className="flex items-center gap-1.5 text-xs text-muted">
          <input type="checkbox" className="accent-[var(--accent)]" checked={soConf} onChange={(e) => setSoConf(e.target.checked)} />
          só fatos confirmados
        </label>
        {q.data && <span className="ml-auto text-xs text-muted">{num(q.data.total)} eventos</span>}
      </div>
      {q.isLoading ? (
        <Carregando />
      ) : q.error ? (
        <Erro erro={q.error} />
      ) : !meses.length ? (
        <Vazio titulo="Linha do tempo vazia">Gere a síntese (fatos) ou ajuste os filtros.</Vazio>
      ) : (
        <div className="space-y-6">
          {meses.map(([m, evs]) => (
            <div key={m}>
              <div className="label mb-2 capitalize">
                {nomeMes(m)} <span className="text-faint normal-case">({evs.length})</span>
              </div>
              <ol className="relative ml-2 space-y-3 border-l border-border pl-5">
                {evs.map((e) => (
                  <li key={`${e.tipo}-${e.id}`} className="relative text-sm">
                    <span
                      className={clsx(
                        "absolute -left-[25px] top-1.5 size-2 rounded-full ring-4 ring-[var(--bg)]",
                        e.tipo === "audio" ? "bg-[var(--rel-3)]" : e.estado === "confirmado" ? "bg-ok" : "bg-accent",
                      )}
                    />
                    <div className="flex flex-wrap items-center gap-2 text-xs text-faint">
                      <span className="font-mono">{dataHora(e.ts_local)}</span>
                      {e.subtipo ? <TipoChip t={e.subtipo} /> : <RelBadge n={3} compacto />}
                      {e.conversa && (
                        <Link to={`/sintese?conversa=${e.conversa_id}`} className="hover:text-accent hover:underline">
                          {e.conversa}
                        </Link>
                      )}
                    </div>
                    <div className="mt-0.5 leading-5">
                      {e.texto}
                      {e.valor && <b className="ml-1 font-medium">· {e.valor}</b>}
                      {e.quando && <span className="text-muted"> · “{e.quando}”</span>}
                      <Refs ids={[e.audio_id]} onAudio={onAudio} />
                    </div>
                  </li>
                ))}
              </ol>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
