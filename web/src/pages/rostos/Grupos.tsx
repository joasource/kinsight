import clsx from "clsx";
import { ScanFace } from "lucide-react";
import { useState } from "react";
import { urlRosto } from "@/api/client";
import { type GrupoOpcao } from "@/components/Rostos";
import { Segmentado } from "@/components/ui";
import { VoltarCelular } from "@/lib/celular";
import { num } from "@/lib/format";
import { Aviso, type Lista, TIPO_SUG, nomeGrupo } from "./comum";
import { Detalhe } from "./Detalhe";

// ─── Aba Grupos ──────────────────────────────────────────────────────────────

export function Grupos({
  lista,
  sel,
  setSel,
  onBuscarGrupo,
  onBuscarRosto,
}: {
  lista: Lista;
  sel: number | null;
  setSel: (id: number | null) => void;
  onBuscarGrupo: (id: number) => void;
  onBuscarRosto: (id: number) => void;
}) {
  const [filtro, setFiltro] = useState<"todos" | "sugestao" | "confirmados">("todos");
  const itens = lista.itens.filter((g) =>
    filtro === "todos" ? true : filtro === "confirmados" ? g.estado === "confirmada" : g.sugestoes.some((s) => s.estado === "sugerida"),
  );
  const atual = sel ?? itens[0]?.id ?? null;
  const opcoes: GrupoOpcao[] = lista.itens.map((g) => ({ id: g.id, rotulo: g.rotulo, entidade: g.entidade, estado: g.estado }));
  return (
    <div className="k-md flex min-h-0 flex-1" data-detalhe={sel != null}>
      <div className="k-md-lista flex w-96 shrink-0 flex-col border-r border-border">
        <div className="space-y-2 border-b border-border p-3 text-xs text-muted">
          <div>
            {num(lista.grupos)} grupos · {num(lista.confirmados)} identificados · {num(lista.com_grupo)} rostos em grupo ·{" "}
            <span className={clsx(lista.sugestoes && "text-warn")}>{num(lista.sugestoes)} sugestões</span>
          </div>
          <Segmentado
            valor={filtro}
            onChange={setFiltro}
            opcoes={[
              { valor: "todos", rotulo: "Todos" },
              { valor: "sugestao", rotulo: "Com sugestão" },
              { valor: "confirmados", rotulo: "Identificados" },
            ]}
          />
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto">
          {itens.map((g) => {
            const sug = g.sugestoes.find((x) => x.estado === "sugerida");
            return (
              <button
                key={g.id}
                onClick={() => setSel(g.id)}
                className={clsx(
                  "flex w-full items-center gap-3 border-b border-border px-3 py-2 text-left hover:bg-surface-2",
                  atual === g.id && "bg-accent-soft/40",
                )}
              >
                {g.capa_id != null ? (
                  <img src={urlRosto(g.capa_id)} alt="" className="size-11 shrink-0 rounded-lg object-cover" loading="lazy" />
                ) : (
                  <ScanFace className="size-11 shrink-0 p-2 text-faint" />
                )}
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className={clsx("truncate text-sm font-medium", g.estado === "confirmada" && "text-ok")}>{nomeGrupo(g)}</span>
                    <span className="shrink-0 text-xs text-muted">{num(g.n_arquivos)}</span>
                  </div>
                  <div className="truncate text-xs text-muted">
                    {g.estado === "confirmada"
                      ? g.rotulo
                      : sug
                        ? `${TIPO_SUG[sug.tipo].rotulo}: ${sug.entidade ?? sug.nome ?? sug.nome_sugerido ?? sug.telefone_fmt ?? "?"}`
                        : `${num(g.n_rostos)} rostos`}
                    {" · "}
                    {num(g.n_conversas)} conversas
                  </div>
                </div>
              </button>
            );
          })}
          {!itens.length && <div className="p-4 text-sm text-faint">Nenhum grupo neste filtro.</div>}
        </div>
      </div>
      <div className="k-md-detalhe min-w-0 flex-1 overflow-y-auto">
        <div className="k-voltar-faixa hidden">
          <VoltarCelular rotulo="Rostos" onClick={() => setSel(null)} />
        </div>
        <div className="mx-6 mt-4">
          <Aviso texto={lista.aviso} />
        </div>
        {atual != null && <Detalhe key={atual} id={atual} grupos={opcoes} onBuscarGrupo={onBuscarGrupo} onBuscarRosto={onBuscarRosto} />}
      </div>
    </div>
  );
}
