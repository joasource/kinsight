import clsx from "clsx";
import type { GrupoRepetido } from "@/api/types";
import { ChipsMarcadores } from "@/components/Marcadores";
import { RelBadge } from "@/components/ui";
import { data, dataHora, dur, num, RELEVANCIA } from "@/lib/format";
import { Etiquetas } from "./Etiquetas";
import { Miniatura } from "./Miniatura";

const TIPO: Record<string, string> = { audio: "Áudio", imagem: "Imagem", video: "Vídeo", documento: "Documento", figurinha: "Figurinha" };

const tamanho = (b: number | null) =>
  b == null ? null : b >= 1048576 ? `${(b / 1048576).toFixed(1).replace(".", ",")} MB` : `${num(Math.max(1, Math.round(b / 1024)))} KB`;

export function Tabela({ grupos, selecionado, onSelecionar }: { grupos: GrupoRepetido[]; selecionado: string | null; onSelecionar: (sha: string) => void }) {
  return (
    <div className="card overflow-x-auto">
      <table className="w-full min-w-[36rem] text-sm">
        <thead className="bg-surface-2/60 text-left">
          <tr className="[&>th]:label [&>th]:px-2 [&>th]:py-2.5">
            <th>Conteúdo</th>
            <th>Padrões</th>
            <th>Origem (1ª vez)</th>
            <th>Alcance</th>
            <th>IA / marcadores</th>
          </tr>
        </thead>
        <tbody>
          {grupos.map((g) => (
            <tr
              key={g.sha256}
              tabIndex={0}
              aria-selected={g.sha256 === selecionado}
              onClick={() => onSelecionar(g.sha256)}
              onKeyDown={(e) => e.key === "Enter" && e.target === e.currentTarget && onSelecionar(g.sha256)}
              className={clsx(
                "cursor-pointer border-t border-border/60 [&>td]:px-2 [&>td]:py-2",
                g.sha256 === selecionado ? "bg-surface-3" : "hover:bg-surface-2/40",
              )}
            >
              <td>
                <div className="flex items-center gap-2.5">
                  <Miniatura g={g} />
                  <div className="w-44 min-w-0">
                    <div className="truncate font-medium" title={g.nome}>
                      {g.nome}
                    </div>
                    <div className="truncate text-xs text-muted">
                      {[TIPO[g.tipo] ?? g.tipo, g.duracao != null && dur(g.duracao), tamanho(g.tamanho)].filter(Boolean).join(" · ")}
                    </div>
                    {g.trecho && <div className="truncate text-xs text-faint">{g.trecho}</div>}
                  </div>
                </div>
              </td>
              <td>
                <Etiquetas padroes={g.padroes} />
              </td>
              <td className="text-xs">
                <div>{g.envios === 0 ? "sem envio identificado" : (g.origem_remetente ?? "não identificado")}</div>
                <div className="text-muted">{g.origem_conta}</div>
                <div className="font-mono whitespace-nowrap" title={dataHora(g.primeiro)}>
                  {data(g.primeiro)}
                </div>
              </td>
              <td className="font-mono text-xs whitespace-nowrap">
                {g.envios > 0 && (
                  <div>
                    {num(g.envios)} {g.envios === 1 ? "envio" : "envios"}
                  </div>
                )}
                {g.sem_horario > 0 && <div>{num(g.sem_horario)} sem envio</div>}
                <div className="text-muted">
                  {num(g.conversas)} conv. · {num(g.n_contas)} {g.n_contas === 1 ? "conta" : "contas"}
                </div>
                {g.ultimo && (
                  <div className="text-muted" title={dataHora(g.ultimo)}>
                    até {data(g.ultimo)}
                  </div>
                )}
              </td>
              <td className="space-y-1 text-xs">
                <div className="flex flex-wrap gap-1">
                  <RelBadge n={g.relevancia} />
                  {g.relevancia_ia != null && <span className="text-muted">IA: {RELEVANCIA[g.relevancia_ia]}</span>}
                </div>
                <div className="flex flex-wrap gap-1">
                  <ChipsMarcadores nomes={g.marcadores} />
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
