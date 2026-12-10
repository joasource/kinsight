// Andamento na própria etapa: a tarefa que roda (barra, quanto falta, Cancelar), a estimativa do botão e a última
// execução. Que etapa cada tarefa atende vem do servidor (/processamento/andamento): as etapas 1 a 4 rodam pela
// mesma operação, e o passo "texto" serve aos áudios (transcrição) e às mídias.
import { useMutation, useQuery } from "@tanstack/react-query";
import { CircleDashed, History, X } from "lucide-react";
import { useRef } from "react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import type { AndamentoCentral, RitmoEtapa, Tarefa, UltimaExecucao } from "@/api/types";
import { Barra, duracao } from "@/components/Tarefas";
import { useToast } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { dataHora, num } from "@/lib/format";
import type { Etapa } from "./etapas";

/** Andamento das etapas; relido quando muda o conjunto de tarefas ativas (a etapa de cada uma vem junto). */
export function useAndamento(ativas: Tarefa[] | undefined) {
  const chave = (ativas ?? []).map((t) => t.id).join(",");
  return useQuery({
    queryKey: ["processamento-andamento", chave],
    queryFn: () => api.get<AndamentoCentral>("/processamento/andamento"),
    placeholderData: (anterior) => anterior,
  });
}

/** A tarefa ativa de cada etapa: a que executa, senão a primeira da fila. */
export function tarefasPorEtapa(andamento: AndamentoCentral | undefined, ativas: Tarefa[] | undefined): Partial<Record<Etapa, Tarefa>> {
  const out: Partial<Record<Etapa, Tarefa>> = {};
  for (const a of andamento?.ativas ?? []) {
    const t = ativas?.find((x) => x.id === a.tarefa_id);
    if (!t) continue;
    for (const e of a.etapas as Etapa[]) if (!out[e] || (out[e]!.estado === "fila" && t.estado === "executando")) out[e] = t;
  }
  return out;
}

/** "~40 min", "~3 h", "~2 dias": sempre aproximado. */
export function tempoAprox(seg: number): string {
  if (seg < 90) return "~1 min";
  const min = Math.round(seg / 60);
  if (min < 60) return `~${min} min`;
  const h = seg / 3600;
  if (h < 10) return `~${num(Math.round(h * 2) / 2)} h`;
  if (h < 48) return `~${Math.round(h)} h`;
  return `~${Math.round(h / 24)} dias`;
}

/** Estimativa do botão para ``n`` itens; sem ritmo (nem histórico nem conta da prévia), nada. */
export function estimativa(ritmo: RitmoEtapa | null | undefined, n: number): { texto: string; dica: string } | null {
  if (!ritmo || n <= 0) return null;
  return {
    texto: tempoAprox(ritmo.segundos_por_item * n),
    dica:
      ritmo.base === "historico"
        ? "Estimativa pelo ritmo das últimas execuções desta etapa no caso"
        : "Estimativa pela conta fixa da prévia (o caso ainda não tem execução desta etapa que sirva de base)",
  };
}

// Quanto falta pelo ritmo visto nesta tela: do primeiro instante em que a fase atual apareceu até agora (a carga do
// modelo e as fases anteriores, sem contagem, ficam de fora).
function useRestante(t: Tarefa): number | null {
  const marco = useRef<{ id: number; etapa: string | null; em: number; feito: number } | null>(null);
  const feito = t.feito ?? 0;
  if (!marco.current || marco.current.id !== t.id || marco.current.etapa !== t.etapa || feito < marco.current.feito)
    marco.current = { id: t.id, etapa: t.etapa, em: Date.now(), feito };
  const m = marco.current;
  const passou = (Date.now() - m.em) / 1000;
  if (!t.total || feito <= m.feito || passou < 5) return null;
  return ((t.total - feito) * passou) / (feito - m.feito);
}

export function TarefaNoCartao({ tarefa: t }: { tarefa: Tarefa }) {
  const { user, admin } = useAuth();
  const toast = useToast();
  const restante = useRestante(t);
  const cancelar = useMutation({
    mutationFn: () => api.post<Tarefa>(`/tarefas/${t.id}/cancelar`),
    onSuccess: () => toast("Cancelamento solicitado."),
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const podeCancelar = (admin || t.usuario === user?.login) && !t.cancelar;
  const pct = t.total ? Math.floor(((t.feito ?? 0) / t.total) * 100) : null;
  return (
    <div className="mt-3 rounded-lg border border-accent/40 bg-accent/5 px-3 py-2 text-xs" role="status" aria-label={`Tarefa rodando: ${t.titulo}`}>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <CircleDashed className="size-3.5 shrink-0 animate-spin text-accent" />
        <Link to={`/tarefas/${t.id}`} className="min-w-0 truncate font-medium hover:underline" title="Abrir a tarefa">
          {t.estado === "fila" ? "Na fila" : t.cancelar ? "Cancelando…" : (t.etapa ?? "Começando…")}
        </Link>
        {t.estado === "executando" && t.total ? (
          <span className="tabular-nums text-muted">
            {num(t.feito ?? 0)} de {num(t.total)} ({pct}%)
          </span>
        ) : null}
        {restante != null && <span className="text-muted">· falta {tempoAprox(restante)} nesta fase</span>}
        {podeCancelar && (
          <button
            type="button"
            className="btn btn-ghost ml-auto px-1.5 py-0.5 text-xs text-danger"
            disabled={cancelar.isPending}
            onClick={() => cancelar.mutate()}
          >
            <X className="size-3" /> Cancelar
          </button>
        )}
      </div>
      {t.estado === "executando" && (
        <div className="mt-1.5">
          <Barra feito={t.feito} total={t.total} indeterminada={!t.total} />
        </div>
      )}
    </div>
  );
}

const ESTADO_EXECUCAO: Record<string, { rotulo: string; cor: string }> = {
  concluida: { rotulo: "concluída", cor: "text-ok" },
  parcial: { rotulo: "parcial", cor: "text-warn" },
  falhou: { rotulo: "falhou", cor: "text-danger" },
  cancelada: { rotulo: "cancelada", cor: "text-muted" },
  interrompida: { rotulo: "interrompida", cor: "text-warn" },
};

export function UltimaExecucaoLinha({ u }: { u: UltimaExecucao }) {
  const e = ESTADO_EXECUCAO[u.estado] ?? { rotulo: u.estado, cor: "text-muted" };
  const conteudo = (
    <>
      <History className="size-3 shrink-0" /> Última execução: {dataHora(u.iniciado_em)}
      {u.finalizado_em && ` · ${duracao(u.iniciado_em, u.finalizado_em)}`}
      {u.usuario && ` · ${u.usuario}`}
      {u.fontes.length > 0 && ` · só em ${u.fontes.length === 1 ? "1 fonte" : `${u.fontes.length} fontes`}`} · <span className={e.cor}>{e.rotulo}</span>
    </>
  );
  return u.tarefa_id ? (
    <Link to={`/tarefas/${u.tarefa_id}`} className="mt-2 flex flex-wrap items-center gap-1 text-[11px] text-faint hover:text-text" title="Abrir a tarefa">
      {conteudo}
    </Link>
  ) : (
    <p className="mt-2 flex flex-wrap items-center gap-1 text-[11px] text-faint">{conteudo}</p>
  );
}
