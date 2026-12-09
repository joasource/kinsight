import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { Link } from "react-router-dom";
import { api, urlAnexo, urlArquivo, urlImagemAnexo } from "@/api/client";
import type { OcorrenciasRepetido } from "@/api/types";
import { MenuMarcadores } from "@/components/AcoesLote";
import { Carregando, Erro } from "@/components/ui";
import { dataHora } from "@/lib/format";
import { Etiquetas } from "./Etiquetas";
import { Miniatura } from "./Miniatura";
import { PADROES } from "./padroes";

/** Painel de um conteúdo: pré-visualização, motivo de cada etiqueta e a linha do tempo dos envios. */
export function Detalhe({ sha, onItem }: { sha: string; onItem: (id: number) => void }) {
  const { data, error } = useQuery({ queryKey: ["espelhos", "um", sha], queryFn: () => api.get<OcorrenciasRepetido>(`/stats/espelhos/${sha}`) });
  if (error) return <Erro erro={error} />;
  if (!data) return <Carregando />;
  const g = data.grupo;
  const a = g.anexo;
  return (
    <aside className="card min-w-0 space-y-3 p-4 text-sm" aria-label="Detalhes do conteúdo">
      {a?.tipo === "imagem" || a?.tipo === "figurinha" ? (
        <img src={urlImagemAnexo({ id: a.id, nome: g.nome, mime: a.mime })} alt={g.nome} className="max-h-64 w-full rounded-md bg-surface-3 object-contain" />
      ) : g.tipo === "audio" ? (
        <audio controls preload="none" src={a ? urlAnexo(a.id) : urlArquivo(g.item_id)} className="w-full" />
      ) : (
        <div className="flex justify-center">
          <Miniatura g={g} />
        </div>
      )}
      <div>
        <h2 className="font-semibold break-all">{g.nome}</h2>
        {g.trecho && <p className="text-muted">{g.trecho}</p>}
      </div>
      {g.padroes.length > 0 && <Etiquetas padroes={g.padroes} />}
      {g.padroes.length > 0 && (
        <ul className="space-y-1 text-xs text-muted">
          {g.padroes.map((p) => (
            <li key={p.id}>
              <b className={clsx(PADROES[p.id].cor)}>{PADROES[p.id].rotulo}:</b> {p.motivo}
            </li>
          ))}
        </ul>
      )}
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5 text-xs">
        <dt className="text-muted">SHA-256</dt>
        <dd className="font-mono break-all">{g.sha256}</dd>
        <dt className="text-muted">Contas</dt>
        <dd>{g.contas.join(", ") || "—"}</dd>
        <dt className="text-muted">Remetentes</dt>
        <dd>{g.remetentes.join(", ") || "não identificado"}</dd>
        <dt className="text-muted">Conversas</dt>
        <dd>{g.nomes_conversas.join(", ") || "—"}</dd>
      </dl>
      <div className="flex flex-wrap gap-2">
        <Link className="btn px-2 py-1 text-xs" to={`/explorar?sha256=${g.sha256}`}>
          Abrir no Explorador
        </Link>
        <MenuMarcadores ids={g.ids} dica="Marcar todas as ocorrências" />
      </div>
      <h3 className="label">Propagação</h3>
      <ol>
        {data.linha.map((e, i) => (
          <li key={e.registros[0].item_id} className={clsx("border-l-2 pb-3 pl-3", i === 0 && e.horario_da_mensagem ? "border-accent" : "border-border")}>
            <div className="font-mono text-xs">
              {!e.horario_da_mensagem && <span className="text-muted">sem prova de envio · data do arquivo: </span>}
              {dataHora(e.quando)}
              {i === 0 && e.quando && e.horario_da_mensagem && <span className="text-accent"> · primeira no caso</span>}
            </div>
            <div>
              <b>{e.remetente ?? "não identificado"}</b> {e.horario_da_mensagem ? "→" : "·"} {e.conversa ?? "sem conversa"}
            </div>
            {e.registros.map((r) => (
              <div key={r.item_id} className="text-xs text-muted">
                {[r.conta, r.direcao].filter(Boolean).join(" · ")} ·{" "}
                <button className="text-accent hover:underline" onClick={() => onItem(r.item_id)}>
                  abrir item #{r.item_id}
                </button>
              </div>
            ))}
          </li>
        ))}
      </ol>
    </aside>
  );
}
