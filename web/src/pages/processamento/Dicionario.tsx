// Tentar por dicionário: testa as listas de palavras configuradas (config.yaml: dicionarios) nos arquivos
// protegidos do caso ainda sem senha conhecida. Sem hashcat/GPU: mais lento que uma quebra acelerada, mas cada
// tentativa abre o arquivo de verdade.
import { useState } from "react";
import { ListChecks } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { previaDe } from "@/api/client";
import { Carregando, Erro, Modal } from "@/components/ui";
import { num } from "@/lib/format";
import { useOperacao } from "./comum";

export function TentarDicionario({ onClose }: { onClose: () => void }) {
  const [minutos, setMinutos] = useState(10);
  const [listas, setListas] = useState<string[] | null>(null); // null: usar as padrão do config.yaml
  const previa = useQuery({
    queryKey: ["previa", "achar_senha", "caso"],
    queryFn: () => previaDe("achar_senha", {}),
    gcTime: 0,
  });
  const operacao = useOperacao();
  const r = previa.data;
  const escolhidas = listas ?? r?.listas_disponiveis ?? [];

  function alternar(nome: string) {
    setListas(escolhidas.includes(nome) ? escolhidas.filter((n) => n !== nome) : [...escolhidas, nome]);
  }

  return (
    <Modal titulo="Tentar por dicionário" onClose={onClose}>
      <p className="text-sm text-muted">
        Testa as palavras das listas escolhidas, uma por uma, em cada arquivo protegido do caso ainda sem senha conhecida, até um prazo por arquivo. Sem
        hashcat/GPU: mais lento, mas cada tentativa abre o arquivo de verdade — nunca deixa de achar uma senha que está na lista.
      </p>
      {previa.isLoading && <Carregando texto="Contando os arquivos protegidos…" />}
      {previa.error && <Erro erro={previa.error} />}
      {r && !r.pasta_configurada && (
        <div className="mt-3 rounded-lg bg-warning/10 p-3 text-sm text-warning">
          Nenhuma pasta de dicionários configurada (config.yaml: <code>dicionarios.pasta</code>).
        </div>
      )}
      {r && r.pasta_configurada && (
        <div className="mt-3 rounded-lg bg-surface-2 p-3 text-sm" data-testid="previa-dicionario">
          {r.protegidos ? (
            <>
              <b>{num(r.protegidos)}</b> arquivo(s) protegido(s) por senha, ainda sem senha conhecida
            </>
          ) : (
            "Nenhum arquivo do caso está protegido por senha sem uma já conhecida."
          )}
          {r.listas_disponiveis.length === 0 && <p className="mt-1 text-warning">Nenhuma lista padrão foi encontrada na pasta configurada.</p>}
        </div>
      )}
      {r && r.listas_disponiveis.length > 0 && (
        <fieldset className="mt-3 flex flex-col gap-1 text-sm">
          <legend className="mb-1 text-muted">Listas de palavras</legend>
          {r.listas_disponiveis.map((nome) => (
            <label key={nome} className="flex items-center gap-2">
              <input type="checkbox" checked={escolhidas.includes(nome)} onChange={() => alternar(nome)} />
              {nome}
            </label>
          ))}
        </fieldset>
      )}
      <label className="mt-3 flex items-center gap-2 text-sm">
        Prazo por arquivo (minutos)
        <input
          type="number"
          className="input w-20"
          min={1}
          max={1440}
          value={minutos}
          onChange={(e) => setMinutos(Math.max(1, Math.min(1440, Number(e.target.value) || 1)))}
        />
      </label>
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn" onClick={onClose}>
          Cancelar
        </button>
        <button
          className="btn btn-primary"
          disabled={!r?.protegidos || !escolhidas.length || operacao.isPending}
          onClick={() => operacao.mutate({ operacao: "achar_senha", parametros: { listas: escolhidas, minutos } }, { onSuccess: onClose })}
        >
          <ListChecks className="size-4" /> Tentar
        </button>
      </div>
    </Modal>
  );
}
