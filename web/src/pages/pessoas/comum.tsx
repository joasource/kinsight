import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Target } from "lucide-react";
import { useCallback, type ReactNode } from "react";
import { api } from "@/api/client";
import type { EntidadeResumo, TipoEntidade, TipoIdentificador } from "@/api/types";
import { data } from "@/lib/format";

export const TIPOS: Record<TipoEntidade, string> = {
  pessoa: "Pessoa",
  empresa: "Empresa",
  veiculo: "Veículo",
  conta_financeira: "Conta financeira",
  local: "Local",
};
export const TIPOS_ID: Record<TipoIdentificador, string> = {
  nome: "Nome",
  apelido: "Apelido",
  telefone: "Telefone",
  email: "E-mail",
  documento: "Documento",
  placa: "Placa",
  conta: "Conta",
};
export const ORIGEM: Record<string, string> = {
  analista: "analista",
  conta: "extração (conta)",
  briefing: "briefing (IA)",
  regra: "regra",
  llm: "IA",
  pix: "consulta PIX",
  fonte: "extração (agenda/contatos)",
};
export const CONFIANCA: Record<string, string> = { alta: "confiança alta", media: "confiança média", baixa: "confiança baixa" };

export function useInvalidar() {
  const qc = useQueryClient();
  return useCallback(() => {
    for (const k of ["entidades", "entidade", "entidades-sugestoes", "nao-identificados", "audio"]) {
      qc.invalidateQueries({ queryKey: [k] });
    }
  }, [qc]);
}

export function AlvoChip() {
  return (
    <span className="chip border-danger/50 py-0 text-[0.625rem] text-danger" title="Investigado (briefing)">
      <Target className="size-2.5" /> alvo
    </span>
  );
}

export function useEntidades(busca = "") {
  return useQuery({
    queryKey: ["entidades", busca],
    queryFn: () => api.get<{ itens: EntidadeResumo[]; pendentes: number }>("/entidades", busca ? { busca } : {}),
  });
}

/** Escolha de uma entidade cadastrada (alvos primeiro). */
export function SeletorEntidade({
  valor,
  onChange,
  excluir,
  placeholder = "Escolha a pessoa…",
}: {
  valor: number | null;
  onChange: (id: number | null) => void;
  excluir?: number;
  placeholder?: string;
}) {
  const { data } = useEntidades();
  return (
    <select className="input w-full" value={valor ?? ""} onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}>
      <option value="">{placeholder}</option>
      {data?.itens
        .filter((e) => e.id !== excluir)
        .map((e) => (
          <option key={e.id} value={e.id}>
            {e.alvo ? "● " : ""}
            {e.nome}
            {e.apelidos ? ` (${e.apelidos})` : ""} · {TIPOS[e.tipo]}
          </option>
        ))}
    </select>
  );
}

export function Secao({ titulo, children, acao }: { titulo: string; children: ReactNode; acao?: ReactNode }) {
  return (
    <section className="border-t border-border px-6 py-4">
      <div className="mb-2.5 flex items-center justify-between">
        <div className="label">{titulo}</div>
        {acao}
      </div>
      {children}
    </section>
  );
}

export function Evidencias({ itens, onAudio }: { itens: { id: number; ts_local: string | null; resumo: string | null }[]; onAudio: (id: number) => void }) {
  if (!itens.length) return null;
  return (
    <div className="mt-2 space-y-0.5">
      {itens.map((a) => (
        <button key={a.id} onClick={() => onAudio(a.id)} className="flex w-full gap-2 rounded px-1.5 py-1 text-left text-xs hover:bg-surface-2">
          <span className="shrink-0 font-mono text-faint">{data(a.ts_local)}</span>
          <span className="line-clamp-1 text-muted">{a.resumo || `áudio #${a.id}`}</span>
        </button>
      ))}
    </div>
  );
}
