import { ListFilter } from "lucide-react";
import type { ChaveCruzada, CruzamentoEntreCasos } from "@/api/types";
import { ChipForca, emPalavras, IconeTipo, resumoDoPapel, rotuloTipo, SINAIS, valorDaChave } from "./comum";

type CasoInfo = CruzamentoEntreCasos["casos"][number];
type CasoNaChave = ChaveCruzada["casos"][number];

export function CartaoDoCaso({ bloco, info, nome }: { bloco: CasoNaChave; info?: CasoInfo; nome: string }) {
  return (
    <div className="min-w-0 rounded-xl border border-border bg-surface-2/50 px-3 py-2">
      <div className="truncate text-xs font-semibold" title={nome}>
        {nome}
      </div>
      <ul className="mt-1 space-y-1">
        {bloco.papeis.map((p) => (
          <li key={p.papel} className="text-xs">
            <span className="font-medium text-accent">{emPalavras(p.papel)}</span>
            {p.sinal && <span className="text-warn"> ({SINAIS[p.sinal]})</span>}
            <span className="block text-muted tabular-nums">{resumoDoPapel(p, info?.fuso)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function Chave({ c, casos, onAbrir }: { c: ChaveCruzada; casos: CasoInfo[]; onAbrir: (uso: string) => void }) {
  const info = new Map(casos.map((x) => [x.slug, x]));
  const nome = (s: string) => info.get(s)?.nome ?? s;
  const v = valorDaChave(c);
  return (
    <article className="card p-3" data-chave={c.uso}>
      <div className="flex flex-wrap items-start gap-x-3 gap-y-2">
        <div className="mt-0.5 rounded-lg bg-accent-soft p-1.5 text-accent">
          <IconeTipo tipo={c.tipo} />
        </div>
        <div className="min-w-0 flex-1 basis-40">
          <div className="text-[0.6875rem] uppercase tracking-wide text-faint">{rotuloTipo(c.tipo)}</div>
          <div className="text-sm font-semibold [overflow-wrap:anywhere]">{v.titulo}</div>
          {v.sub && <div className="break-all text-xs text-muted">{v.sub}</div>}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <ChipForca forca={c.forca} />
          <button type="button" className="btn text-xs" onClick={() => onAbrir(c.uso)}>
            <ListFilter className="size-3.5" /> Ver provas
          </button>
        </div>
      </div>
      <div className="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
        {c.casos.map((b) => (
          <CartaoDoCaso key={b.slug} bloco={b} info={info.get(b.slug)} nome={nome(b.slug)} />
        ))}
      </div>
      {c.pares.some((p) => p.decisao === "confirmado") && (
        <div className="mt-2 flex flex-wrap gap-1">
          {c.pares
            .filter((p) => p.decisao === "confirmado")
            .map((p) => (
              <span key={p.casos.join()} className="chip border-ok/40 text-ok" title={p.nota ?? undefined}>
                confirmado pelo analista: {p.casos.map(nome).join(" e ")}
              </span>
            ))}
        </div>
      )}
    </article>
  );
}
