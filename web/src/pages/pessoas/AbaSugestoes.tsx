import clsx from "clsx";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Check, ListChecks, CircleSlash } from "lucide-react";
import { useMemo, useState } from "react";
import { api } from "@/api/client";
import type { Sugestoes } from "@/api/types";
import { Carregando, Erro, useToast, Vazio } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { num } from "@/lib/format";
import { AplicarSugestoes, linhasLote } from "./AplicarSugestoes";
import { AlvoChip, CONFIANCA, Evidencias, ORIGEM, SeletorEntidade, TIPOS_ID, useInvalidar } from "./comum";

export function AbaSugestoes({ onAudio, onPerfil }: { onAudio: (id: number) => void; onPerfil: (id: number) => void }) {
  const { podeEditar } = useAuth();
  const toast = useToast();
  const invalidar = useInvalidar();
  const { data, isLoading, error } = useQuery({ queryKey: ["entidades-sugestoes"], queryFn: () => api.get<Sugestoes>("/entidades/sugestoes") });
  const [outra, setOutra] = useState<Record<number, number | null>>({});
  const decidir = useMutation({
    mutationFn: (itens: { objeto: string; id: number; decisao: string; outra_entidade?: number }[]) => api.post<{ n: number }>("/entidades/decidir", { itens }),
    onSuccess: (r) => {
      toast(`${r.n} decisão(ões) registrada(s).`);
      invalidar();
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const [lote, setLote] = useState(false);
  const nConfiaveis = useMemo(() => (data ? linhasLote(data).filter((l) => l.confiavel).length : 0), [data]);

  if (isLoading) return <Carregando />;
  if (error)
    return (
      <div className="p-6">
        <Erro erro={error} />
      </div>
    );
  if (!data?.total) return <Vazio titulo="Nada a revisar">Rode “Buscar sugestões” depois que a análise por IA avançar.</Vazio>;

  const Botoes = ({ objeto, id }: { objeto: string; id: number }) =>
    podeEditar ? (
      <div className="flex gap-1.5">
        <button className="btn px-2 py-1 text-xs text-ok" onClick={() => decidir.mutate([{ objeto, id, decisao: "confirmar" }])}>
          <Check className="size-3.5" /> Confirmar
        </button>
        <button className="btn px-2 py-1 text-xs" onClick={() => decidir.mutate([{ objeto, id, decisao: "rejeitar" }])}>
          <CircleSlash className="size-3.5" /> Rejeitar
        </button>
      </div>
    ) : null;

  return (
    <div className="mx-auto max-w-4xl space-y-6 p-6">
      <div className="flex flex-wrap items-start gap-3">
        <p className="min-w-0 flex-1 text-sm text-muted">
          Propostas das regras e da IA. Cada uma traz o motivo e os áudios que a sustentam: ouça antes de decidir. Só o que for confirmado entra nos perfis, nos
          filtros e nos relatórios; tudo fica na auditoria.
        </p>
        {podeEditar && (
          <button type="button" className="btn shrink-0" onClick={() => setLote(true)}>
            <ListChecks className="size-4" /> Aplicar sugestões…{nConfiaveis > 0 && <span className="text-ok"> ({num(nConfiaveis)} confiáveis)</span>}
          </button>
        )}
      </div>
      {lote && <AplicarSugestoes data={data} onFechar={() => setLote(false)} />}

      {data.entidades.length > 0 && (
        <section>
          <div className="label mb-2">Cadastros sugeridos ({data.entidades.length})</div>
          <div className="space-y-2">
            {data.entidades.map((e) => (
              <div key={e.id} className="card p-4">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <button className="font-medium hover:underline" onClick={() => onPerfil(e.id)}>
                        {e.nome}
                      </button>
                      {e.alvo && <AlvoChip />}
                      <span className="chip py-0 text-[0.625rem]">{ORIGEM[e.origem] ?? e.origem}</span>
                    </div>
                    {e.descricao && <p className="mt-1 text-sm text-muted">{e.descricao}</p>}
                    {e.justificativa && <p className="mt-1 text-xs italic text-faint">{e.justificativa}</p>}
                    <div className="mt-1.5 flex flex-wrap gap-1">
                      {e.ids.map((i) => (
                        <span key={i.id} className="chip py-0 text-[0.6875rem]">
                          <span className="text-faint">{TIPOS_ID[i.tipo]}:</span> {i.valor}
                        </span>
                      ))}
                    </div>
                  </div>
                  <Botoes objeto="entidade" id={e.id} />
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {data.resolucoes.length > 0 && (
        <section>
          <div className="label mb-2">Quem é quem ({data.resolucoes.length})</div>
          <div className="space-y-2">
            {data.resolucoes.map((r) => (
              <div key={r.id} className="card p-4">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5 text-sm">
                      <b>“{r.valor}”</b>
                      <span className="text-faint">{r.conversa ? `na conversa ${r.conversa}` : "em todas as conversas"}</span>
                      <span className="text-xs text-faint">({num(r.n)} citações)</span>
                      <span className="text-faint">→</span>
                      <button className="font-medium text-accent hover:underline" onClick={() => onPerfil(r.entidade_id)}>
                        {r.entidade_nome}
                      </button>
                      {r.alvo && <AlvoChip />}
                      {r.entidade_estado === "sugerida" && <span className="chip py-0 text-[0.625rem] text-warn">cadastro novo</span>}
                    </div>
                    <div className="mt-1 flex flex-wrap gap-1.5 text-[0.6875rem]">
                      <span
                        className={clsx("chip py-0", r.confianca === "alta" ? "text-ok" : r.confianca === "baixa" ? "text-warn" : "")}
                        title={r.origem === "llm" ? "Confiança declarada pela IA: indicativa, não calibrada" : undefined}
                      >
                        {CONFIANCA[r.confianca ?? "baixa"]}
                        {r.origem === "llm" && " (segundo a IA)"}
                      </span>
                      <span className="chip py-0">{ORIGEM[r.origem] ?? r.origem}</span>
                    </div>
                    {r.justificativa && <p className="mt-1.5 text-sm text-muted">{r.justificativa}</p>}
                    <Evidencias itens={r.evidencias} onAudio={onAudio} />
                  </div>
                  {podeEditar && (
                    <div className="flex w-56 shrink-0 flex-col gap-1.5">
                      <Botoes objeto="resolucao" id={r.id} />
                      <SeletorEntidade
                        valor={outra[r.id] ?? null}
                        onChange={(v) => setOutra((o) => ({ ...o, [r.id]: v }))}
                        excluir={r.entidade_id}
                        placeholder="É outra pessoa…"
                      />
                      {outra[r.id] != null && (
                        <button
                          className="btn px-2 py-1 text-xs"
                          onClick={() => decidir.mutate([{ objeto: "resolucao", id: r.id, decisao: "rejeitar", outra_entidade: outra[r.id]! }])}
                        >
                          Atribuir à pessoa escolhida
                        </button>
                      )}
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {data.ids.length > 0 && (
        <section>
          <div className="label mb-2">Identificadores sugeridos ({data.ids.length})</div>
          <div className="space-y-1.5">
            {data.ids.map((i) => (
              <div key={i.id} className="card flex items-center justify-between gap-3 px-4 py-2.5 text-sm">
                <span>
                  <span className="text-faint">{TIPOS_ID[i.tipo]}</span> <b>{i.valor}</b> para{" "}
                  <button className="text-accent hover:underline" onClick={() => onPerfil(i.entidade_id)}>
                    {i.entidade_nome}
                  </button>
                  <span className="text-xs text-faint"> · {ORIGEM[i.origem] ?? i.origem}</span>
                </span>
                <Botoes objeto="id" id={i.id} />
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
