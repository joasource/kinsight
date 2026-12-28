import clsx from "clsx";
import type { CruzamentoEntreCasos, ForcaCruzada } from "@/api/types";
import { num } from "@/lib/format";
import { emPalavras, type Escolhas, FORCA, FORCAS, FORCAS_PADRAO, ORDEM_DOS_PAPEIS, plural, rotuloTipo, TIPOS } from "./comum";

type Contagem = { valor: string; n: number };

function Lista({
  titulo,
  valores,
  contagens,
  marcados,
  rotulo,
  onAlternar,
}: {
  titulo: string;
  valores: string[];
  contagens: Contagem[] | undefined;
  marcados: string[];
  rotulo: (v: string) => string;
  onAlternar: (v: string) => void;
}) {
  const n = new Map(contagens?.map((c) => [c.valor, c.n]));
  // o marcado continua à vista mesmo zerado: é por ele que se desmarca
  const visiveis = valores.filter((v) => marcados.includes(v) || n.has(v));
  return (
    <div role="group" aria-label={titulo}>
      <div className="label mb-1 px-1.5">{titulo}</div>
      {visiveis.length === 0 && <div className="px-1.5 text-xs text-faint">Nada no resultado.</div>}
      {visiveis.map((v) => {
        const on = marcados.includes(v);
        return (
          <label
            key={v}
            data-valor={v}
            className={clsx("flex cursor-pointer items-center gap-2 rounded-md px-1.5 py-1 text-xs hover:bg-surface-2", on && "bg-accent-soft font-medium")}
          >
            <input type="checkbox" checked={on} onChange={() => onAlternar(v)} />
            <span className="min-w-0 flex-1">{rotulo(v)}</span>
            <span className="tabular-nums text-muted">{num(n.get(v) ?? 0)}</span>
          </label>
        );
      })}
    </div>
  );
}

const inverter = <T extends string>(lista: T[], v: T) => (lista.includes(v) ? lista.filter((x) => x !== v) : [...lista, v]);
const maiuscula = (s: string) => s.replace(/^./, (x) => x.toUpperCase());

/** A coluna de filtros da mesa. Cada contagem é a do resultado atual sem o filtro do próprio campo. */
export function Filtros({ e, r, mudar }: { e: Escolhas; r: CruzamentoEntreCasos | undefined; mudar: (m: Partial<Escolhas>) => void }) {
  const f = r?.facetas;
  const ocultos = r ? r.ocultos.servico + r.ocultos.circulacao : 0;
  return (
    <aside className="w-[14.5rem] flex-none space-y-3 overflow-y-auto border-r border-border p-2.5" aria-label="Filtros">
      <Lista
        titulo="Tipo de dado"
        valores={TIPOS}
        contagens={f?.tipos}
        marcados={e.tipos}
        rotulo={rotuloTipo}
        onAlternar={(v) => mudar({ tipos: inverter(e.tipos, v) })}
      />
      <Lista
        titulo="Força"
        valores={FORCAS}
        contagens={f?.forcas}
        marcados={e.forcas}
        rotulo={(v) => maiuscula(FORCA[v as ForcaCruzada].rotulo)}
        onAlternar={(v) => mudar({ forcas: inverter(e.forcas, v as ForcaCruzada) })}
      />
      <Lista
        titulo="Como aparece"
        valores={ORDEM_DOS_PAPEIS}
        contagens={f?.papeis}
        marcados={e.papeis}
        rotulo={(v) => maiuscula(emPalavras(v))}
        onAlternar={(v) => mudar({ papeis: inverter(e.papeis, v) })}
      />
      <Lista
        titulo="Decisão"
        valores={["sem_decisao", "confirmado"]}
        contagens={f?.decisoes}
        marcados={e.decisao ? [e.decisao] : []}
        rotulo={(v) => (v === "confirmado" ? "Confirmado" : "Sem decisão")}
        onAlternar={(v) => mudar({ decisao: e.decisao === v ? null : (v as Escolhas["decisao"]) })}
      />
      <div className="space-y-2 border-t border-border px-1.5 pt-2 text-xs text-muted">
        <label className="flex items-start gap-2">
          <input type="checkbox" className="mt-0.5" checked={e.circulacao} onChange={(ev) => mudar({ circulacao: ev.target.checked })} />
          <span>Mostrar serviço, bancos e arquivos em circulação{!e.circulacao && ocultos > 0 && ` (${plural(ocultos, "oculto", "ocultos")})`}</span>
        </label>
        <label className="flex items-start gap-2">
          {/* as provas abertas são lidas de novo só se o analista clicar: cada leitura vai para a auditoria */}
          <input type="checkbox" className="mt-0.5" checked={e.sugestoes} onChange={(ev) => mudar({ sugestoes: ev.target.checked, chave: null })} />
          <span>Mostrar sugestões não confirmadas</span>
        </label>
      </div>
      <button
        type="button"
        className="btn w-full justify-center text-xs"
        onClick={() =>
          mudar({ tipos: [], forcas: FORCAS_PADRAO, papeis: [], decisao: null, circulacao: false, ...(e.sugestoes ? { sugestoes: false, chave: null } : {}) })
        }
      >
        Limpar filtros
      </button>
    </aside>
  );
}
