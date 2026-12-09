import clsx from "clsx";
import { ExternalLink, Filter, Link2 } from "lucide-react";
import { Link } from "react-router-dom";
import type { ConversaCompartilhada } from "@/api/types";
import { nomeConta, nomeConversa, num } from "@/lib/format";

const RELACOES: Record<ConversaCompartilhada["relacao"], { titulo: string; texto: string }> = {
  exportacao: {
    titulo: "Cópia exportada",
    texto: "Conversa exportada pelo WhatsApp (arquivo .zip) com os mesmos áudios: é cópia, não outra conversa.",
  },
  espelho: {
    titulo: "Mesma conversa no outro aparelho",
    texto: "O mesmo diálogo aparece também no backup da outra conta apreendida.",
  },
  encaminhamento: {
    titulo: "Mesmo áudio em conversa com outra pessoa",
    texto: "O arquivo passou pelas duas conversas (provável encaminhamento). Não indica contato direto entre os interlocutores.",
  },
};

export function Repetidos({
  conversa,
  grupos,
  filtro,
  repetidos,
  onFiltro,
}: {
  conversa: number;
  grupos: ConversaCompartilhada[];
  filtro: "todos" | number | null;
  repetidos: number;
  onFiltro: (f: "todos" | number) => void;
}) {
  return (
    <div className="card mt-3 space-y-3 p-3">
      <div className="flex items-center gap-2">
        <Link2 className="size-4 text-accent-2" />
        <div className="flex-1 text-sm font-medium">Áudios repetidos em outras conversas</div>
        <button className={clsx("btn px-2 py-1 text-xs", filtro === "todos" && "border-accent-2 text-accent-2")} onClick={() => onFiltro("todos")}>
          <Filter className="size-3.5" /> Só os {num(repetidos)} repetidos
        </button>
      </div>
      {(Object.keys(RELACOES) as ConversaCompartilhada["relacao"][]).map((rel) => {
        const lista = grupos.filter((g) => g.relacao === rel);
        if (!lista.length) return null;
        return (
          <div key={rel}>
            <div className="label">{RELACOES[rel].titulo}</div>
            <p className="mb-1 text-[0.6875rem] text-faint">{RELACOES[rel].texto}</p>
            <div className="space-y-0.5">
              {lista.map((g) => (
                <div
                  key={g.id}
                  className={clsx("flex items-center gap-2 rounded-lg px-2 py-1 text-sm", filtro === g.id ? "bg-accent-2/15" : "hover:bg-surface-2")}
                >
                  <button
                    className="flex min-w-0 flex-1 items-center gap-2 text-left"
                    onClick={() => onFiltro(g.id)}
                    title="Mostrar só os áudios compartilhados com esta conversa"
                  >
                    <span className="truncate">{nomeConversa(g)}</span>
                    <span className="shrink-0 text-xs text-faint">conta {nomeConta(g)}</span>
                    {g.via_exportacao && (
                      <span
                        className="chip shrink-0 py-0 text-[0.625rem]"
                        title="Um dos lados é uma conversa exportada; a relação foi avaliada pela conversa de que ela é cópia."
                      >
                        via exportação
                      </span>
                    )}
                  </button>
                  <span className="shrink-0 font-mono text-xs text-muted">
                    {num(g.n)} {g.n === 1 ? "áudio" : "áudios"}
                  </span>
                  <Link
                    to={`/conversas/${g.id}?rep=${conversa}`}
                    className="btn btn-ghost p-1"
                    title="Abrir a outra conversa, já filtrada pelos áudios em comum"
                  >
                    <ExternalLink className="size-3.5" />
                  </Link>
                </div>
              ))}
            </div>
          </div>
        );
      })}
    </div>
  );
}
