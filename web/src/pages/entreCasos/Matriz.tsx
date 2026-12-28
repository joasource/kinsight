import clsx from "clsx";
import type { CasoDoCruzamento, CruzamentoEntreCasos, ParNaMatriz } from "@/api/types";
import { num } from "@/lib/format";
import { rotuloTipo, TIPOS } from "./comum";
import { Bolinha, corDoCaso } from "./SeletorCasos";

/** Até quantos pares com algo em comum o quadro por tipo de dado aparece. */
const MAX_PARES_POR_TIPO = 6;

/** Fundo mais forte quanto maior o número. Pela raiz: um par muito maior não apaga os outros. O teto mantém o
 * texto legível nos três temas. */
const fundo = (n: number, maior: number) => `color-mix(in srgb, var(--accent) ${Math.round(8 + 34 * Math.sqrt(n / maior))}%, var(--surface))`;

const CABECALHO = "border-b border-r border-border bg-surface px-2.5 py-1.5 text-xs font-semibold text-muted";

function Numero({ n, maior, par, rotulo, tipo, onClick }: { n: number; maior: number; par: string[]; rotulo: string; tipo?: string; onClick: () => void }) {
  return (
    <button
      type="button"
      data-par={par.join(",")}
      data-tipo={tipo}
      aria-label={`${rotulo}: ${num(n)} em comum`}
      title={`${rotulo}: ver na tabela`}
      className="block w-full px-2 py-2 text-center text-sm font-semibold tabular-nums hover:underline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent"
      style={{ background: fundo(n, maior) }}
      onClick={onClick}
    >
      {num(n)}
    </button>
  );
}

/** Caso × caso: quantos dados cada par tem em comum, como num cruzamento só dos dois. */
export function Matriz({
  r,
  casos,
  foco,
  onPar,
}: {
  r: CruzamentoEntreCasos;
  casos: CasoDoCruzamento[];
  foco: string | undefined;
  onPar: (par: string[], tipo?: string) => void;
}) {
  const pares = r.matriz ?? [];
  const nome = (s: string) => r.casos.find((c) => c.slug === s)?.nome ?? s;
  const doPar = (a: string, b: string) => pares.find((p) => p.casos.includes(a) && p.casos.includes(b));
  const nomeDoPar = (p: ParNaMatriz) => p.casos.map(nome).join(" e ");
  const maior = Math.max(1, ...pares.map((p) => p.n));
  const nDoTipo = (p: ParNaMatriz, t: string) => p.tipos.find((x) => x.valor === t)?.n ?? 0;
  const tipos = TIPOS.filter((t) => pares.some((p) => nDoTipo(p, t)));
  const maiorDoTipo = Math.max(1, ...pares.flatMap((p) => p.tipos.map((t) => t.n)));
  const rotuloDoCaso = (slug: string) => (
    <span className="flex items-center gap-1.5">
      <Bolinha cor={corDoCaso(casos, slug)} />
      <span className="[overflow-wrap:anywhere]">{nome(slug)}</span>
    </span>
  );
  return (
    <div className="h-full space-y-4 overflow-auto px-3 pb-3">
      {/* o respiro de cima vai aqui: com padding na área que rola, o cabeçalho fixo deixaria uma fresta */}
      <p className="pt-3 text-xs text-muted">
        Quantos dados cada par de casos tem em comum, como num cruzamento só dos dois (pode ser mais do que aparece no de todos). Clique num número para ver só
        aquele par.
      </p>
      <table className="border-separate border-spacing-0 border-l border-t border-border" aria-label="Matriz de casos">
        <thead>
          <tr>
            <td className={clsx(CABECALHO, "sticky left-0 top-0 z-20")} />
            {r.casos.map((c) => (
              <th key={c.slug} scope="col" className={clsx(CABECALHO, "sticky top-0 z-10 min-w-24 max-w-40 text-left align-bottom")}>
                {rotuloDoCaso(c.slug)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {r.casos.map((a) => (
            <tr key={a.slug}>
              <th scope="row" className={clsx(CABECALHO, "sticky left-0 z-10 max-w-56 text-left")}>
                {rotuloDoCaso(a.slug)}
              </th>
              {r.casos.map((b) => {
                const p = a.slug === b.slug ? undefined : doPar(a.slug, b.slug);
                return (
                  <td key={b.slug} className={clsx("border-b border-r border-border p-0 text-center", a.slug === b.slug && "bg-surface-3")}>
                    {p ? (
                      <Numero n={p.n} maior={maior} par={p.casos} rotulo={nomeDoPar(p)} onClick={() => onPar(p.casos)} />
                    ) : (
                      // com um caso só marcado, os pares sem ele não foram pedidos
                      a.slug !== b.slug && <span className="text-xs text-faint">{!foco || a.slug === foco || b.slug === foco ? "0" : "—"}</span>
                    )}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      {pares.length <= MAX_PARES_POR_TIPO && (
        <div className="space-y-1.5">
          <h2 className="label">Por tipo de dado</h2>
          <table className="border-separate border-spacing-0 border-l border-t border-border" aria-label="Por tipo de dado">
            <thead>
              <tr>
                <td className={clsx(CABECALHO, "sticky left-0")} />
                {pares.map((p) => (
                  <th key={p.casos.join()} scope="col" className={clsx(CABECALHO, "min-w-28 max-w-52 text-left align-bottom")}>
                    {p.casos.map((s) => (
                      <div key={s}>{rotuloDoCaso(s)}</div>
                    ))}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {tipos.map((t) => (
                <tr key={t}>
                  <th scope="row" className={clsx(CABECALHO, "sticky left-0 text-left")}>
                    {rotuloTipo(t)}
                  </th>
                  {pares.map((p) => (
                    <td key={p.casos.join()} className="border-b border-r border-border p-0 text-center">
                      {nDoTipo(p, t) ? (
                        <Numero
                          n={nDoTipo(p, t)}
                          maior={maiorDoTipo}
                          par={p.casos}
                          tipo={t}
                          rotulo={`${nomeDoPar(p)}, ${rotuloTipo(t)}`}
                          onClick={() => onPar(p.casos, t)}
                        />
                      ) : (
                        <span className="text-xs text-faint">0</span>
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
