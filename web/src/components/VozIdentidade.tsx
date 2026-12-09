import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, CircleSlash, ShieldAlert, Undo2, UserPlus } from "lucide-react";
import { useCallback, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import type { EntidadeResumo, Sugestao, VozDetalhe } from "@/api/types";
import { Modal, useToast } from "@/components/ui";
import { useAuth } from "@/lib/auth";

export const TIPO_SUGESTAO: Record<Sugestao["tipo"], { rotulo: string; titulo: string }> = {
  titular: { rotulo: "titular da conta", titulo: "Estimativa: a voz que mais se repete nas conversas da conta" },
  contato: { rotulo: "contato", titulo: "Estimativa: a voz que não é a do titular numa conversa individual" },
  remetente: {
    rotulo: "remetente",
    titulo: "Segundo a base de mensagens: a voz da maioria dos áudios originais que este número enviou (encaminhados não contam)",
  },
};

export const msgErro = (e: unknown) => (e instanceof Error ? e.message : "Erro");

/** Recarrega tudo o que mostra vozes (página Vozes, falante do áudio, pessoas e vozes das conversas). */
export function useInvalidarVozes() {
  const qc = useQueryClient();
  return useCallback(() => {
    for (const k of ["vozes", "voz", "audio", "entidades", "conversa-vozes"]) qc.invalidateQueries({ queryKey: [k] });
  }, [qc]);
}

/** Identidade de uma voz: confirmar sugestão, cadastrar pessoa nova, associar a outra ou desfazer. */
export default function VozIdentidade({ v }: { v: VozDetalhe }) {
  const { podeEditar } = useAuth();
  const toast = useToast();
  const invalidar = useInvalidarVozes();
  const [nova, setNova] = useState<{ sugestao?: Sugestao; nome: string } | null>(null);
  const [outra, setOutra] = useState<number | null>(null);
  const pessoas = useQuery({
    queryKey: ["entidades", "com-sugeridas"],
    queryFn: () => api.get<{ itens: EntidadeResumo[] }>("/entidades", { sugeridas: "true" }),
    enabled: podeEditar,
  });
  const identificar = useMutation({
    mutationFn: (b: { entidade_id?: number | null; sugestao_id?: number; nova_pessoa?: string }) => api.post(`/vozes/${v.id}/identificar`, b),
    onSuccess: () => {
      invalidar();
      setNova(null);
      setOutra(null);
      toast("Identidade da voz confirmada");
    },
    onError: (e) => toast(msgErro(e), "erro"),
  });
  const desfazer = useMutation({ mutationFn: () => api.post(`/vozes/${v.id}/desfazer`), onSuccess: invalidar, onError: (e) => toast(msgErro(e), "erro") });
  const rejeitar = useMutation({
    mutationFn: (id: number) => api.post(`/vozes/sugestoes/${id}/rejeitar`),
    onSuccess: invalidar,
    onError: (e) => toast(msgErro(e), "erro"),
  });
  const aceitar = (s: Sugestao) =>
    s.entidade_id
      ? identificar.mutate({ entidade_id: s.entidade_id, sugestao_id: s.id })
      : setNova({
          sugestao: s,
          nome:
            s.nome_sugerido ??
            (s.tipo === "titular" || (s.tipo === "remetente" && s.conta_id)
              ? `Titular da conta ${s.telefone_fmt ?? ""}`.trim()
              : `Contato ${s.telefone_fmt ?? ""}`.trim()),
        });

  return (
    <section className="border-t border-border px-6 py-4">
      <div className="label mb-2">Identidade</div>
      {v.estado === "confirmada" ? (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <Check className="size-4 text-ok" />
          <Link to={`/pessoas?id=${v.entidade_id}`} className="font-medium text-accent hover:underline">
            {v.entidade}
          </Link>
          <span className="text-xs text-muted">confirmada por {v.decidido_por}</span>
          {podeEditar && (
            <button className="btn ml-auto px-2 py-0.5 text-xs" onClick={() => desfazer.mutate()}>
              <Undo2 className="size-3" /> Desfazer
            </button>
          )}
        </div>
      ) : (
        <div className="text-sm text-muted">Sem identidade confirmada: esta voz não é usada fora desta página.</div>
      )}
      {new Set(v.sugestoes.filter((x) => x.tipo === "titular" && x.estado !== "rejeitada").map((x) => x.conta_id)).size > 1 && (
        <div className="mt-3 rounded-lg border border-warn/50 p-2 text-xs text-warn">
          Esta voz é sugerida como titular de mais de uma conta. Um backup tem um só dono: vale a conta em que ela é mais firme (ou a aceita); rejeite a
          sugestão errada.
        </div>
      )}
      {!!v.sugestoes.filter((s) => s.estado === "sugerida").length && (
        <div className="mt-3 space-y-2">
          {v.sugestoes
            .filter((s) => s.estado === "sugerida")
            .map((s) => (
              <div key={s.id} className="rounded-lg border border-border p-3 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="chip py-0 text-[0.625rem] text-accent" title={TIPO_SUGESTAO[s.tipo].titulo}>
                    {s.tipo === "remetente" && s.conta_id ? "remetente · titular da conta" : TIPO_SUGESTAO[s.tipo].rotulo}
                  </span>
                  {s.forte && (
                    <span
                      className="chip py-0 text-[0.625rem] text-ok"
                      title="Muitos áudios originais do remetente, quase todos nesta voz: pode ser aceita em lote"
                    >
                      forte
                    </span>
                  )}
                  <b className="font-medium">{s.entidade ?? s.telefone_fmt ?? "—"}</b>
                  {s.entidade && s.telefone_fmt && <span className="text-xs text-faint">{s.telefone_fmt}</span>}
                  {s.conversa_id && (
                    <Link to={`/conversas/${s.conversa_id}`} className="text-xs text-accent hover:underline">
                      {s.conversa}
                    </Link>
                  )}
                </div>
                <div className="mt-1 text-xs text-muted">{s.justificativa}</div>
                {podeEditar && (
                  <div className="mt-2 flex gap-1.5">
                    {!s.entidade_id && s.candidata && (
                      <button
                        className="btn px-2 py-0.5 text-xs"
                        onClick={() => identificar.mutate({ entidade_id: s.candidata!.id, sugestao_id: s.id })}
                        title="Pessoa já cadastrada com o nome que você deu a este número; o telefone da sugestão vai para o cadastro dela"
                      >
                        <Check className="size-3.5 text-ok" /> É {s.candidata.nome}
                      </button>
                    )}
                    <button className="btn px-2 py-0.5 text-xs" onClick={() => aceitar(s)}>
                      {s.entidade_id ? <Check className="size-3.5 text-ok" /> : <UserPlus className="size-3.5" />}{" "}
                      {s.entidade_id ? "Confirmar" : s.candidata ? "Cadastrar outra pessoa" : "Cadastrar e confirmar"}
                    </button>
                    <button className="btn px-2 py-0.5 text-xs" onClick={() => rejeitar.mutate(s.id)}>
                      <CircleSlash className="size-3.5 text-danger" /> Rejeitar
                    </button>
                  </div>
                )}
              </div>
            ))}
        </div>
      )}
      {podeEditar && v.estado !== "confirmada" && (
        <div className="mt-3 flex items-center gap-2">
          <select className="input min-w-0 flex-1 py-1 text-sm" value={outra ?? ""} onChange={(e) => setOutra(e.target.value ? Number(e.target.value) : null)}>
            <option value="">Associar a outra pessoa cadastrada…</option>
            {pessoas.data?.itens
              .filter((e) => e.tipo === "pessoa")
              .map((e) => (
                <option key={e.id} value={e.id}>
                  {e.alvo ? "● " : ""}
                  {e.nome}
                  {e.estado === "sugerida" ? " (sugerida)" : ""}
                </option>
              ))}
          </select>
          <button
            className="btn px-2 py-1 text-xs"
            disabled={outra == null}
            onClick={() => identificar.mutate({ entidade_id: outra })}
            title="Associa a voz a esta pessoa"
          >
            <Check className="size-3.5" /> Associar
          </button>
        </div>
      )}
      <div className="mt-3 flex items-start gap-1.5 text-xs text-faint">
        <ShieldAlert className="mt-0.5 size-3.5 shrink-0" /> Ouça as amostras antes de confirmar. Confirmar faz esta voz aparecer como “falante provável” nos
        áudios, nos pedidos à IA e no relatório.
      </div>
      {nova && (
        <Modal titulo="Cadastrar pessoa e confirmar a voz" onClose={() => setNova(null)}>
          <label className="text-sm">
            <div className="mb-1 font-medium">Nome</div>
            <input className="input w-full" value={nova.nome} maxLength={200} onChange={(e) => setNova({ ...nova, nome: e.target.value })} />
          </label>
          {nova.sugestao?.telefone_fmt && <div className="mt-2 text-xs text-muted">Telefone: {nova.sugestao.telefone_fmt} (fica no cadastro)</div>}
          <div className="mt-4 flex justify-end gap-2">
            <button className="btn" onClick={() => setNova(null)}>
              Cancelar
            </button>
            <button
              className="btn btn-primary"
              disabled={!nova.nome.trim() || identificar.isPending}
              onClick={() => identificar.mutate({ sugestao_id: nova.sugestao?.id, nova_pessoa: nova.nome.trim() })}
            >
              <UserPlus className="size-4" /> Cadastrar
            </button>
          </div>
        </Modal>
      )}
    </section>
  );
}
