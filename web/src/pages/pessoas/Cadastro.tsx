import { useMutation, useQuery } from "@tanstack/react-query";
import { Plus, Sparkles } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, previaDe } from "@/api/client";
import type { EntidadePerfil, Tarefa, TipoEntidade } from "@/api/types";
import { Erro, Modal, useToast } from "@/components/ui";
import { num } from "@/lib/format";
import { TIPOS, useInvalidar } from "./comum";

// ─── Cadastro ────────────────────────────────────────────────────────────────

export function NovaEntidade({
  onClose,
  inicial,
  aoCriar,
}: {
  onClose: () => void;
  inicial?: { nome?: string; apelido?: string; tipo?: TipoEntidade };
  aoCriar?: (id: number) => void;
}) {
  const toast = useToast();
  const invalidar = useInvalidar();
  const [tipo, setTipo] = useState<TipoEntidade>(inicial?.tipo ?? "pessoa");
  const [nome, setNome] = useState(inicial?.nome ?? "");
  const [apelidos, setApelidos] = useState(inicial?.apelido ?? "");
  const [telefones, setTelefones] = useState("");
  const [descricao, setDescricao] = useState("");
  const [alvo, setAlvo] = useState(false);
  const criar = useMutation({
    mutationFn: () =>
      api.post<EntidadePerfil>("/entidades", {
        tipo,
        nome,
        descricao: descricao || null,
        alvo,
        ids: [...apelidos.split(/[,;]/).map((v) => ["apelido", v.trim()]), ...telefones.split(/[,;]/).map((v) => ["telefone", v.trim()])].filter(([, v]) => v),
      }),
    onSuccess: (p) => {
      invalidar();
      toast(`${p.nome} cadastrado.`);
      aoCriar?.(p.id);
      onClose();
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  return (
    <Modal titulo="Cadastrar" onClose={onClose}>
      <div className="space-y-3">
        <div className="grid grid-cols-[1fr_160px] gap-2">
          <label className="flex flex-col gap-1">
            <span className="label">Nome</span>
            <input className="input" autoFocus value={nome} onChange={(e) => setNome(e.target.value)} placeholder="Nome mais completo conhecido" />
          </label>
          <label className="flex flex-col gap-1">
            <span className="label">Tipo</span>
            <select className="input" value={tipo} onChange={(e) => setTipo(e.target.value as TipoEntidade)}>
              {Object.entries(TIPOS).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </label>
        </div>
        <label className="flex flex-col gap-1">
          <span className="label">Apelidos (separados por vírgula)</span>
          <input className="input" value={apelidos} onChange={(e) => setApelidos(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1">
          <span className="label">Telefones (separados por vírgula)</span>
          <input className="input" value={telefones} onChange={(e) => setTelefones(e.target.value)} placeholder="(27) 99999-0000" />
        </label>
        <label className="flex flex-col gap-1">
          <span className="label">Descrição / papel</span>
          <textarea className="input min-h-16" value={descricao} onChange={(e) => setDescricao(e.target.value)} />
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" className="accent-[var(--accent)]" checked={alvo} onChange={(e) => setAlvo(e.target.checked)} />
          Investigado (alvo)
        </label>
        <div className="flex justify-end gap-2 pt-1">
          <button className="btn" onClick={onClose}>
            Cancelar
          </button>
          <button className="btn btn-primary" disabled={!nome.trim() || criar.isPending} onClick={() => criar.mutate()}>
            <Plus className="size-4" /> Cadastrar
          </button>
        </div>
      </div>
    </Modal>
  );
}

export function Identificar({ onClose }: { onClose: () => void }) {
  const nav = useNavigate();
  const toast = useToast();
  const [usarIa, setUsarIa] = useState(true);
  const [min, setMin] = useState(2);
  const params = { usar_ia: usarIa, min_mencoes: min };
  const previa = useQuery({
    queryKey: ["previa-identificar", usarIa, min],
    queryFn: () => previaDe("identificar_pessoas", params),
  });
  const criar = useMutation({
    mutationFn: () => api.post<Tarefa>("/tarefas", { operacao: "identificar_pessoas", parametros: params }),
    onSuccess: (t) => nav(`/tarefas/${t.id}`),
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  return (
    <Modal titulo="Buscar sugestões de identificação" onClose={onClose}>
      <p className="text-sm text-muted">
        Cadastra os titulares das contas, extrai do briefing os alvos e propõe quem é cada nome citado pela IA nos áudios relevantes. Tudo entra como{" "}
        <b>sugestão</b>: nada vale até um analista confirmar.
      </p>
      <div className="mt-4 space-y-3">
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" className="accent-[var(--accent)]" checked={usarIa} onChange={(e) => setUsarIa(e.target.checked)} />
          Consultar a IA (modelo local), com justificativa para cada sugestão
        </label>
        {usarIa && (
          <label className="flex items-center gap-2 text-sm">
            Só nomes citados pelo menos
            <input className="input w-16 py-1" type="number" min={1} value={min} onChange={(e) => setMin(Math.max(1, Number(e.target.value)))} />
            vez(es) na mesma conversa
          </label>
        )}
        <div className="rounded-lg bg-surface-2 p-3 text-sm">
          {previa.isLoading ? (
            "Calculando…"
          ) : previa.data ? (
            <>
              {num(previa.data.mencoes_sem_identificacao)} menções sem identificação
              {usarIa && (
                <>
                  {" "}
                  · {num(previa.data.consultas_ia)} consultas à IA (~{Math.max(1, Math.round(previa.data.segundos / 60))} min)
                </>
              )}
              {usarIa && !previa.data.briefing && <div className="mt-1 text-xs text-warn">O caso não tem briefing: não há alvos para extrair.</div>}
            </>
          ) : (
            previa.error && <Erro erro={previa.error} />
          )}
        </div>
      </div>
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn" onClick={onClose}>
          Cancelar
        </button>
        <button className="btn btn-primary" disabled={criar.isPending} onClick={() => criar.mutate()}>
          <Sparkles className="size-4" /> Iniciar
        </button>
      </div>
    </Modal>
  );
}
