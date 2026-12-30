// Hashes dos arquivos (SHA-256 e MD5): a prévia diz quantos faltam, quantos vêm do banco e o volume estimado em disco.
import { useQuery } from "@tanstack/react-query";
import { Hash } from "lucide-react";
import { useState } from "react";
import { previaDe } from "@/api/client";
import { Carregando, Erro, Modal } from "@/components/ui";
import { num, tamanho } from "@/lib/format";
import { useOperacao } from "./comum";

export function CalcularHashes({ fontes = [], onClose }: { fontes?: number[]; onClose: () => void }) {
  const [sha256, setSha256] = useState(true);
  const [md5, setMd5] = useState(true);
  const algoritmos = [...(sha256 ? (["sha256"] as const) : []), ...(md5 ? (["md5"] as const) : [])];
  const parametros = { fontes, algoritmos };

  // gcTime 0: a contagem muda a cada rodada, nunca mostrar a de uma abertura anterior
  const previa = useQuery({
    queryKey: ["previa", "calcular_hashes", fontes.join(","), algoritmos.join(",")],
    queryFn: () => previaDe("calcular_hashes", parametros),
    enabled: algoritmos.length > 0,
    gcTime: 0,
  });
  const operacao = useOperacao();
  const r = previa.data;

  return (
    <Modal titulo="Calcular hashes dos arquivos" onClose={onClose}>
      <p className="text-sm text-muted">
        Calcula os hashes individuais que faltam nas extrações e telemáticas (inclusive dentro de zips). Os arquivos originais não são alterados e{" "}
        <code>hash_ok</code> continua vazio quando não há referência da origem. Cancelar preserva o que já foi calculado.
      </p>
      <div className="mt-3 flex flex-wrap gap-4 text-sm">
        <label className="flex cursor-pointer items-center gap-2">
          <input type="checkbox" className="size-4 accent-[var(--accent)]" checked={sha256} onChange={(e) => setSha256(e.target.checked)} />
          <span>SHA-256</span>
        </label>
        <label className="flex cursor-pointer items-center gap-2">
          <input type="checkbox" className="size-4 accent-[var(--accent)]" checked={md5} onChange={(e) => setMd5(e.target.checked)} />
          <span>MD5</span>
        </label>
      </div>
      {algoritmos.length === 0 && <p className="mt-3 text-xs text-danger">Marque ao menos um algoritmo.</p>}
      {algoritmos.length > 0 && previa.isLoading && <Carregando texto="Contando os arquivos sem hash…" />}
      {previa.error && <Erro erro={previa.error} />}
      {r && algoritmos.length > 0 && (
        <div className="mt-3 rounded-lg bg-surface-2 p-3 text-sm" data-testid="previa-hashes">
          Pendentes: <b>{num(r.total)}</b>
          {sha256 && ` · sem SHA-256: ${num(r.sem_sha256)}`}
          {md5 && ` · sem MD5: ${num(r.sem_md5)}`}
          <div className="mt-1 text-xs text-muted">
            {r.propagaveis > 0 ? `${num(r.propagaveis)} preenchidos direto pelo banco (sem reler disco). ` : ""}
            Volume estimado a ler: {tamanho(r.bytes_estimados)}.
          </div>
        </div>
      )}
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn" onClick={onClose}>
          Cancelar
        </button>
        <button
          className="btn btn-primary"
          disabled={!algoritmos.length || !r?.total || operacao.isPending}
          onClick={() => operacao.mutate({ operacao: "calcular_hashes", parametros }, { onSuccess: onClose })}
        >
          <Hash className="size-4" /> {r?.total ? `Calcular ${num(r.total)}` : "Calcular"}
        </button>
      </div>
    </Modal>
  );
}
