import clsx from "clsx";
import { useQuery } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import type { Execucao } from "@/api/types";
import { BotaoAdmin, ConfirmarAcao, useAcaoAdmin } from "@/components/AdminAcoes";
import { dataHora, dicaUtc } from "@/lib/format";

export function SistemaTab() {
  const { data } = useQuery({ queryKey: ["execucoes"], queryFn: () => api.get<Execucao[]>("/execucoes") });
  const [apagar, setApagar] = useState<Execucao | null>(null);
  const executar = useAcaoAdmin();
  return (
    <div className="space-y-4">
      <div className="text-sm text-muted">
        Registro permanente, gravado no banco do caso, de cada operação executada (pela interface ou pela linha de comando), com parâmetros, resultado e versão
        do kinsight. Para acompanhar tarefas em andamento, use{" "}
        <Link to="/tarefas" className="text-accent hover:underline">
          Tarefas
        </Link>
        .
      </div>
      <div className="space-y-2">
        {data?.map((e) => (
          <details key={e.id} className="card p-3">
            <summary className="flex cursor-pointer flex-wrap items-center gap-2 text-sm">
              <span className="chip">{e.tipo}</span>
              <span className={clsx("chip", e.estado === "concluida" ? "text-ok" : e.estado ? "text-danger" : "")}>{e.estado ?? "—"}</span>
              <span className="font-mono text-xs text-muted" title={dicaUtc(e.iniciado_em)}>
                {dataHora(e.iniciado_em, true)}
              </span>
              <span className="text-xs text-muted">
                {e.usuario ?? ""} {e.origem ? `(${e.origem})` : ""}
              </span>
              {e.versao && <span className="ml-auto font-mono text-[0.6875rem] text-faint">v{e.versao}</span>}
              <BotaoAdmin perigo titulo="Apagar este registro de execução" className={e.versao ? "" : "ml-auto"} onClick={() => setApagar(e)}>
                <Trash2 className="size-3.5" />
              </BotaoAdmin>
            </summary>
            <pre className="mt-2 overflow-x-auto rounded-lg bg-surface-2 p-3 font-mono text-[0.6875rem] text-muted">
              {JSON.stringify({ parametros: JSON.parse(e.parametros || "{}"), resultado: JSON.parse(e.resultado || "{}") }, null, 2)}
            </pre>
          </details>
        ))}
      </div>
      {apagar && (
        <ConfirmarAcao
          titulo={`Apagar o registro da execução #${apagar.id}`}
          texto={
            <>
              Remove “{apagar.tipo}” de {dataHora(apagar.iniciado_em, true)} do registro de execuções (e da seção de custódia dos próximos relatórios). Os dados
              que a operação gerou não mudam. Pode ser desfeito em Operações.
            </>
          }
          botao="Apagar registro"
          perigo
          onClose={() => setApagar(null)}
          onConfirmar={async (o) => {
            await executar(
              (forcar) => api.post("/admin/dados/execucoes/apagar", { ...o, forcar, chaves: [{ id: apagar.id }] }),
              "Registro de execução apagado.",
            );
          }}
        />
      )}
    </div>
  );
}
