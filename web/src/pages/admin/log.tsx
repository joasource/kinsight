import clsx from "clsx";
import { useQuery } from "@tanstack/react-query";
import { Download, RefreshCw } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import type { EntradaLog, LogInstancia } from "@/api/types";
import { Carregando, Segmentado } from "@/components/ui";

const NIVEL_LOG: Record<EntradaLog["nivel"], { rotulo: string; classe: string }> = {
  DEBUG: { rotulo: "detalhe", classe: "text-faint" },
  INFO: { rotulo: "info", classe: "text-muted" },
  WARNING: { rotulo: "aviso", classe: "text-warn" },
  ERROR: { rotulo: "erro", classe: "text-danger" },
  CRITICAL: { rotulo: "crítico", classe: "text-danger font-semibold" },
};

export function LogTab() {
  const [nivel, setNivel] = useState<"INFO" | "WARNING" | "ERROR">("WARNING");
  const [busca, setBusca] = useState("");
  const { data, isLoading, isFetching, refetch } = useQuery({
    queryKey: ["log-instancia", nivel],
    queryFn: () => api.get<LogInstancia>("/admin/log", { nivel, linhas: 1000 }),
  });
  const termo = busca.trim().toLowerCase();
  const entradas = (data?.entradas ?? []).filter((e) => !termo || `${e.origem} ${e.mensagem}`.toLowerCase().includes(termo)).reverse();
  return (
    <div className="space-y-3">
      <div className="text-sm text-muted">
        Registro técnico do servidor e das tarefas: erros internos, falhas por item, início e fim de cada tarefa. Não contém conteúdo do caso (mensagens,
        transcrições, respostas da IA): só ids, tipos de erro e rotas. A mensagem completa de cada falha continua na tarefa, em{" "}
        <Link to="/tarefas" className="text-accent hover:underline">
          Tarefas
        </Link>
        .
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Segmentado
          valor={nivel}
          onChange={setNivel}
          opcoes={[
            { valor: "ERROR", rotulo: "Só erros" },
            { valor: "WARNING", rotulo: "Erros e avisos" },
            { valor: "INFO", rotulo: "Tudo" },
          ]}
        />
        <input className="input w-56" placeholder="Filtrar (ex.: Tarefa #12, anexo 340)" value={busca} onChange={(e) => setBusca(e.target.value)} />
        <div className="flex-1" />
        {data && (
          <span className="font-mono text-[0.6875rem] text-faint" title={data.arquivo}>
            {(data.tamanho / 1024).toFixed(0)} KB
          </span>
        )}
        <button type="button" className="btn" onClick={() => refetch()} disabled={isFetching}>
          <RefreshCw className={clsx("size-3.5", isFetching && "animate-spin")} /> Atualizar
        </button>
        <a className="btn" href="/api/admin/log/arquivo.zip">
          <Download className="size-3.5" /> Baixar log
        </a>
      </div>
      {isLoading ? (
        <Carregando />
      ) : !entradas.length ? (
        <div className="card p-6 text-center text-sm text-muted">
          {data?.entradas.length ? "Nenhuma entrada com esse filtro." : nivel === "INFO" ? "O log ainda está vazio." : "Nenhum erro ou aviso registrado."}
        </div>
      ) : (
        <div className="card divide-y divide-border/60 overflow-hidden">
          {entradas.map((e, i) => {
            const [primeira, ...resto] = e.mensagem.split("\n");
            const n = NIVEL_LOG[e.nivel];
            const linha = (
              <>
                <span className="whitespace-nowrap font-mono text-[0.6875rem] text-faint">{e.ts.replace(",", ".").slice(0, 19)}</span>
                <span className={clsx("w-12 shrink-0 text-xs", n.classe)}>{n.rotulo}</span>
                <span className="min-w-0 flex-1 break-words text-sm">{primeira}</span>
                <span className="hidden font-mono text-[0.6875rem] text-faint md:inline">{e.origem.replace(/^kinsight\./, "")}</span>
              </>
            );
            return resto.length ? (
              <details key={i} className="px-4 py-2">
                <summary className="flex cursor-pointer flex-wrap items-baseline gap-x-3 gap-y-1">{linha}</summary>
                <pre className="mt-2 overflow-x-auto rounded-lg bg-surface-2 p-3 font-mono text-[0.6875rem] text-muted">{resto.join("\n")}</pre>
              </details>
            ) : (
              <div key={i} className="flex flex-wrap items-baseline gap-x-3 gap-y-1 px-4 py-2">
                {linha}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
