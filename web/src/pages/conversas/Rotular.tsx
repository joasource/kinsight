import { invalidarTudo } from "@/lib/invalidar";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "@/api/client";
import type { ConversaDetalhe } from "@/api/types";
import { Modal, useToast } from "@/components/ui";

export function Rotular({ c, onClose }: { c: ConversaDetalhe; onClose: () => void }) {
  const [rotulo, setRotulo] = useState(c.rotulo ?? "");
  const [notas, setNotas] = useState(c.notas ?? "");
  const qc = useQueryClient();
  const toast = useToast();
  const salvar = useMutation({
    mutationFn: () =>
      c.numero
        ? api.patch(`/participantes/${c.numero}`, { rotulo: rotulo || null }).then(() => api.patch(`/conversas/${c.id}`, { notas: notas || null }))
        : api.patch(`/conversas/${c.id}`, { rotulo: rotulo || null, notas: notas || null }),
    onSuccess: () => {
      invalidarTudo(qc);
      toast("Rótulo salvo.");
      onClose();
    },
  });
  return (
    <Modal titulo="Identificar conversa" onClose={onClose}>
      <div className="space-y-3">
        <div>
          <div className="label mb-1">Rótulo</div>
          <input className="input w-full" value={rotulo} onChange={(e) => setRotulo(e.target.value)} placeholder="Ex.: Fornecedor 'Tito'" autoFocus />
          {c.numero && <div className="mt-1 text-xs text-muted">Aplicado ao número {c.telefone} em todas as contas.</div>}
        </div>
        <div>
          <div className="label mb-1">Notas</div>
          <textarea className="input min-h-24 w-full" value={notas} onChange={(e) => setNotas(e.target.value)} />
        </div>
        <button className="btn btn-primary w-full justify-center" onClick={() => salvar.mutate()}>
          Salvar
        </button>
      </div>
    </Modal>
  );
}
