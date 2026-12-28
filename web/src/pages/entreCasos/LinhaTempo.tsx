import clsx from "clsx";
import { useState } from "react";
import type { CasoDoCruzamento, ChaveCruzada, CruzamentoEntreCasos } from "@/api/types";
import { data, fusoInstalacao } from "@/lib/format";
import { DadoDaChave, emPalavras, type Escolhas, type Ordem } from "./comum";
import { marcas } from "./eixo";
import { Bolinha, corDoCaso } from "./SeletorCasos";
import { CLASSE_DA_LINHA, useLinhas } from "./useLinhas";

const DIA = 86_400;
const ORDENS_DO_TEMPO: { valor: Ordem; rotulo: string }[] = [
  { valor: "forca", rotulo: "Força" },
  { valor: "primeira", rotulo: "Primeira aparição" },
  { valor: "ultima", rotulo: "Última aparição" },
  { valor: "itens", rotulo: "Nº de itens" },
];

/** De quando a quando o dado aparece no caso, somando os papéis. */
function intervalo(b: ChaveCruzada["casos"][number]): [number, number] | null {
  const datas = b.papeis.flatMap((p) => [p.primeira, p.ultima]).filter((x): x is number => x != null);
  return datas.length ? [Math.min(...datas), Math.max(...datas)] : null;
}

/** As mesmas linhas da tabela, com uma barra por caso no tempo. */
export function LinhaTempo({ r, casos, e, mudar }: { r: CruzamentoEntreCasos; casos: CasoDoCruzamento[]; e: Escolhas; mudar: (m: Partial<Escolhas>) => void }) {
  const [inteiro, setInteiro] = useState(false);
  const linha = useLinhas(r, e, mudar);
  const info = new Map(r.casos.map((c) => [c.slug, c]));
  const nome = (s: string) => info.get(s)?.nome ?? s;
  const p = r.periodo;
  const haFora = !!p && p.inicio != null && (p.primeira! < p.inicio || p.ultima! > p.fim!);
  let de = (inteiro && haFora ? p?.primeira : p?.inicio) ?? null;
  let ate = (inteiro && haFora ? p?.ultima : p?.fim) ?? null;
  if (de != null && ate != null && ate - de < DIA) [de, ate] = [de - DIA, ate + DIA];
  const pos = (t: number) => (de == null || ate == null ? 0 : Math.min(100, Math.max(0, ((t - de) / (ate - de)) * 100)));
  const eixo = de == null || ate == null ? [] : marcas(de, ate, r.casos[0]?.fuso ?? fusoInstalacao());
  const dia = (t: number, fuso?: string | null) => data(new Date(t * 1000).toISOString(), fuso ?? undefined);

  const barra = (b: ChaveCruzada["casos"][number], [primeira, ultima]: [number, number]) => {
    const fuso = info.get(b.slug)?.fuso;
    const [ini, fim] = [dia(primeira, fuso), dia(ultima, fuso)];
    const dica = `${nome(b.slug)}: ${b.papeis.map((x) => emPalavras(x.papel)).join(", ")} · ${ini === fim ? ini : `${ini} a ${fim}`}`;
    const cor = corDoCaso(casos, b.slug);
    const antes = de != null && primeira < de;
    const depois = ate != null && ultima > ate;
    const seta = "absolute top-0 text-[0.625rem] leading-3";
    return (
      <div key={b.slug} className="relative h-3" data-barra={b.slug} role="img" aria-label={dica} title={dica}>
        {!(de != null && ultima < de) && !(ate != null && primeira > ate) && (
          <span
            className="absolute top-[3px] h-1.5 rounded-full"
            // um instante só também precisa ser visto
            style={{ left: `${pos(primeira)}%`, width: `${pos(ultima) - pos(primeira)}%`, minWidth: 5, background: cor }}
          />
        )}
        {antes && (
          <span className={clsx(seta, "-left-2.5")} style={{ color: cor }} data-corte="antes" aria-hidden>
            ◀
          </span>
        )}
        {depois && (
          <span className={clsx(seta, "-right-2.5")} style={{ color: cor }} data-corte="depois" aria-hidden>
            ▶
          </span>
        )}
      </div>
    );
  };

  return (
    <div className="flex h-full flex-col">
      <div className="flex flex-none flex-wrap items-center gap-x-4 gap-y-1 border-b border-border px-3 py-1.5 text-xs">
        <ul className="flex flex-wrap items-center gap-x-3" aria-label="Cores dos casos">
          {r.casos.map((c) => (
            <li key={c.slug} className="flex items-center gap-1.5">
              <Bolinha cor={corDoCaso(casos, c.slug)} />
              {c.nome}
            </li>
          ))}
        </ul>
        <div className="ml-auto flex items-center gap-2">
          {haFora && (
            <button
              type="button"
              className={clsx("btn py-1 text-xs", inteiro && "border-accent text-accent")}
              aria-pressed={inteiro}
              title="Algumas datas ficam muito fora das demais e não cabem no eixo. Isto estica o eixo até elas."
              onClick={() => setInteiro(!inteiro)}
            >
              Período inteiro
            </button>
          )}
          <label className="flex items-center gap-1.5 text-muted">
            Ordem
            <select className="input py-1 text-xs" value={e.ordenar} onChange={(ev) => mudar({ ordenar: ev.target.value as Ordem, direcao: null })}>
              {ORDENS_DO_TEMPO.map((o) => (
                <option key={o.valor} value={o.valor}>
                  {o.rotulo}
                </option>
              ))}
              {/* ordem escolhida no cabeçalho da tabela */}
              {!ORDENS_DO_TEMPO.some((o) => o.valor === e.ordenar) && <option value={e.ordenar}>Como na tabela</option>}
            </select>
          </label>
        </div>
        <p className="w-full text-muted">Cada barra vai da primeira à última vez que o dado aparece no caso; não quer dizer que apareceu o tempo todo.</p>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto">
        <table className="w-full table-fixed border-separate border-spacing-0 text-xs" aria-label="Linha do tempo">
          <thead className="text-muted">
            <tr>
              <th scope="col" className="sticky top-0 z-10 w-64 border-b border-border-strong bg-surface px-2.5 py-1.5 text-left font-semibold">
                Dado em comum
              </th>
              <th scope="col" className="sticky top-0 z-10 border-b border-border-strong bg-surface px-4 py-1.5 font-normal">
                <span className="sr-only">Período</span>
                <div className="relative h-4 text-[0.6875rem] tabular-nums">
                  {eixo.map((m) => (
                    <span
                      key={m.t}
                      data-marca
                      className={clsx("absolute top-0 whitespace-nowrap border-border-strong", pos(m.t) > 90 ? "border-r pr-1" : "border-l pl-1")}
                      style={pos(m.t) > 90 ? { right: `${100 - pos(m.t)}%` } : { left: `${pos(m.t)}%` }}
                    >
                      {m.rotulo}
                    </span>
                  ))}
                </div>
              </th>
            </tr>
          </thead>
          <tbody>
            {r.chaves.map((c) => {
              const trechos = c.casos.map((b) => ({ b, t: intervalo(b) }));
              const semData = trechos.filter((x) => !x.t).map((x) => nome(x.b.slug));
              return (
                <tr
                  key={c.uso}
                  {...linha(c.uso)}
                  className={clsx(
                    CLASSE_DA_LINHA,
                    "[&>td]:border-b [&>td]:border-border [&>td]:py-1.5",
                    c.uso === e.chave ? "bg-accent-soft" : "hover:bg-surface-2",
                  )}
                >
                  <td className="px-2.5">
                    <DadoDaChave c={c} />
                  </td>
                  <td className="px-4">
                    <div className="relative">
                      {eixo.map((m) => (
                        <span key={m.t} className="absolute inset-y-0 w-px bg-border" style={{ left: `${pos(m.t)}%` }} aria-hidden />
                      ))}
                      {trechos.map((x) => x.t && barra(x.b, x.t))}
                    </div>
                    {/* fora da área da grade, para as linhas do eixo não riscarem o texto */}
                    {semData.length > 0 && <div className="text-[0.6875rem] text-faint">sem data: {semData.join(", ")}</div>}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
