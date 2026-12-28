import clsx from "clsx";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, CheckCircle2, CircleDashed, Clock, LoaderCircle, TriangleAlert, XCircle } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, getCasoAtual, urlEventosTarefa } from "@/api/client";
import type { EstadoTarefa, EventoTarefa, Tarefa } from "@/api/types";
import { dataHora, dicaUtc, num } from "@/lib/format";
import { ComLinksDeItem } from "./IrParaItem";

export const ESTADO: Record<EstadoTarefa, { rotulo: string; cor: string; icone: typeof CheckCircle2 }> = {
  fila: { rotulo: "Na fila", cor: "text-muted", icone: Clock },
  executando: { rotulo: "Executando", cor: "text-accent", icone: LoaderCircle },
  concluida: { rotulo: "Concluída", cor: "text-ok", icone: CheckCircle2 },
  parcial: { rotulo: "Parcial", cor: "text-warn", icone: TriangleAlert },
  falhou: { rotulo: "Falhou", cor: "text-danger", icone: XCircle },
  cancelada: { rotulo: "Cancelada", cor: "text-warn", icone: Ban },
  interrompida: { rotulo: "Interrompida", cor: "text-danger", icone: TriangleAlert },
};

// Cada consulta destas grava auditoria nos casos: o fim de uma tarefa não as repete (o cruzamento entre casos se
// refaz sozinho quando o índice de um caso muda, pela chave da consulta).
const AUDITADAS = ["entre-casos-cruzar", "entre-casos-chave", "entre-casos-mensagens", "entre-casos-mensagens-itens"];

export const ativa = (t: Pick<Tarefa, "estado">) => t.estado === "fila" || t.estado === "executando";

export function EstadoChip({ estado }: { estado: EstadoTarefa }) {
  const e = ESTADO[estado];
  const I = e.icone;
  return (
    <span className={clsx("chip", e.cor)}>
      <I className={clsx("size-3", estado === "executando" && "animate-spin")} /> {e.rotulo}
    </span>
  );
}

export function Barra({ feito, total, indeterminada }: { feito?: number | null; total?: number | null; indeterminada?: boolean }) {
  const pct = total ? Math.min(100, ((feito ?? 0) / total) * 100) : 0;
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-surface-3">
      {indeterminada || !total ? (
        <div className="h-full w-1/3 animate-[barra_1.2s_ease-in-out_infinite] rounded-full bg-accent" />
      ) : (
        <div className="h-full rounded-full bg-accent transition-[width] duration-300" style={{ width: `${pct}%` }} />
      )}
    </div>
  );
}

export function textoProgresso(t: Tarefa) {
  if (t.estado !== "executando") return ESTADO[t.estado].rotulo;
  if (!t.total) return t.etapa ?? "…";
  return `${t.etapa ?? ""} — ${num(t.feito ?? 0)} de ${num(t.total)} (${Math.floor(((t.feito ?? 0) / t.total) * 100)}%)`;
}

/** Tarefas ativas do caso (fila/executando). Consulta mais rápido enquanto houver alguma. */
export function useTarefasAtivas() {
  const qc = useQueryClient();
  const anteriores = useRef<number>(0);
  const q = useQuery({
    queryKey: ["tarefas", "ativas", getCasoAtual()],
    queryFn: () => api.get<Tarefa[]>("/tarefas", { ativas: true }),
    refetchInterval: (query) => ((query.state.data?.length ?? 0) > 0 ? 1500 : 8000),
  });
  const n = q.data?.length ?? 0;
  useEffect(() => {
    // Uma tarefa terminou: os dados do caso podem ter mudado.
    if (n < anteriores.current) qc.invalidateQueries({ predicate: (x) => !["casos", "fs", ...AUDITADAS].includes(String(x.queryKey[0])) });
    anteriores.current = n;
  }, [n, qc]);
  return q;
}

/** Tarefa com atualização ao vivo via Server-Sent Events. */
export function useTarefaAoVivo(id: number) {
  const qc = useQueryClient();
  const { data, error, refetch } = useQuery({
    queryKey: ["tarefa", id],
    queryFn: () => api.get<Tarefa>(`/tarefas/${id}`),
    staleTime: 0,
  });
  const [vivo, setVivo] = useState<Tarefa | null>(null);
  const [logs, setLogs] = useState<EventoTarefa[]>([]);
  const emAndamento = data ? ativa(data) : false;

  useEffect(() => {
    setVivo(null);
    setLogs([]);
  }, [id]);

  useEffect(() => {
    if (!emAndamento) return;
    const es = new EventSource(urlEventosTarefa(id));
    es.addEventListener("tarefa", (e) => setVivo(JSON.parse((e as MessageEvent).data)));
    es.addEventListener("log", (e) => {
      const ev = JSON.parse((e as MessageEvent).data) as EventoTarefa;
      setLogs((l) => (l.some((x) => x.id === ev.id) ? l : [...l, ev]));
    });
    es.addEventListener("fim", () => {
      es.close();
      refetch();
      qc.invalidateQueries({ predicate: (x) => !["casos", "fs", "tarefa", ...AUDITADAS].includes(String(x.queryKey[0])) });
      qc.invalidateQueries({ queryKey: ["casos"] });
    });
    es.onerror = () => {
      // Reconecta sozinho; se a tarefa já acabou, a consulta normal resolve.
      refetch();
    };
    return () => es.close();
  }, [id, emAndamento, refetch, qc]);

  const base = data ? { ...data, ...(vivo ?? {}), eventos: data.eventos } : null;
  const eventos = [...(data?.eventos ?? [])];
  for (const l of logs) if (!eventos.some((x) => x.id === l.id)) eventos.push(l);
  return { tarefa: base, eventos, error, refetch };
}

export function Log({ eventos }: { eventos: EventoTarefa[] }) {
  const fim = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // Sem "return": em navegadores recentes scrollIntoView devolve uma Promise, que o React
    // tentaria executar como função de limpeza do efeito.
    fim.current?.scrollIntoView({ block: "nearest" });
  }, [eventos.length]);
  return (
    <div className="max-h-80 overflow-y-auto rounded-xl bg-surface-2 p-3 font-mono text-[0.71875rem] leading-relaxed">
      {eventos.length === 0 && (
        <div className="flex items-center gap-2 text-faint">
          <CircleDashed className="size-3.5" /> Sem registros ainda.
        </div>
      )}
      {eventos.map((e) => (
        <div
          key={e.id}
          className={clsx("flex gap-3 whitespace-pre-wrap", e.nivel === "erro" ? "text-danger" : e.nivel === "aviso" ? "text-warn" : "text-muted")}
        >
          <span className="shrink-0 text-faint" title={dicaUtc(e.ts)}>
            {dataHora(e.ts, true).slice(11)}
          </span>
          <span className="min-w-0 break-words">
            <ComLinksDeItem texto={e.mensagem} />
          </span>
        </div>
      ))}
      <div ref={fim} />
    </div>
  );
}

export function duracao(ini: string | null, fim: string | null) {
  if (!ini) return "—";
  const s = Math.max(0, Math.round(((fim ? Date.parse(fim) : Date.now()) - Date.parse(ini)) / 1000));
  if (s < 60) return `${s} s`;
  const m = Math.floor(s / 60);
  return m < 60 ? `${m} min ${s % 60} s` : `${Math.floor(m / 60)} h ${m % 60} min`;
}

export const dataUtc = (ts: string | null) => {
  if (!ts) return "—";
  const d = new Date(ts);
  return d.toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "medium" });
};
