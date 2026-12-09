import clsx from "clsx";
import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle } from "lucide-react";
import { useCallback, type ReactNode } from "react";
import { Link } from "react-router-dom";
import type { EstadoFio, Identificacao, RefAudio, TipoFato } from "@/api/types";
import { dataHora } from "@/lib/format";

export type Aba = "dossies" | "fatos" | "tempo" | "temas" | "fios";

export const TIPOS_FATO: Record<TipoFato, string> = {
  transacao: "Transação",
  bem: "Bem",
  vinculo: "Vínculo",
  evento: "Evento",
};
export const COR_FATO: Record<TipoFato, string> = {
  transacao: "border-warn/50 text-warn",
  bem: "border-accent/50 text-accent",
  vinculo: "border-danger/50 text-danger",
  evento: "border-border-strong text-muted",
};
export const ESTADO_FIO: Record<EstadoFio, string> = {
  pendente: "Pendente",
  acompanhar: "Acompanhar",
  resolvido: "Resolvido",
  descartado: "Descartado",
};
export const brl = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL", maximumFractionDigits: 0 });

export function useInvalidar() {
  const qc = useQueryClient();
  return useCallback(() => {
    for (const k of ["sintese", "sintese-dossies", "sintese-dossie", "sintese-fatos", "sintese-tempo", "sintese-temas", "sintese-tema", "sintese-fios"]) {
      qc.invalidateQueries({ queryKey: [k] });
    }
  }, [qc]);
}

export const msgErro = (e: unknown) => (e instanceof Error ? e.message : "Erro");

// ─── Peças comuns ────────────────────────────────────────────────────────────

/** Referências a áudios: cada número abre o áudio; o título mostra data e resumo da triagem. */
export function Refs({ ids, audios, onAudio }: { ids: number[]; audios?: Record<string, RefAudio> | null; onAudio: (id: number) => void }) {
  if (!ids.length) return null;
  return (
    <span className="ml-1 inline-flex flex-wrap gap-1 align-middle">
      {ids.map((id) => {
        const a = audios?.[String(id)];
        return (
          <button
            key={id}
            onClick={() => onAudio(id)}
            className="rounded-md border border-border bg-surface-2 px-1.5 font-mono text-[0.625rem] leading-[18px] text-muted hover:border-accent hover:text-accent"
            title={a ? `${dataHora(a.ts_local)}${a.resumo ? ` — ${a.resumo}` : ""}` : `Áudio #${id}`}
          >
            #{id}
          </button>
        );
      })}
    </span>
  );
}

export function SemFonte() {
  return (
    <span className="chip ml-1 border-warn/50 py-0 text-[0.625rem] text-warn" title="A IA não apontou nenhum áudio válido que sustente esta afirmação">
      <AlertTriangle className="size-2.5" /> sem áudio de apoio
    </span>
  );
}

export function Pessoa({ p }: { p: Identificacao }) {
  if (!p.entidade_id) return <span>{p.texto}</span>;
  return (
    <Link
      to={`/pessoas?id=${p.entidade_id}`}
      className={clsx("hover:underline", p.estado === "confirmado" ? "text-accent" : "text-text decoration-dotted")}
      title={p.estado === "confirmado" ? `Identificado: ${p.entidade}` : `Sugestão (não confirmada): ${p.entidade}`}
    >
      {p.texto}
      {p.entidade && p.entidade !== p.texto && (
        <span className="text-faint">
          {" "}
          → {p.entidade}
          {p.estado === "sugerido" ? "?" : ""}
        </span>
      )}
    </Link>
  );
}

export function TipoChip({ t }: { t: TipoFato }) {
  return <span className={clsx("chip py-0 text-[0.625rem]", COR_FATO[t])}>{TIPOS_FATO[t]}</span>;
}

export function Secao({ titulo, children, n }: { titulo: string; children: ReactNode; n?: number }) {
  return (
    <section className="border-t border-border px-6 py-4">
      <div className="label mb-2.5">
        {titulo}
        {n != null && <span className="ml-1 text-faint">({n})</span>}
      </div>
      {children}
    </section>
  );
}
