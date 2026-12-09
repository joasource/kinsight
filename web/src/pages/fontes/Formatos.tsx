// Ler formato dos arquivos: caso importado antes de o formato ser guardado abre conversas grandes muito devagar.
import { useQuery } from "@tanstack/react-query";
import { FileSearch } from "lucide-react";
import { previaDe } from "@/api/client";
import { Carregando, Erro, Modal } from "@/components/ui";
import { num } from "@/lib/format";
import { useIniciar, useOperacoes } from "./janelas";

export function LerFormatos({ onClose }: { onClose: () => void }) {
  const op = useOperacoes().data?.find((o) => o.nome === "ler_formatos");
  // gcTime 0: a contagem muda a cada leitura, nunca mostrar a de uma abertura anterior
  const previa = useQuery({ queryKey: ["previa", "ler_formatos"], queryFn: () => previaDe("ler_formatos", {}), gcTime: 0 });
  const iniciar = useIniciar();
  const r = previa.data;
  return (
    <Modal titulo="Ler formato dos arquivos" onClose={onClose}>
      <p className="text-sm text-muted">{op?.descricao}</p>
      {previa.isLoading && <Carregando texto="Contando o que falta ler…" />}
      {previa.error && <Erro erro={previa.error} />}
      {r && (
        <div className="mt-3 rounded-lg bg-surface-2 p-3 text-sm" data-testid="previa-formatos">
          {r.total ? (
            <>
              <div>
                Por ler: <b>{num(r.total)}</b> arquivo(s) · anexos {num(r.anexos)} · áudios {num(r.audios)}
              </div>
              <div className="mt-1 text-xs text-muted">Inclui os que não abriram da última vez. Deixe acessíveis os discos onde estão os arquivos.</div>
            </>
          ) : (
            <div>Todos os formatos já foram lidos.</div>
          )}
        </div>
      )}
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn" onClick={onClose}>
          Cancelar
        </button>
        <button
          className="btn btn-primary"
          disabled={!r?.total || iniciar.isPending}
          onClick={() => iniciar.mutate({ operacao: "ler_formatos", parametros: {} })}
        >
          <FileSearch className="size-4" /> {r?.total ? `Ler ${num(r.total)} arquivo(s)` : "Ler"}
        </button>
      </div>
    </Modal>
  );
}
