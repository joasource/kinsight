import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import type { ChaveIgnorada } from "@/api/types";
import { Carregando, Erro, Modal, useToast, Vazio } from "@/components/ui";
import { data } from "@/lib/format";
import { IconeTipo, rotuloTipo } from "./comum";

export function Ignorados({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ["entre-casos-ignorados"], queryFn: () => api.get<ChaveIgnorada[]>("/entre-casos/ignorados") });
  const tirar = useMutation({
    mutationFn: (uso: string) => api.delete(`/entre-casos/ignorados?chave=${encodeURIComponent(uso)}`),
    onSuccess: () => Promise.all(["entre-casos-cruzar", "entre-casos-chave", "entre-casos-ignorados"].map((k) => qc.invalidateQueries({ queryKey: [k] }))),
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  return (
    <Modal titulo="Chaves ignoradas" onClose={onClose} largura="max-w-2xl">
      <p className="mb-3 text-xs text-muted">Não aparecem no cruzamento em nenhum caso da instalação.</p>
      {q.isLoading ? (
        <Carregando />
      ) : q.error ? (
        <Erro erro={q.error} />
      ) : !q.data?.length ? (
        <Vazio titulo="Nenhuma chave ignorada">Para ignorar uma, abra as provas dela e use Ignorar em todos os casos.</Vazio>
      ) : (
        <ul className="divide-y divide-border">
          {q.data.map((i) => (
            <li key={`${i.tipo}:${i.chave}`} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2.5">
              <IconeTipo tipo={i.tipo} className="size-4 flex-none text-accent" />
              <div className="min-w-0 flex-1 basis-48">
                <div className="break-all text-sm font-medium">
                  <span className="text-muted">{rotuloTipo(i.tipo)}:</span> {i.exibir}
                </div>
                <div className="text-xs text-muted">
                  Motivo: {i.motivo} · por {i.criado_por ?? "?"} em {data(i.criado_em)}
                </div>
              </div>
              <button type="button" className="btn text-xs" disabled={tirar.isPending} onClick={() => tirar.mutate(`${i.tipo}:${i.chave}`)}>
                Deixar de ignorar
              </button>
            </li>
          ))}
        </ul>
      )}
    </Modal>
  );
}
