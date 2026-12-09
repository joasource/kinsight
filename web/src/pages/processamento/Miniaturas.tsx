// Miniaturas da galeria: a prévia diz quantas faltam, o tempo e o espaço antes de começar.
import { useQuery } from "@tanstack/react-query";
import { Images } from "lucide-react";
import { previaDe } from "@/api/client";
import { Carregando, Erro, Modal } from "@/components/ui";
import { horas, num } from "@/lib/format";
import { useOperacao } from "./comum";

export function PrepararMiniaturas({ fontes = [], onClose }: { fontes?: number[]; onClose: () => void }) {
  const parametros = fontes.length > 1 ? { fontes } : fontes.length ? { fonte_id: fontes[0] } : {};
  // gcTime 0: a contagem muda a cada rodada, nunca mostrar a de uma abertura anterior
  const previa = useQuery({
    queryKey: ["previa", "preparar_miniaturas", fontes.join(",")],
    queryFn: () => previaDe("preparar_miniaturas", parametros),
    gcTime: 0,
  });
  const operacao = useOperacao();
  const r = previa.data;
  return (
    <Modal titulo="Preparar miniaturas da galeria" onClose={onClose}>
      <p className="text-sm text-muted">Pode levar horas e pode ser cancelada: o que já foi feito fica. Enquanto roda, a galeria pode ficar mais lenta.</p>
      {previa.isLoading && <Carregando texto="Contando o que falta fazer…" />}
      {previa.error && <Erro erro={previa.error} />}
      {r && (
        <div className="mt-3 rounded-lg bg-surface-2 p-3 text-sm" data-testid="previa-miniaturas">
          A fazer: <b>{num(r.miniaturas)}</b> · já existem {num(r.ja_existem)}
          {!!r.com_senha && ` · ${num(r.com_senha)} PDF com senha (sem miniatura)`}
          <div className="mt-1 text-xs text-muted">
            Estimativa: {r.segundos < 3600 ? `${Math.max(1, Math.round(r.segundos / 60))} min` : horas(r.segundos)} e {num(Math.ceil(r.bytes / 1024 ** 2))} MB
            na pasta do caso.
          </div>
        </div>
      )}
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn" onClick={onClose}>
          Cancelar
        </button>
        <button
          className="btn btn-primary"
          disabled={!r?.miniaturas || operacao.isPending}
          onClick={() => operacao.mutate({ operacao: "preparar_miniaturas", parametros }, { onSuccess: onClose })}
        >
          <Images className="size-4" /> {r?.miniaturas ? `Preparar ${num(r.miniaturas)}` : "Preparar"}
        </button>
      </div>
    </Modal>
  );
}
