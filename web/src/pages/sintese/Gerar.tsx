import { useMutation, useQuery } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { api, previaDe } from "@/api/client";
import type { Tarefa } from "@/api/types";
import { Erro, Modal, useToast } from "@/components/ui";
import { num } from "@/lib/format";
import { msgErro } from "./comum";

// ─── Gerar síntese ───────────────────────────────────────────────────────────

export function Gerar({ onClose, conversa }: { onClose: () => void; conversa?: number }) {
  const nav = useNavigate();
  const toast = useToast();
  const [fatos, setFatos] = useState(true);
  const [dossies, setDossies] = useState(true);
  const [temas, setTemas] = useState(!conversa);
  const [minRel, setMinRel] = useState(2);
  const [refazer, setRefazer] = useState(false);
  const params = { fatos, dossies, temas, min_relevancia: minRel, refazer, conversas: conversa ? [conversa] : [] };
  const previa = useQuery({
    queryKey: ["previa-sintese", params],
    queryFn: () => previaDe("sintese", params),
  });
  const criar = useMutation({
    mutationFn: () => api.post<Tarefa>("/tarefas", { operacao: "sintese", parametros: params }),
    onSuccess: (t) => nav(`/tarefas/${t.id}`),
    onError: (e) => toast(msgErro(e), "erro"),
  });
  const caixa = (v: boolean, set: (b: boolean) => void, rotulo: ReactNode) => (
    <label className="flex items-start gap-2 text-sm">
      <input type="checkbox" className="mt-0.5 accent-[var(--accent)]" checked={v} onChange={(e) => set(e.target.checked)} />
      <span>{rotulo}</span>
    </label>
  );
  return (
    <Modal titulo={conversa ? "Síntese desta conversa" : "Gerar a síntese do caso"} onClose={onClose}>
      <p className="text-sm text-muted">
        Parte do resultado da triagem por IA. Os fios abertos são consolidados sempre (sem IA). Tudo o que a IA produz entra como <b>sugestão</b>, com os áudios
        que sustentam cada afirmação; referências a áudios que não existem são descartadas.
      </p>
      <div className="mt-4 space-y-2.5">
        {caixa(
          fatos,
          setFatos,
          <>
            Fatos <span className="text-faint">— transações, bens, vínculos e eventos, com citação conferida</span>
          </>,
        )}
        {caixa(
          dossies,
          setDossies,
          <>
            Dossiês <span className="text-faint">— síntese, pessoas, cronologia e pontos de atenção de cada conversa</span>
          </>,
        )}
        {!conversa &&
          caixa(
            temas,
            setTemas,
            <>
              Temas <span className="text-faint">— agrupa os áudios relevantes por assunto (usa o índice da busca semântica)</span>
            </>,
          )}
        <label className="flex items-center gap-2 text-sm">
          Considerar áudios com relevância a partir de
          <select className="input w-auto py-1" value={minRel} onChange={(e) => setMinRel(Number(e.target.value))}>
            <option value={1}>1 (contexto)</option>
            <option value={2}>2 (relevante)</option>
            <option value={3}>3 (muito relevante)</option>
          </select>
        </label>
        {(fatos || dossies) && caixa(refazer, setRefazer, <>Refazer: chamar a IA de novo mesmo onde o material não mudou (substitui o anterior)</>)}
        <div className="rounded-lg bg-surface-2 p-3 text-sm">
          {previa.isLoading ? (
            "Calculando…"
          ) : previa.data ? (
            <>
              {num(previa.data.conversas)} conversas · {num(previa.data.audios_relevantes)} áudios relevantes
              <div className="mt-1 text-xs text-muted">
                {fatos && <>{num(previa.data.chamadas_fatos)} chamadas para fatos · </>}
                {dossies && <>{num(previa.data.chamadas_dossie)} para dossiês · </>}
                {temas && <>{num(previa.data.temas_previstos ?? 0)} temas · </>}~{Math.max(1, Math.round(previa.data.segundos / 60))} min no máximo (o que já
                foi respondido é reaproveitado)
              </div>
              {temas && previa.data.audios_indexados === 0 && (
                <div className="mt-1 text-xs text-warn">Nenhum áudio relevante no índice da busca semântica: rode a indexação antes para formar temas.</div>
              )}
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
        <button className="btn btn-primary" disabled={criar.isPending || !previa.data} onClick={() => criar.mutate()}>
          <Sparkles className="size-4" /> Iniciar
        </button>
      </div>
    </Modal>
  );
}
