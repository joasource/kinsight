// Mapa das fontes (só com três aparelhos ou mais): cada ponto é uma fonte e cada linha um par, com a contagem de uma
// medida por vez. Clicar num par (na linha ou na lista ao lado) filtra o resto da página. Posições fixas, para a
// figura sair igual toda vez; sem biblioteca de grafo.
import clsx from "clsx";
import { useState } from "react";
import type { ParFontes } from "@/api/types";
import { Segmentado } from "@/components/ui";
import { num } from "@/lib/format";
import { type Fontes, nomeF } from "./comum";

export type Par = [number, number];
export type Medida = "conversa" | "numeros" | "grupos" | "arquivos" | "entre";

const MEDIDAS: { valor: Medida; rotulo: string; campo: keyof ParFontes }[] = [
  { valor: "conversa", rotulo: "Com conversa", campo: "numeros_com_conversa" },
  { valor: "numeros", rotulo: "Números", campo: "numeros" },
  { valor: "grupos", rotulo: "Grupos", campo: "grupos" },
  { valor: "arquivos", rotulo: "Arquivos", campo: "arquivos" },
  { valor: "entre", rotulo: "Conversas entre si", campo: "entre" },
];

/** Acima disto o desenho vira um novelo: fica só a lista de pares. */
export const MAXIMO_NO_DESENHO = 8;

const LARGURA = 640;
const ALTURA = 320;
const ALTURA_ROTULO = 26;

type Ponto = { x: number; y: number };
export type Caixa = Ponto & { w: number; h: number };

/** Caixa de cada fonte; com muitas elas encolhem, para sobrar linha onde pôr os rótulos. */
export const tamanhoDoNo = (n: number) => (n > 6 ? { w: 112, h: 36 } : { w: 148, h: 44 });

/** Fontes numa elipse, na ordem dada; com quatro elas ficam nos cantos, com as outras quantidades a primeira fica no alto. */
export function posicoes(n: number): Ponto[] {
  const inicio = n === 4 ? -0.75 : -0.5;
  return Array.from({ length: n }, (_, i) => {
    const a = Math.PI * (inicio + (2 * i) / n);
    return { x: LARGURA / 2 + 244 * Math.cos(a), y: ALTURA / 2 + 130 * Math.sin(a) };
  });
}

const sobra = (a: Caixa, b: Caixa) => Math.max(0, (a.w + b.w) / 2 - Math.abs(a.x - b.x)) * Math.max(0, (a.h + b.h) / 2 - Math.abs(a.y - b.y));

// do meio da linha para as pontas
const PASSOS = Array.from({ length: 36 }, (_, i) => 0.5 + (i % 2 ? 1 : -1) * Math.ceil(i / 2) * 0.02);

type Linha = { de: Ponto; ate: Ponto };

/** Onde duas linhas se cruzam fora das pontas (as que saem da mesma fonte não contam). */
function cruzamentoDe(a: Linha, b: Linha): Ponto | null {
  const [ax, ay, bx, by] = [a.ate.x - a.de.x, a.ate.y - a.de.y, b.ate.x - b.de.x, b.ate.y - b.de.y];
  const det = ax * by - ay * bx;
  if (Math.abs(det) < 1e-6) return null;
  const [dx, dy] = [b.de.x - a.de.x, b.de.y - a.de.y];
  const t = (dx * by - dy * bx) / det;
  const u = (dx * ay - dy * ax) / det;
  const dentro = (v: number) => v > 0.01 && v < 0.99;
  return dentro(t) && dentro(u) ? { x: a.de.x + ax * t, y: a.de.y + ay * t } : null;
}

/** O rótulo de cada linha no primeiro ponto dela que não cobre outro rótulo nem uma fonte. Entre os que servem, prefere
 * o que não fica em cima de um cruzamento, onde não se sabe de qual das linhas é o número; com muitas fontes não há lugar
 * para isso e vale só não cobrir nada. */
export function posicionarRotulos(linhas: { de: Ponto; ate: Ponto; texto: string }[], nos: Ponto[], desviar = true): Caixa[] {
  const { w, h } = tamanhoDoNo(nos.length);
  const ocupado: Caixa[] = nos.map((p) => ({ ...p, w, h }));
  let cobertos = 0;
  const rotulos = linhas.map(({ de, ate, texto }) => {
    const cruzes = (desviar ? linhas : []).flatMap((l) => cruzamentoDe({ de, ate }, l) ?? []).map((c) => ({ ...c, w: 20, h: 20 }));
    let melhor: Caixa | null = null;
    let menor = Infinity;
    for (const t of PASSOS) {
      const caixa = { x: de.x + (ate.x - de.x) * t, y: de.y + (ate.y - de.y) * t, w: Math.max(34, 12 + 8 * texto.length), h: ALTURA_ROTULO };
      const coberto = ocupado.reduce((s, o) => s + sobra(caixa, o), 0) + cruzes.reduce((s, c) => s + sobra(caixa, c), 0) / 1e6;
      if (coberto < menor) [melhor, menor] = [caixa, coberto];
      if (!coberto) break;
    }
    if (menor >= 1) cobertos++; // os cruzamentos pesam menos de 1
    ocupado.push(melhor!);
    return melhor!;
  });
  return desviar && cobertos ? posicionarRotulos(linhas, nos, false) : rotulos;
}

/** Largura aproximada do nome na caixa (14 px, seminegrito): nome todo em maiúsculas ocupa bem mais que o mesmo em minúsculas. */
export const larguraDoTexto = (s: string) =>
  [...s].reduce((t, c) => t + (/[MW@%]/.test(c) ? 13 : /[\s.,;:'|()ijlftrI-]/.test(c) ? 5 : c !== c.toLowerCase() ? 10.5 : 8.5), 0);

/** O nome, cortado com reticências no que couber em ``largura``. */
export function caber(s: string, largura: number): string {
  if (larguraDoTexto(s) <= largura) return s;
  const letras = [...s];
  while (letras.length && larguraDoTexto(letras.join("")) + 12 > largura) letras.pop();
  return `${letras.join("").trimEnd()}…`;
}

export const mesmoPar = (a: Par | null, p: ParFontes) => !!a && a[0] === p.a && a[1] === p.b;

type PropsMapa = {
  pares: ParFontes[];
  fontes: Fontes;
  par: Par | null;
  onPar: (p: Par | null) => void;
  /** No painel da mesa: sem o cartão, ocupando a altura, e a medida guardada por quem o mostra (o painel escondido é desmontado). */
  emPainel?: { medida: Medida; onMedida: (m: Medida) => void };
};

export function Mapa({ pares, fontes, par, onPar, emPainel }: PropsMapa) {
  const [propria, setPropria] = useState<Medida>("conversa");
  const medida = emPainel?.medida ?? propria;
  const setMedida = emPainel?.onMedida ?? setPropria;
  const campo = MEDIDAS.find((m) => m.valor === medida)!.campo;
  const nome = (id: number) => nomeF(fontes.get(id), id);
  const alternar = (p: ParFontes) => onPar(mesmoPar(par, p) ? null : [p.a, p.b]);
  const ids = [...fontes.keys()].sort((a, b) => a - b);
  const desenhar = ids.length <= MAXIMO_NO_DESENHO;
  const nos = posicoes(ids.length);
  const no = tamanhoDoNo(ids.length);
  const em = (id: number) => nos[ids.indexOf(id)];
  const linhas = desenhar ? pares.filter((p) => p[campo] > 0) : [];
  const rotulos = posicionarRotulos(
    linhas.map((p) => ({ de: em(p.a), ate: em(p.b), texto: num(p[campo]) })),
    nos,
  );
  const maximo = Math.max(1, ...linhas.map((p) => p[campo]));
  return (
    <section className={emPainel ? "@container flex h-full min-h-72 flex-col gap-2 p-3" : "card space-y-3 p-4"}>
      <div className={emPainel ? "text-xs text-muted" : "text-base font-semibold"}>
        {emPainel ? (
          "Clique num par para marcar as duas fontes."
        ) : (
          <>
            Mapa das fontes <span className="text-sm font-normal text-muted">clique num par para filtrar a página</span>
          </>
        )}
      </div>
      {/* no celular as cinco medidas não cabem: rola de lado */}
      <div className="max-w-full flex-none overflow-x-auto">
        <Segmentado<Medida> valor={medida} onChange={setMedida} opcoes={MEDIDAS} />
      </div>
      <div
        className={clsx(
          // no painel estreito (disposição vertical) a lista de pares vai para baixo do desenho, que senão fica ilegível
          emPainel
            ? "grid min-h-0 flex-1 content-start gap-3 overflow-auto @[48rem]:grid-cols-[minmax(0,1fr)_16rem] @[48rem]:grid-rows-[minmax(0,1fr)] @[48rem]:content-stretch"
            : desenhar && "grid items-start gap-4 md:grid-cols-[minmax(0,1fr)_16rem]",
        )}
      >
        {desenhar && (
          <svg
            viewBox={`0 0 ${LARGURA} ${ALTURA}`}
            className={clsx("w-full max-md:hidden", emPainel && "max-h-[36rem] min-h-0 self-center @[48rem]:h-full")}
            role="img"
            aria-label="Mapa das fontes ligadas pelo que têm em comum"
          >
            {linhas.map((p) => (
              <g key={`${p.a}-${p.b}`} className="cursor-pointer" onClick={() => alternar(p)}>
                <line x1={em(p.a).x} y1={em(p.a).y} x2={em(p.b).x} y2={em(p.b).y} stroke="transparent" strokeWidth={24} />
                <line
                  x1={em(p.a).x}
                  y1={em(p.a).y}
                  x2={em(p.b).x}
                  y2={em(p.b).y}
                  className={mesmoPar(par, p) ? "stroke-accent" : "stroke-border-strong"}
                  strokeWidth={2 + (8 * p[campo]) / maximo}
                  opacity={par && !mesmoPar(par, p) ? 0.35 : 1}
                />
              </g>
            ))}
            {linhas.map((p, i) => {
              const c = rotulos[i];
              return (
                <g key={`${p.a}-${p.b}`} className="cursor-pointer" onClick={() => alternar(p)}>
                  <rect
                    x={c.x - c.w / 2}
                    y={c.y - c.h / 2}
                    width={c.w}
                    height={c.h}
                    rx={c.h / 2}
                    className={`fill-surface ${mesmoPar(par, p) ? "stroke-accent" : "stroke-border-strong"}`}
                  />
                  <text x={c.x} y={c.y + 5} textAnchor="middle" fontSize={14} fontWeight={700} className="fill-text">
                    {num(p[campo])}
                  </text>
                </g>
              );
            })}
            {ids.map((id) => {
              const { x, y } = em(id);
              const noPar = par?.includes(id);
              return (
                <g key={id}>
                  <title>{nome(id)}</title>
                  {/* o preenchimento da marcada é translúcido: sem um fundo, as linhas atravessam o nome */}
                  {noPar && <rect x={x - no.w / 2} y={y - no.h / 2} width={no.w} height={no.h} rx={10} className="fill-surface" />}
                  <rect
                    x={x - no.w / 2}
                    y={y - no.h / 2}
                    width={no.w}
                    height={no.h}
                    rx={10}
                    className={`stroke-accent ${noPar ? "fill-accent-soft" : "fill-surface-2"}`}
                    strokeWidth={noPar ? 2.5 : 1.5}
                  />
                  <text x={x} y={y + 5} textAnchor="middle" fontSize={14} fontWeight={600} className="fill-text">
                    {caber(nome(id), no.w - 14)}
                  </text>
                </g>
              );
            })}
          </svg>
        )}
        <div className={clsx("grid grid-cols-1 gap-1 overflow-y-auto", emPainel ? "content-start @[48rem]:max-h-full" : "max-h-80")}>
          {pares.map((p) => (
            <button
              type="button"
              key={`${p.a}-${p.b}`}
              aria-pressed={mesmoPar(par, p)}
              onClick={() => alternar(p)}
              className={`flex justify-between gap-2 rounded-md border px-2 py-1 text-left text-xs ${mesmoPar(par, p) ? "border-accent bg-accent-soft" : "border-transparent hover:bg-surface-2"}`}
            >
              <span className="min-w-0 break-words">
                {nome(p.a)} ↔ {nome(p.b)}
              </span>
              <b className="tabular-nums">{num(p[campo])}</b>
            </button>
          ))}
        </div>
      </div>
      <div className="text-xs text-muted">Um número em três fontes conta em três pares; por isso a soma dos pares pode passar do total.</div>
    </section>
  );
}
