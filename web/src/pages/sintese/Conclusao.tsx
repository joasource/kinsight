import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Save, Sparkles, Undo2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import type { Tarefa } from "@/api/types";
import { useToast } from "@/components/ui";
import { msgErro } from "./comum";

const FINAIS = ["concluida", "parcial", "falhou", "cancelada", "interrompida"];

/** Conclusão do relatório: escrita (ou rascunhada pela IA) e salva aqui; só o texto salvo vai para o Word. */
export function Conclusao({ marcadores, soMarcadores, onPendente }: { marcadores: string[]; soMarcadores: boolean; onPendente: (v: boolean) => void }) {
  const toast = useToast();
  const qc = useQueryClient();
  const caso = useQuery({ queryKey: ["caso-config"], queryFn: () => api.get<{ config: { conclusao?: string | null } }>("/caso") });
  const salvo = caso.data?.config.conclusao ?? "";
  const [editado, setEditado] = useState<string | null>(null);
  const [tarefaId, setTarefaId] = useState<number | null>(null);
  const [aviso, setAviso] = useState("");
  const texto = editado ?? salvo;
  const pendente = editado !== null && editado.trim() !== salvo.trim();
  useEffect(() => onPendente(pendente), [pendente, onPendente]);

  const rascunhar = useMutation({
    mutationFn: () => api.post<Tarefa>("/tarefas", { operacao: "rascunhar_conclusao", parametros: { marcadores, so_marcadores: soMarcadores } }),
    onSuccess: (t) => {
      setAviso("");
      setTarefaId(t.id);
    },
    onError: (e) => toast(msgErro(e), "erro"),
  });
  const tarefa = useQuery({
    queryKey: ["tarefa-conclusao", tarefaId],
    queryFn: () => api.get<Tarefa>(`/tarefas/${tarefaId}`),
    enabled: tarefaId !== null,
    refetchInterval: (q) => (q.state.data && FINAIS.includes(q.state.data.estado) ? false : 1500),
  });
  const t = tarefa.data;
  const rodando = rascunhar.isPending || (tarefaId !== null && !(t && FINAIS.includes(t.estado)));
  useEffect(() => {
    if (!t || t.id !== tarefaId || !FINAIS.includes(t.estado)) return;
    if (t.operacao === "rascunhar_conclusao" && t.estado === "concluida" && t.resultado) {
      const r = t.resultado;
      setEditado(r.texto);
      setAviso(
        `Rascunho de ${r.modelo}. Confira cada afirmação antes de salvar.` +
          (r.omitidos ? ` ${r.omitidos} linha(s) não couberam no modelo.` : "") +
          (r.refs_invalidas ? ` ${r.refs_invalidas} citação(ões) não conferida(s), marcadas no texto.` : ""),
      );
    } else {
      toast(t.erro || "O rascunho não foi concluído.", "erro");
    }
    setTarefaId(null);
  }, [t, tarefaId, toast]);

  const salvar = useMutation({
    mutationFn: () => api.put("/sintese/relatorios/conclusao", { conclusao: texto }),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["caso-config"] });
      setEditado(null);
      setAviso("");
      toast("Conclusão salva.");
    },
    onError: (e) => toast(msgErro(e), "erro"),
  });

  return (
    <div className="mt-4 text-sm">
      <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
        <label htmlFor="conclusao-relatorio">
          Conclusão <span className="text-faint">— vazia, o relatório sai com o espaço para escrever</span>
        </label>
        <button
          type="button"
          className="btn px-2 py-0.5 text-xs"
          disabled={rodando}
          title="Usa só o que vai para o relatório e já foi revisado, com o perfil de IA do caso"
          onClick={() => rascunhar.mutate()}
        >
          <Sparkles className="size-3" /> {rodando ? "Redigindo…" : "Rascunhar conclusão com IA"}
        </button>
      </div>
      <textarea
        id="conclusao-relatorio"
        className="input w-full"
        rows={6}
        maxLength={10000}
        value={texto}
        disabled={!caso.data || rodando}
        onChange={(e) => setEditado(e.target.value)}
      />
      {rodando && tarefaId !== null && (
        <div className="mt-1 text-xs text-muted">
          Não feche a janela.{" "}
          <Link to={`/tarefas/${tarefaId}`} className="underline">
            Ver a tarefa
          </Link>
        </div>
      )}
      {aviso && <div className="mt-1 text-xs text-warn">{aviso}</div>}
      {pendente && (
        <div className="mt-2 flex justify-end gap-2">
          <button
            type="button"
            className="btn px-2 py-0.5 text-xs"
            onClick={() => {
              setEditado(null);
              setAviso("");
            }}
          >
            <Undo2 className="size-3" /> Descartar
          </button>
          <button type="button" className="btn btn-primary px-2 py-0.5 text-xs" disabled={salvar.isPending} onClick={() => salvar.mutate()}>
            <Save className="size-3" /> Salvar conclusão
          </button>
        </div>
      )}
    </div>
  );
}
