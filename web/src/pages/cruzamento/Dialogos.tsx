// Conversas entre os aparelhos, grupos em comum e as contas diferentes de um mesmo aparelho.
import { ArrowLeftRight, ChevronRight, MessagesSquare } from "lucide-react";
import { Link } from "react-router-dom";
import type { Dialogo } from "@/api/types";
import { data, num } from "@/lib/format";
import { emPacote } from "@/lib/pacote";
import { type Fontes, nomeDialogo, nomeF } from "./comum";
import type { Par } from "./Mapa";

type Props = { lista: Dialogo[]; fontes: Fontes; par?: Par | null };

const NADA_NO_PAR = "Nada em comum neste par.";

export const SO_NO_PERIODO =
  "Mensagens que só este lado tem, com data dentro do período que o outro aparelho também cobre. Só estas podem indicar apagamento, e não provam: a pessoa pode ter entrado no grupo depois, por exemplo.";
export const FORA_DO_PERIODO =
  "Mensagens que só este lado tem, fora do período que o outro aparelho cobre ou sem horário: a outra extração pode não alcançar a data.";

export function TabelaLados({ d, fontes, semSoNeste }: { d: Dialogo; fontes: Fontes; semSoNeste?: boolean }) {
  return (
    <div className="overflow-x-auto rounded-lg border border-border">
      <table className="w-full text-sm">
        <thead className="bg-surface-2/60 text-left text-xs text-muted">
          <tr>
            <th className="px-3 py-1.5">Visto no aparelho de</th>
            <th className="px-3 py-1.5 text-right">Itens</th>
            {!semSoNeste && (
              <>
                <th className="px-3 py-1.5 text-right" title={SO_NO_PERIODO}>
                  Falta no outro, no período comum
                </th>
                <th className="px-3 py-1.5 text-right" title={FORA_DO_PERIODO}>
                  Fora do período comum
                </th>
              </>
            )}
            <th className="px-3 py-1.5">Período</th>
            <th className="px-3 py-1.5" />
          </tr>
        </thead>
        <tbody>
          {d.lados.map((l) => (
            <tr key={l.id} className="border-t border-border">
              <td className="px-3 py-1.5">
                <div>{l.conta_nome ?? l.conta_telefone ?? l.conta}</div>
                <div className="text-xs text-muted">{l.fontes.map((f) => nomeF(fontes.get(f), f)).join(", ")}</div>
              </td>
              <td className="px-3 py-1.5 text-right tabular-nums">
                {num(l.itens)}
                {l.apagadas > 0 && <div className="text-xs text-muted">{num(l.apagadas)} apagadas recuperadas</div>}
              </td>
              {!semSoNeste && (
                <>
                  <td className={`px-3 py-1.5 text-right tabular-nums ${l.so_no_periodo ? "font-semibold text-warn" : "text-muted"}`}>
                    {num(l.so_no_periodo)}
                  </td>
                  <td className="px-3 py-1.5 text-right tabular-nums text-muted">{num(l.so_neste - l.so_no_periodo)}</td>
                </>
              )}
              <td className="whitespace-nowrap px-3 py-1.5 text-xs text-muted">
                {data(l.de)} – {data(l.ate)}
              </td>
              <td className="whitespace-nowrap px-3 py-1.5 text-right">
                <Link className="text-xs text-accent hover:underline" to={`/conversas/${l.id}`}>
                  abrir
                </Link>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function VerJuntos({ d }: { d: Dialogo }) {
  if (emPacote()) return null;
  return (
    <Link className="chip border-accent/50 text-accent hover:brightness-125" to={`/conversas/${d.lados[0].id}?juntos=1`}>
      <ArrowLeftRight className="size-3" /> ver os lados juntos
    </Link>
  );
}

function Titulo({ icone, titulo, n }: { icone: React.ReactNode; titulo: string; n: number }) {
  return (
    <div className="flex items-center gap-2 text-base font-semibold">
      {icone} {titulo} <span className="text-sm font-normal text-muted">({num(n)})</span>
    </div>
  );
}

export function EntreAparelhos({ lista, fontes, par }: Props) {
  return (
    <section id="s-entre" className="card space-y-3 p-4">
      <Titulo icone={<ArrowLeftRight className="size-4 text-accent" />} titulo="Entre os aparelhos" n={lista.length} />
      {lista.length === 0 && <div className="text-sm text-muted">{par ? NADA_NO_PAR : "Nenhuma conversa direta entre os titulares das fontes."}</div>}
      {lista.map((d) => (
        <div key={d.dialogo_id} className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="font-medium">{nomeDialogo(d)}</span>
            <span className="chip">{num(d.comuns)} mensagens nos dois lados</span>
            <VerJuntos d={d} />
          </div>
          <TabelaLados d={d} fontes={fontes} />
        </div>
      ))}
    </section>
  );
}

/** Uma linha por grupo; a tabela dos lados abre no clique. */
export function Grupos({ lista, fontes, par }: Props) {
  return (
    <section id="s-grupos" className="card space-y-2 p-4">
      <Titulo icone={<MessagesSquare className="size-4 text-accent" />} titulo="Grupos em comum" n={lista.length} />
      {lista.length === 0 && <div className="text-sm text-muted">{par ? NADA_NO_PAR : "Nenhum grupo em comum."}</div>}
      {lista.map((d) => {
        const faltam = d.lados.reduce((a, l) => a + l.so_no_periodo, 0);
        return (
          <details key={d.dialogo_id} className="group border-t border-border pt-2">
            <summary className="flex cursor-pointer list-none flex-wrap items-center gap-x-2 gap-y-1 text-sm">
              <ChevronRight className="size-3.5 text-muted transition group-open:rotate-90" />
              <span className="min-w-0 truncate font-medium" title={nomeDialogo(d)}>
                {nomeDialogo(d)}
              </span>
              <span className="text-xs text-muted">
                {d.fontes.map((f) => nomeF(fontes.get(f), f)).join(", ")} · {num(d.comuns)} em comum ·{" "}
                <span className={faltam ? "font-semibold text-warn" : undefined} title={SO_NO_PERIODO}>
                  {num(faltam)} {faltam === 1 ? "falta" : "faltam"} no período comum
                </span>
              </span>
            </summary>
            <div className="mt-2 space-y-2">
              <VerJuntos d={d} />
              <TabelaLados d={d} fontes={fontes} />
            </div>
          </details>
        );
      })}
    </section>
  );
}

/** Conversa ou grupo que duas contas do mesmo aparelho veem: não é cruzamento, fica recolhido e fora da contagem. */
export function MesmoAparelho({ lista, fontes }: { lista: Dialogo[]; fontes: Fontes }) {
  return (
    <details className="card p-4">
      <summary className="cursor-pointer text-base font-semibold">
        Contas diferentes no mesmo aparelho{" "}
        <span className="text-sm font-normal text-muted">
          ({num(lista.length)} {lista.length === 1 ? "conversa" : "conversas"}, fora da contagem)
        </span>
      </summary>
      <div className="mt-3 space-y-3">
        <div className="text-xs text-muted">
          Conversas e grupos vistos por duas contas do mesmo aparelho (dois WhatsApps no mesmo celular, por exemplo). Não é cruzamento entre aparelhos.
        </div>
        {lista.map((d) => (
          <div key={d.dialogo_id} className="space-y-1.5">
            <div className="text-sm font-medium">{nomeDialogo(d)}</div>
            <TabelaLados d={d} fontes={fontes} semSoNeste />
          </div>
        ))}
      </div>
    </details>
  );
}
