// Transcrições feitas pelo IPED (base transcriptions.db), na etapa de transcrição da Central. Operação de administrador.
import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, previaDe } from "@/api/client";
import type { PreviaTranscricoes, Tarefa } from "@/api/types";
import { CampoCaminho } from "@/components/Caminho";
import { Erro, Modal, useToast } from "@/components/ui";
import { num } from "@/lib/format";

function PreviaBaseIped({ r }: { r: PreviaTranscricoes }) {
  const linhas: [string, number, string?][] = [
    ["Áudios do caso", r.audios],
    ["Têm transcrição na base (MD5)", r.casam],
    ["Serão gravadas", r.gravadas, "text-ok"],
    ["Já iguais", r.iguais],
    ["Mantidas (já têm outro texto do IPED)", r.mantidas, "text-warn"],
    ["Com versão escolhida pelo analista (texto do IPED só guardado)", r.guardadas],
    ["Sem MD5 gravado (calculado ao importar; a contagem exata sai na importação)", r.md5_a_calcular, "text-warn"],
    ["Sem arquivo na fonte", r.sem_arquivo],
    ["Com arquivo, fora da base", r.sem_transcricao],
  ];
  const pct = r.amostra > 0 ? Math.round((r.amostra_casam / r.amostra) * 100) : 0;
  return (
    <div className="space-y-1">
      <div className="text-xs text-muted">Base do IPED: {num(r.na_base)} transcrições</div>
      {linhas
        .filter(([, n], i) => i < 3 || n > 0)
        .map(([rotulo, n, cor]) => (
          <div key={rotulo} className="flex justify-between gap-3">
            <span className="text-muted">{rotulo}</span>
            <span className={`tabular-nums ${cor ?? ""}`}>{num(n)}</span>
          </div>
        ))}
      {r.amostra > 0 && (
        <div className={`font-medium ${pct >= 50 ? "text-ok" : "text-warn"}`}>
          Amostra: MD5 de {num(r.amostra)} áudios calculado agora — {num(r.amostra_casam)} casam ({num(pct)}%)
        </div>
      )}
      {r.por_fonte.length > 1 && (
        <ul className="border-t border-border pt-1 text-xs text-muted">
          {r.por_fonte.map((f) => (
            <li key={f.fonte_id}>
              {f.rotulo ?? `Fonte #${f.fonte_id}`}: {num(f.casam)} de {num(f.audios)} casam
              {f.md5_a_calcular > 0 && <> · {num(f.md5_a_calcular)} sem MD5</>}
              {f.amostra > 0 && (
                <>
                  {" "}
                  · amostra: {num(f.amostra_casam)}/{num(f.amostra)} casam
                </>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function BaseIped({ onClose }: { onClose: () => void }) {
  const [base, setBase] = useState("");
  const [sobrescrever, setSobrescrever] = useState(false);
  const nav = useNavigate();
  const toast = useToast();
  const parametros = { base, sobrescrever };
  const previa = useQuery({
    queryKey: ["previa-transcricoes-iped", parametros],
    queryFn: () => previaDe("importar_transcricoes", parametros),
    enabled: base.toLowerCase().endsWith(".db"),
    retry: false,
  });
  const r = previa.data;
  const importar = useMutation({
    mutationFn: () => api.post<Tarefa>("/tarefas", { operacao: "importar_transcricoes", parametros }),
    onSuccess: (t) => nav(`/tarefas/${t.id}`),
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  return (
    <Modal titulo="Transcrições do IPED" onClose={onClose} largura="max-w-2xl">
      <p className="text-sm text-muted">
        Lê a base transcriptions.db do IPED (sem alterá-la) e grava a transcrição nos áudios de todas as fontes do caso, pelo MD5. Entra como versão do IPED e
        não troca a que você adotou (Whisper, manual).
      </p>
      <div className="mt-4">
        <div className="mb-1.5 text-sm font-medium">Base do IPED (transcriptions.db)</div>
        <div data-testid="campo-base-iped">
          <CampoCaminho modo="arquivo" extensoes={[".db"]} valor={base} onChange={setBase} />
        </div>
        <label className="mt-2 flex cursor-pointer items-center gap-2 text-xs text-muted">
          <input type="checkbox" className="size-4 accent-[var(--accent)]" checked={sobrescrever} onChange={(e) => setSobrescrever(e.target.checked)} />
          Trocar transcrições do IPED já gravadas que forem diferentes
        </label>
      </div>
      <div className="mt-3 rounded-lg bg-surface-2 p-3 text-sm" data-testid="previa-base-iped">
        {previa.error ? (
          <Erro erro={previa.error} />
        ) : previa.isFetching ? (
          "Conferindo a base do IPED…"
        ) : r ? (
          <PreviaBaseIped r={r} />
        ) : (
          "Escolha o arquivo transcriptions.db."
        )}
      </div>
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn" onClick={onClose}>
          Cancelar
        </button>
        <button className="btn btn-primary" disabled={!r || importar.isPending} onClick={() => importar.mutate()}>
          Importar
        </button>
      </div>
    </Modal>
  );
}
