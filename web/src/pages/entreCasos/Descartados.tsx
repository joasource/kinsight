import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Undo2 } from "lucide-react";
import { api } from "@/api/client";
import type { ChaveDescartada } from "@/api/types";
import { Carregando, Erro, Modal, useToast, Vazio } from "@/components/ui";
import { data } from "@/lib/format";
import { curto, IconeTipo, rotuloTipo } from "./comum";

/** O que o analista descartou, por par de casos. ``onAbrir`` leva às provas da chave (falta quando nenhum caso participa). */
export function Descartados({ onAbrir, onClose }: { onAbrir?: (chave: string) => void; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ["entre-casos-descartados"], queryFn: () => api.get<ChaveDescartada[]>("/entre-casos/descartados") });
  const desfazer = useMutation({
    mutationFn: (d: ChaveDescartada) =>
      api.post("/entre-casos/decisao", { casos: d.casos.map((c) => c.slug), chave: `${d.tipo}:${d.chave}`, decisao: null, nota: null }),
    onSuccess: () => Promise.all(["entre-casos-cruzar", "entre-casos-chave", "entre-casos-descartados"].map((k) => qc.invalidateQueries({ queryKey: [k] }))),
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  return (
    <Modal titulo="Descartados" onClose={onClose} largura="max-w-2xl">
      <p className="mb-3 text-xs text-muted">
        Cada descarte vale para os dois casos indicados. Os itens continuam nos casos; Desfazer devolve a coincidência à lista.
      </p>
      {q.isLoading ? (
        <Carregando />
      ) : q.error ? (
        <Erro erro={q.error} />
      ) : !q.data?.length ? (
        <Vazio titulo="Nada descartado">Para descartar uma coincidência, abra as provas dela e use Descartar.</Vazio>
      ) : (
        <ul className="divide-y divide-border">
          {q.data.map((d) => {
            const uso = `${d.tipo}:${d.chave}`;
            return (
              <li key={`${uso} ${d.casos.map((c) => c.slug).join()}`} data-descartado={uso} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2.5">
                <IconeTipo tipo={d.tipo} className="size-4 flex-none text-accent" />
                <div className="min-w-0 flex-1 basis-48">
                  <div className="break-all text-sm font-medium" title={d.exibir}>
                    <span className="text-muted">{rotuloTipo(d.tipo)}:</span> {d.tipo === "arquivo" ? curto(d.exibir) : d.exibir}
                  </div>
                  <div className="text-xs">{d.casos.map((c) => c.nome).join(" e ")}</div>
                  {d.nota && <div className="text-xs text-muted [overflow-wrap:anywhere]">Nota: {d.nota}</div>}
                  <div className="text-xs text-muted">
                    por {d.decidido_por ?? "?"} em {data(d.decidido_em)}
                  </div>
                </div>
                {onAbrir && (
                  <button type="button" className="btn text-xs" onClick={() => onAbrir(uso)}>
                    Ver provas
                  </button>
                )}
                <button
                  type="button"
                  className="btn text-xs"
                  disabled={!d.pode_desfazer || desfazer.isPending}
                  title={d.pode_desfazer ? undefined : "É preciso poder alterar os dois casos"}
                  onClick={() => desfazer.mutate(d)}
                >
                  <Undo2 className="size-3.5" /> Desfazer
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </Modal>
  );
}
