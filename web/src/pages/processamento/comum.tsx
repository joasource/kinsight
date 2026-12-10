import clsx from "clsx";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, CircleDashed } from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import type { SituacaoEtapas, Tarefa } from "@/api/types";
import { useToast } from "@/components/ui";
import { num } from "@/lib/format";
import type { Etapa, EtapaItens } from "./etapas";

export type Etapas = Omit<SituacaoEtapas, "por_fonte" | "google_fotos">;

export type Escopo = { conversa?: number; fontes?: number[] };

const msgErro = (e: unknown) => (e instanceof Error ? e.message : "Erro");

// A Central fica na tela depois de pôr na fila (dá para enfileirar várias fontes/etapas seguidas): a tarefa
// aparece no quadro de tarefas ativas do topo, que leva à página dela.
export function useLancar() {
  const toast = useToast();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: { etapas: Etapa[]; refazer?: boolean; promocoes?: boolean; atividade?: boolean; google_fotos?: boolean; paralelo?: number } & Escopo) =>
      api.post<Tarefa[]>("/processamento/lancar", b),
    onSuccess: (ts) => {
      toast(ts.length > 1 ? `${ts.length} tarefas na fila` : `Na fila: ${ts[0].titulo}`);
      qc.invalidateQueries({ queryKey: ["tarefas", "ativas"] });
    },
    onError: (e) => toast(msgErro(e), "erro"),
  });
}

export function useOperacao() {
  const toast = useToast();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: { operacao: string; parametros?: Record<string, unknown> }) => api.post<Tarefa>("/tarefas", { parametros: {}, ...b }),
    onSuccess: (t) => {
      toast(`Na fila: ${t.titulo}`);
      qc.invalidateQueries({ queryKey: ["tarefas", "ativas"] });
    },
    onError: (e) => toast(msgErro(e), "erro"),
  });
}

/** Chip no lugar do botão enquanto a tarefa lançada dali está na fila ou rodando. */
export function NaFila({ id, pequeno }: { id: number; pequeno?: boolean }) {
  return (
    <Link to={`/tarefas/${id}`} className={clsx("chip border-accent/50 text-accent hover:border-accent", pequeno && "text-xs")} title="Abrir a tarefa">
      <CircleDashed className="size-3 animate-spin" /> na fila
    </Link>
  );
}

export function Contador({ n, rotulo, cor }: { n: number; rotulo: string; cor?: "warn" | "accent" }) {
  if (!n) return null;
  return (
    <span className={clsx("chip", cor === "warn" ? "border-warn/50 text-warn" : cor === "accent" ? "border-accent/50 text-accent" : "")}>
      <b className="tabular-nums">{num(n)}</b> {rotulo}
    </span>
  );
}

/** Abre no Explorador os itens que faltam na etapa (no caso todo, na conversa ou nas fontes escolhidas). */
export function VerItens({ etapa, n, conversa, fontes }: { etapa: EtapaItens; n: number } & Escopo) {
  if (!n) return null;
  const p = new URLSearchParams({ pendente: etapa });
  if (conversa) p.set("conversas", String(conversa));
  if (fontes?.length) p.set("fontes", fontes.join(","));
  return (
    <Link to={`/explorar?${p}`} className="chip hover:border-accent" title="Lista no Explorador os itens que faltam nesta etapa">
      ver {n === 1 ? "o item" : `os ${num(n)} itens`} <ArrowRight className="size-3" />
    </Link>
  );
}

export function VerBaixaConfianca({ n, conversa, fontes }: { n: number } & Escopo) {
  if (!n) return null;
  const p = new URLSearchParams({ status: "baixa_confianca" });
  if (conversa) p.set("conversas", String(conversa));
  if (fontes?.length) p.set("fontes", fontes.join(","));
  return (
    <Link to={`/explorar?${p}`} className="chip hover:border-accent" title="Lista no Explorador os áudios com transcrição de baixa confiança">
      <b className="tabular-nums">{num(n)}</b> de baixa confiança <ArrowRight className="size-3" />
    </Link>
  );
}
