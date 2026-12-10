// Pré-requisitos no cabeçalho da Central: Ollama, modelo da busca, Whisper, modelos de rosto e GPU num chip só;
// ao clicar, o que falta e o comando que resolve. O servidor só lista os modelos do Ollama (não carrega nenhum).
import clsx from "clsx";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Check, CircleDashed } from "lucide-react";
import { api } from "@/api/client";
import type { Requisito } from "@/api/types";
import { Modal } from "@/components/ui";

// Fora da chave ["processamento"]: as tarefas que terminam releem a situação, não a lista do Ollama.
export function useRequisitos() {
  return useQuery({
    queryKey: ["requisitos-processamento"],
    queryFn: () => api.get<Requisito[]>("/processamento/requisitos"),
    staleTime: 60_000,
  });
}

export function ChipRequisitos({ onAbrir }: { onAbrir: () => void }) {
  const { data, isLoading } = useRequisitos();
  if (isLoading || !data)
    return (
      <span className="chip text-faint">
        <CircleDashed className="size-3 animate-spin" /> Pré-requisitos…
      </span>
    );
  const faltam = data.filter((r) => !r.ok).length;
  return (
    <button
      type="button"
      className={clsx("chip", faltam ? "border-warn/50 text-warn hover:border-warn" : "border-ok/50 text-ok hover:border-ok")}
      title="Ollama, Whisper, modelos de rosto e GPU: o que as etapas precisam nesta máquina"
      onClick={onAbrir}
    >
      {faltam ? <AlertTriangle className="size-3" /> : <Check className="size-3" />}
      {faltam ? `${faltam} ${faltam === 1 ? "pré-requisito faltando" : "pré-requisitos faltando"}` : "Pré-requisitos ok"}
    </button>
  );
}

export function JanelaRequisitos({ onClose }: { onClose: () => void }) {
  const { data, refetch, isFetching } = useRequisitos();
  return (
    <Modal titulo="Pré-requisitos das etapas" onClose={onClose}>
      <ul className="space-y-3 text-sm">
        {data?.map((r) => (
          <li key={r.chave} className="flex gap-2">
            {r.ok ? <Check className="mt-0.5 size-4 shrink-0 text-ok" /> : <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warn" />}
            <div className="min-w-0">
              <div className="font-medium">{r.titulo}</div>
              <p className="text-xs text-muted">{r.mensagem}</p>
              {!r.ok && r.comando && (
                <p className="mt-1 text-xs">
                  No servidor: <code className="break-all font-mono">{r.comando}</code>
                </p>
              )}
            </div>
          </li>
        ))}
      </ul>
      <div className="mt-5 flex justify-end gap-2">
        <button className="btn btn-ghost" disabled={isFetching} onClick={() => refetch()}>
          Conferir de novo
        </button>
        <button className="btn" onClick={onClose}>
          Fechar
        </button>
      </div>
    </Modal>
  );
}
