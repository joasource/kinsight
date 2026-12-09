import clsx from "clsx";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import type { EstadoFio, Fio } from "@/api/types";
import { Carregando, Erro, Segmentado, useToast, Vazio } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { data, num } from "@/lib/format";
import { ESTADO_FIO, Refs, msgErro, useInvalidar } from "./comum";

// ─── Fios abertos ────────────────────────────────────────────────────────────

export function AbaFios({ onAudio }: { onAudio: (id: number) => void }) {
  const { podeEditar } = useAuth();
  const toast = useToast();
  const invalidar = useInvalidar();
  const [situacao, setSituacao] = useState<"aberto" | "encerrado" | "">("aberto");
  const [estado, setEstado] = useState<EstadoFio | "">("");
  const q = useQuery({
    queryKey: ["sintese-fios", situacao, estado],
    queryFn: () => api.get<{ itens: Fio[] }>("/sintese/fios", { situacao, estado }),
  });
  const decidir = useMutation({
    mutationFn: ({ id, estado }: { id: number; estado: EstadoFio }) => api.post(`/sintese/fios/${id}`, { estado }),
    onSuccess: invalidar,
    onError: (e) => toast(msgErro(e), "erro"),
  });
  return (
    <div className="px-6 py-4">
      <p className="mb-3 max-w-3xl text-sm text-muted">
        Assuntos pendentes que a IA acompanhou ao ler cada conversa (pagamentos combinados, entregas marcadas, pessoas a identificar). “Aberto” = continuava
        pendente no último áudio analisado; “encerrado” = a IA o retirou da memória por considerá-lo resolvido.
      </p>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Segmentado
          valor={situacao}
          onChange={setSituacao}
          opcoes={[
            { valor: "aberto" as const, rotulo: "Abertos" },
            { valor: "encerrado" as const, rotulo: "Encerrados pela IA" },
            { valor: "" as const, rotulo: "Todos" },
          ]}
        />
        <select className="input w-auto py-1 text-sm" value={estado} onChange={(e) => setEstado(e.target.value as EstadoFio | "")}>
          <option value="">Qualquer decisão (exceto descartados)</option>
          {Object.entries(ESTADO_FIO).map(([v, r]) => (
            <option key={v} value={v}>
              {r}
            </option>
          ))}
        </select>
        {q.data && <span className="ml-auto text-xs text-muted">{num(q.data.itens.length)} fios</span>}
      </div>
      {q.isLoading ? (
        <Carregando />
      ) : q.error ? (
        <Erro erro={q.error} />
      ) : !q.data?.itens.length ? (
        <Vazio titulo="Nenhum fio">Os fios vêm da memória da análise por LLM; gere a síntese para consolidá-los.</Vazio>
      ) : (
        <div className="divide-y divide-border">
          {q.data.itens.map((f) => (
            <div key={f.id} className="flex gap-3 py-2.5">
              <span className={clsx("mt-2 size-2 shrink-0 rounded-full", f.situacao === "aberto" ? "bg-warn" : "bg-border-strong")} />
              <div className="min-w-0 flex-1 text-sm">
                <div className="leading-5">
                  {f.texto}
                  {f.audio_inicio && <Refs ids={[f.audio_inicio]} onAudio={onAudio} />}
                </div>
                <div className="mt-0.5 text-xs text-muted">
                  <Link to={`/sintese?conversa=${f.conversa_id}`} className="text-accent hover:underline">
                    {f.conversa ?? `Conversa #${f.conversa_id}`}
                  </Link>{" "}
                  · surgiu em {data(f.inicio)}
                  {f.fim && f.fim !== f.inicio && <> · acompanhado até {data(f.fim)}</>}
                  {f.estado !== "pendente" && (
                    <span className="ml-1 text-text">
                      · {ESTADO_FIO[f.estado]}
                      {f.decidido_por && <span className="text-faint"> ({f.decidido_por})</span>}
                    </span>
                  )}
                </div>
              </div>
              {podeEditar && (
                <select
                  className="input h-7 w-auto shrink-0 py-0 text-xs"
                  value={f.estado}
                  onChange={(e) => decidir.mutate({ id: f.id, estado: e.target.value as EstadoFio })}
                >
                  {Object.entries(ESTADO_FIO).map(([v, r]) => (
                    <option key={v} value={v}>
                      {r}
                    </option>
                  ))}
                </select>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
