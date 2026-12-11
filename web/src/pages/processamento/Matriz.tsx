// Central "Por fonte": uma tabela fontes × etapas no lugar das listas por fonte repetidas em cada cartão (com
// dezenas de fontes eram centenas de linhas). Célula: ✓ feito, — etapa sem itens na fonte, ▶ N roda a etapa só
// naquela fonte (o mesmo lançador dos cartões, com as mesmas inclusões). No celular, uma lista de fontes; tocar
// abre as etapas daquela fonte.
import clsx from "clsx";
import { Check, ChevronDown, Play } from "lucide-react";
import { useState } from "react";
import { corDaFonte, type FonteChip } from "@/components/FontesChips";
import { Barra } from "@/components/Tarefas";
import { cortarNoMeio, num } from "@/lib/format";
import { APARELHO } from "@/lib/preferencias";
import type { Etapa } from "./etapas";
import { NaFila } from "./comum";
import { LINHA, numeros, type PorFonte } from "./fontes";

export interface ColunaMatriz {
  etapa: Etapa;
  /** Número da etapa na Central; as do texto das mídias são 2a, 2b e 2c. */
  n: number | string;
  /** Cabeçalho curto da coluna; o título inteiro vai na dica. */
  curto: string;
  titulo: string;
  /** A etapa não roda por fonte agora (busca com o índice a refazer): a célula só mostra o número. */
  semBotao?: boolean;
}

interface Props {
  fontes: PorFonte;
  colunas: ColunaMatriz[];
  /** As fontes do seletor, para a bolinha ter a mesma cor de lá. */
  opcoes: FonteChip[];
  escolher: (f: number) => void;
  lancar: (etapa: Etapa, fonte: number) => void;
  podeLancar: boolean;
  ocupado: boolean;
  naFila: (etapa: Etapa, fonte: number) => number | undefined;
  /** Testes: força a lista do celular (no app vale o aparelho decidido ao abrir). */
  celular?: boolean;
}

type Fonte = PorFonte[number];

function Celula({ f, c, p }: { f: Fonte; c: ColunaMatriz; p: Props }) {
  const x = numeros(f, c.etapa);
  const falta = x.pend + x.desat;
  const nome = f.rotulo_curto;
  if (!x.total)
    return (
      <span className="text-faint" title={`${c.titulo}: nada a fazer em ${nome}`}>
        —
      </span>
    );
  if (!falta)
    return (
      <span
        className={clsx("inline-flex items-center gap-1", x.erros ? "text-warn" : "text-ok")}
        title={`${c.titulo}: ${num(x.feito)} de ${num(x.total)} em ${nome}` + (x.erros ? ` (${num(x.erros)} com erro)` : "")}
      >
        <Check className="size-3.5" aria-label="em dia" />
        {!!x.erros && <span className="text-[0.6875rem] tabular-nums">{num(x.erros)}</span>}
      </span>
    );
  const fila = p.naFila(c.etapa, f.fonte_id);
  if (fila) return <NaFila id={fila} pequeno />;
  const dica = `${c.titulo}: ${num(x.feito)} de ${num(x.total)} em ${nome}; faltam ${num(falta)}` + (x.desat ? ` (${num(x.desat)} desatualizados)` : "");
  if (!p.podeLancar || c.semBotao)
    return (
      <span className="tabular-nums text-accent" title={dica}>
        {num(falta)}
      </span>
    );
  return (
    <button
      type="button"
      className="inline-flex items-center gap-1 rounded-md border border-accent/45 bg-accent/10 px-1.5 py-0.5 text-xs tabular-nums text-accent hover:bg-accent/20 disabled:opacity-50"
      disabled={p.ocupado}
      title={`${dica}. Clique para ${LINHA[c.etapa].verbo?.toLowerCase() ?? "rodar"} só nesta fonte.`}
      aria-label={`${LINHA[c.etapa].verbo ?? "Rodar"} ${num(falta)} em ${nome} (${c.titulo})`}
      onClick={() => p.lancar(c.etapa, f.fonte_id)}
    >
      <Play className="size-3" /> {num(falta)}
    </button>
  );
}

function NomeFonte({ f, p, comoBotao = true }: { f: Fonte; p: Props; comoBotao?: boolean }) {
  const dica = f.rotulo_detalhe ? `${f.rotulo_curto}\n${f.rotulo_detalhe}` : f.rotulo_curto;
  const conteudo = (
    <>
      <span className="mt-1 size-2 shrink-0 rounded-full" style={{ background: corDaFonte(p.opcoes, f.fonte_id) }} />
      <span className="min-w-0">
        {/* inteiro, quebrando a linha: o fim (a conta) é o que distingue */}
        <span className="block wrap-anywhere">{f.rotulo_curto}</span>
        {f.rotulo_detalhe && <span className="block truncate text-[0.6875rem] text-faint">{cortarNoMeio(f.rotulo_detalhe, 40)}</span>}
      </span>
    </>
  );
  return comoBotao ? (
    <button
      type="button"
      className="flex min-w-0 items-start gap-1.5 text-left hover:text-accent"
      title={`${dica}\nVer só esta fonte`}
      onClick={() => p.escolher(f.fonte_id)}
    >
      {conteudo}
    </button>
  ) : (
    <span className="flex min-w-0 items-start gap-1.5 text-left" title={dica}>
      {conteudo}
    </span>
  );
}

/** Etapas com algo a fazer na fonte (o resumo da linha no celular). */
const pendencias = (f: Fonte, colunas: ColunaMatriz[]) =>
  colunas.filter((c) => {
    const x = numeros(f, c.etapa);
    return x.pend + x.desat > 0;
  }).length;

function Lista(p: Props) {
  const [aberta, setAberta] = useState<number | null>(null);
  return (
    <ul className="card divide-y divide-border" aria-label="Etapas por fonte">
      {p.fontes.map((f) => {
        const abre = aberta === f.fonte_id;
        const n = pendencias(f, p.colunas);
        return (
          <li key={f.fonte_id}>
            <button
              type="button"
              className="flex min-h-11 w-full items-center gap-2 px-3 py-2 text-left text-sm"
              aria-expanded={abre}
              onClick={() => setAberta(abre ? null : f.fonte_id)}
            >
              <span className="min-w-0 flex-1">
                <NomeFonte f={f} p={p} comoBotao={false} />
              </span>
              {n ? (
                <span className="chip shrink-0 border-accent/50 text-xs text-accent">{n === 1 ? "1 etapa" : `${n} etapas`}</span>
              ) : (
                <Check className="size-4 shrink-0 text-ok" aria-label="em dia" />
              )}
              <ChevronDown className={clsx("size-4 shrink-0 text-faint transition", abre && "rotate-180")} />
            </button>
            {abre && (
              <div className="space-y-2 px-3 pb-3">
                {p.colunas.map((c) => {
                  const x = numeros(f, c.etapa);
                  return (
                    <div key={c.etapa} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 text-xs">
                      <span className="truncate">
                        <span className="text-faint">{c.n}</span> {c.titulo}
                      </span>
                      <span className="justify-self-end">
                        <Celula f={f} c={c} p={p} />
                      </span>
                      {x.total > 0 && (
                        <div className="col-span-2 flex items-center gap-2 text-faint">
                          <div className="w-24 shrink-0">
                            <Barra feito={x.feito} total={x.total} />
                          </div>
                          <span className="tabular-nums">
                            {num(x.feito)} de {num(x.total)}
                          </span>
                        </div>
                      )}
                    </div>
                  );
                })}
                <button type="button" className="btn mt-1 w-full justify-center text-xs" onClick={() => p.escolher(f.fonte_id)}>
                  Ver só esta fonte
                </button>
              </div>
            )}
          </li>
        );
      })}
    </ul>
  );
}

export function MatrizFontes(p: Props) {
  if (p.celular ?? APARELHO === "celular") return <Lista {...p} />;
  return (
    <section className="card overflow-x-auto">
      <table className="w-full border-collapse text-sm" aria-label="Etapas por fonte">
        <thead>
          <tr className="border-b border-border text-xs text-muted">
            <th className="sticky left-0 z-[1] bg-surface px-3 py-2 text-left align-bottom font-semibold">Fonte</th>
            {p.colunas.map((c) => (
              <th key={c.etapa} className="whitespace-nowrap px-1.5 py-2 text-center align-bottom font-semibold" title={c.titulo} scope="col">
                <span className="block text-faint">{c.n}</span> {c.curto}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {p.fontes.map((f) => (
            <tr key={f.fonte_id} className="border-b border-border last:border-0">
              <th scope="row" className="sticky left-0 z-[1] w-56 max-w-56 bg-surface px-3 py-2 text-left text-xs font-normal">
                <NomeFonte f={f} p={p} />
              </th>
              {p.colunas.map((c) => (
                <td key={c.etapa} className="whitespace-nowrap px-1.5 py-2 text-center">
                  <Celula f={f} c={c} p={p} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
