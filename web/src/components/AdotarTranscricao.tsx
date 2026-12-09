// Diálogo de "Adotar transcrição" (prévia + tarefa): usado na Central de processamento (direto ou pelo diálogo Versões).
import { useMutation, useQuery } from "@tanstack/react-query";
import { Check, Undo2 } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, previaDe } from "@/api/client";
import type { Tarefa } from "@/api/types";
import { Erro, Modal, useToast } from "@/components/ui";
import { num } from "@/lib/format";

const msgErro = (e: unknown) => (e instanceof Error ? e.message : "Erro");

export default function AdotarTranscricao({ onClose, versao }: { onClose: () => void; versao: string }) {
  const [suspeitas, setSuspeitas] = useState(false);
  const params = { versao, incluir_suspeitas: suspeitas };
  const previa = useQuery({
    queryKey: ["previa-adotar", params],
    queryFn: () => previaDe("adotar_transcricao", params),
  });
  const nav = useNavigate();
  const toast = useToast();
  const criar = useMutation({
    mutationFn: (b: { operacao: string; parametros: Record<string, unknown> }) => api.post<Tarefa>("/tarefas", b),
    onSuccess: (t) => nav(`/tarefas/${t.id}`),
    onError: (e) => toast(msgErro(e), "erro"),
  });
  const voltar = versao === "iped";
  return (
    <Modal titulo={voltar ? "Voltar à transcrição original" : `Adotar ${versao}`} onClose={onClose}>
      <p className="text-sm text-muted">
        {voltar
          ? "Restaura o texto original da fonte em todos os áudios que usam outra versão."
          : "Passa a usar esta versão como texto dos áudios. A original fica guardada e dá para voltar a qualquer momento. É feita uma cópia de segurança do banco antes."}
      </p>
      {!voltar && (
        <label className="mt-3 flex items-center gap-2 text-sm">
          <input type="checkbox" className="accent-[var(--accent)]" checked={suspeitas} onChange={(e) => setSuspeitas(e.target.checked)} />
          Incluir as transcrições marcadas como possível texto inventado
        </label>
      )}
      <div className="mt-3 rounded-lg bg-surface-2 p-3 text-sm">
        {previa.data ? (
          <>
            {num(previa.data.com_versao)} áudios com esta versão{!voltar && <> · {num(previa.data.suspeitas)} suspeitas</>} ·{" "}
            {num(previa.data.conversas_afetadas)} conversas afetadas
            <div className="mt-1 text-xs text-warn">
              Depois: rode a indexação da busca semântica e a análise por LLM de novo. Só o que mudou é refeito, mas uma conversa com texto novo é relida do
              início (a memória muda).
            </div>
          </>
        ) : previa.error ? (
          <Erro erro={previa.error} />
        ) : (
          "Calculando…"
        )}
      </div>
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn" onClick={onClose}>
          Cancelar
        </button>
        <button
          className="btn btn-primary"
          disabled={!previa.data || criar.isPending}
          onClick={() => criar.mutate({ operacao: "adotar_transcricao", parametros: params })}
        >
          {voltar ? <Undo2 className="size-4" /> : <Check className="size-4" />} {voltar ? "Voltar à original" : "Adotar"}
        </button>
      </div>
    </Modal>
  );
}
