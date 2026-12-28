import clsx from "clsx";
import { useState } from "react";
import type { CasoDoCruzamento, CruzamentoEntreCasos, ParNaMatriz } from "@/api/types";
import { num } from "@/lib/format";
import { rotuloTipo } from "./comum";
import { corDoCaso } from "./SeletorCasos";

/** Onde o caso fica, em % da área: em círculo a partir do topo; dois ficam lado a lado. Os raios deixam folga para o nome. */
function posicao(i: number, total: number) {
  const angulo = ((total === 2 ? 180 + i * 180 : -90 + (i * 360) / total) * Math.PI) / 180;
  const arredondar = (v: number) => Math.round(v * 100) / 100;
  return { x: arredondar(50 + 38 * Math.cos(angulo)), y: arredondar(50 + 36 * Math.sin(angulo)) };
}

/** Os casos como pontos e uma linha por par com algo em comum (os mesmos números da matriz). */
export function Ligacoes({
  r,
  casos,
  foco,
  onPar,
  onCaso,
}: {
  r: CruzamentoEntreCasos;
  casos: CasoDoCruzamento[];
  foco: string | undefined;
  onPar: (par: string[]) => void;
  onCaso: (slug: string) => void;
}) {
  // o que está sob o mouse ou o foco (um caso ou um par): as ligações que não são dele se apagam
  const [sobre, setSobre] = useState<string[] | null>(null);
  const pares = r.matriz ?? [];
  const nome = (s: string) => r.casos.find((c) => c.slug === s)?.nome ?? s;
  const maior = Math.max(1, ...pares.map((p) => p.n));
  const onde = new Map(r.casos.map((c, i) => [c.slug, posicao(i, r.casos.length)]));
  const rotulo = (p: ParNaMatriz) => `${p.casos.map(nome).join(" e ")}: ${num(p.n)} em comum`;
  const detalhe = (p: ParNaMatriz) => `${rotulo(p)}\n${p.tipos.map((t) => `${rotuloTipo(t.valor)}: ${num(t.n)}`).join(" · ")}`;
  const apagado = (p: ParNaMatriz) => !!sobre && !sobre.every((s) => p.casos.includes(s));
  const apontar = (alvo: string[]) => ({
    onMouseEnter: () => setSobre(alvo),
    onMouseLeave: () => setSobre(null),
    onFocus: () => setSobre(alvo),
    onBlur: () => setSobre(null),
  });
  const ordem = r.casos.map((c) => c.slug);
  const linhas = pares.map((p) => {
    const [a, b] = p.casos.map((s) => onde.get(s)!);
    const [i, j] = p.casos.map((s) => ordem.indexOf(s));
    // Entre vizinhos do círculo nada cruza: o número vai no meio, longe dos nomes. Nas diagonais, fora do meio, onde
    // elas se cruzam (com cinco casos os cruzamentos caem a 38% da ponta, e o número vai a 30%).
    const vizinhos = [1, ordem.length - 1].includes(Math.abs(i - j));
    const t = vizinhos ? 0.5 : ordem.length === 5 ? 0.3 : 0.38;
    return { p, a, b, meio: { left: `${a.x + (b.x - a.x) * t}%`, top: `${a.y + (b.y - a.y) * t}%` } };
  });
  return (
    <div className="flex h-full flex-col overflow-auto px-3 pb-3">
      <p className="pt-3 text-xs text-muted">
        Cada linha une dois casos com dados em comum, mais grossa quanto mais dados (coincidência não prova relação). Clique na linha para ver só aquele par, ou
        num caso para ver só o que ele tem em comum.
        {foco && ` Com um caso só marcado, aparecem apenas as ligações de ${nome(foco)}.`}
      </p>
      <div className="relative min-h-[22rem] flex-1">
        {/* quem usa teclado ou leitor de tela age nos botões; a linha é só um atalho para o mouse */}
        <svg className="absolute inset-0 size-full" aria-hidden>
          {linhas.map(({ p, a, b }) => {
            const pontas = { x1: `${a.x}%`, y1: `${a.y}%`, x2: `${b.x}%`, y2: `${b.y}%` };
            return (
              <g key={p.casos.join()} data-linha={p.casos.join(",")} className={clsx("cursor-pointer", apagado(p) && "opacity-15")} {...apontar(p.casos)}>
                <line {...pontas} stroke="var(--border-strong)" strokeWidth={1.5 + 10.5 * Math.sqrt(p.n / maior)} />
                <line {...pontas} stroke="transparent" strokeWidth={16} pointerEvents="stroke" onClick={() => onPar(p.casos)}>
                  <title>{detalhe(p)}</title>
                </line>
              </g>
            );
          })}
        </svg>
        {linhas.map(({ p, meio }) => (
          <button
            key={p.casos.join()}
            type="button"
            data-par={p.casos.join(",")}
            aria-label={rotulo(p)}
            title={detalhe(p)}
            className={clsx(
              "absolute -translate-x-1/2 -translate-y-1/2 rounded-full border border-border-strong bg-surface px-2 py-0.5 text-xs font-semibold tabular-nums hover:border-accent focus-visible:outline-2 focus-visible:outline-accent",
              apagado(p) && "opacity-15",
            )}
            style={meio}
            onClick={() => onPar(p.casos)}
            {...apontar(p.casos)}
          >
            {num(p.n)}
          </button>
        ))}
        {r.casos.map((c) => {
          const ligado = pares.some((p) => p.casos.includes(c.slug));
          const dica = ligado
            ? `${c.nome}: ver só o que este caso tem em comum`
            : `${c.nome}: nada em comum com ${foco && foco !== c.slug ? nome(foco) : "os outros"} com esses filtros`;
          return (
            <button
              key={c.slug}
              type="button"
              data-no={c.slug}
              aria-label={dica}
              title={dica}
              disabled={!ligado}
              className="absolute w-max max-w-[min(11rem,22%)] -translate-x-1/2 -translate-y-1/2 truncate rounded-md border-2 bg-surface px-2.5 py-1.5 text-xs font-semibold enabled:hover:bg-surface-3 focus-visible:outline-2 focus-visible:outline-accent disabled:border-dashed disabled:text-faint"
              style={{ left: `${onde.get(c.slug)!.x}%`, top: `${onde.get(c.slug)!.y}%`, borderColor: corDoCaso(casos, c.slug) }}
              onClick={() => onCaso(c.slug)}
              {...apontar([c.slug])}
            >
              {c.nome}
            </button>
          );
        })}
      </div>
    </div>
  );
}
