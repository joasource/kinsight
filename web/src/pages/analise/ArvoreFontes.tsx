import { useVirtualizer } from "@tanstack/react-virtual";
import clsx from "clsx";
import { ChevronDown, ChevronRight, Database, FileArchive, Folder, RotateCcw } from "lucide-react";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type Dispatch, type KeyboardEvent, type SetStateAction } from "react";
import type { Pastas } from "@/api/types";
import { corDaFonte } from "@/components/FontesChips";
import { Erro } from "@/components/ui";
import { nomeFonte, useFontes } from "@/lib/fontes";
import { num } from "@/lib/format";
import {
  abrirEmCadeia,
  abrirMarcadas,
  alternarNo,
  converterRecorte,
  lerPastas,
  linhasDaArvore,
  montarArvore,
  type EstadoArvore,
  type Linha,
  type Recorte,
} from "@/lib/pastas";
import { definir, usePreferencias } from "@/lib/preferencias";

// Aba Fontes da Análise: a árvore de pastas de cada fonte, como a árvore de Evidências do IPED. A seta abre e fecha; o
// clique no nome liga ou desliga o filtro (várias pastas somam). Só há pastas com itens do caso.

const ALTURA = 28;
const icone = (nome: string) =>
  /\.(zip|tar|tgz|gz)$/i.test(nome) ? FileArchive : /\.(db|sqlite|sqlite3|sqlitedb|storedata|mbox)$/i.test(nome) ? Database : Folder;

export function ArvoreFontes({
  dados,
  erro,
  filtros,
  set,
  estado,
  setEstado,
}: {
  dados: Pastas | undefined;
  erro: unknown;
  filtros: Recorte;
  set: (p: Recorte) => void;
  estado: EstadoArvore;
  setEstado: Dispatch<SetStateAction<EstadoArvore>>;
}) {
  const subpastas = usePreferencias()["analise.pastas.subpastas"];
  const { lista, porId, fora } = useFontes();
  const foras = useMemo(() => new Set(fora.map((f) => f.id)), [fora]);
  const raizes = useMemo(() => {
    if (!dados) return [];
    // As ativas, na ordem de sempre; a que está fora do caso só entra escolhida pelo filtro (o servidor a devolve).
    const ids = [...lista.map((f) => f.id), ...dados.fontes.map((f) => f.fonte_id).filter((id) => foras.has(id))];
    return montarArvore(dados.fontes, ids, lerPastas(filtros.pastas));
  }, [dados, lista, foras, filtros.pastas]);
  const linhas = useMemo(() => linhasDaArvore(raizes, estado.abertos, filtros, subpastas), [raizes, estado.abertos, filtros, subpastas]);
  useEffect(() => setEstado((e) => abrirMarcadas(e, filtros.pastas)), [filtros.pastas, setEstado]);

  const caixa = useRef<HTMLDivElement>(null);
  const virt = useVirtualizer({ count: linhas.length, getScrollElement: () => caixa.current, estimateSize: () => ALTURA, overscan: 10 });
  const itens = virt.getVirtualItems();

  // Uma linha só no caminho do Tab (as setas andam entre elas); se ela saiu do trecho desenhado, a primeira à vista.
  const [foco, setFoco] = useState("");
  const iFoco = Math.max(
    linhas.findIndex((l) => l.chave === foco),
    0,
  );
  const iTab = itens.some((v) => v.index === iFoco) ? iFoco : (itens[0]?.index ?? 0);
  const aFocar = useRef<number | null>(null);
  useLayoutEffect(() => {
    if (aFocar.current == null) return;
    const el = caixa.current?.querySelector<HTMLElement>(`[data-index="${aFocar.current}"]`);
    if (!el) return;
    aFocar.current = null;
    el.focus();
  });
  const irPara = (i: number) => {
    const l = linhas[i];
    if (!l) return;
    setFoco(l.chave);
    aFocar.current = i;
    virt.scrollToIndex(i);
    // já desenhada: o foco não espera outro desenho (que não vem se a linha é a mesma)
    caixa.current?.querySelector<HTMLElement>(`[data-index="${i}"]`)?.focus();
  };

  const abrirOuFechar = (l: Linha) =>
    setEstado((e) => {
      const abertos = new Set(e.abertos);
      if (l.aberto) abertos.delete(l.chave);
      else for (const c of abrirEmCadeia(l.fonte, l.no)) abertos.add(c);
      return { ...e, abertos };
    });
  const alternar = (l: Linha) => set(alternarNo(filtros, l.fonte, l.pasta, subpastas, foras.has(l.fonte)));

  const teclado = (e: KeyboardEvent, l: Linha, i: number) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const acoes: Record<string, () => void> = {
      ArrowDown: () => irPara(i + 1),
      ArrowUp: () => irPara(i - 1),
      Home: () => irPara(0),
      End: () => irPara(linhas.length - 1),
      ArrowRight: () => (l.temFilhos && !l.aberto ? abrirOuFechar(l) : l.aberto ? irPara(i + 1) : undefined),
      ArrowLeft: () => (l.aberto ? abrirOuFechar(l) : irPara(l.pai)),
      Enter: () => alternar(l),
      " ": () => alternar(l),
    };
    const acao = acoes[e.key];
    if (!acao) return;
    // preventDefault: o despachante dos atalhos da página (lib/atalhos.ts) deixa a tecla com a árvore
    e.preventDefault();
    e.stopPropagation();
    acao();
  };

  const temSelecao = !!filtros.fontes || !!filtros.pastas;
  return (
    <div className="absolute inset-0 flex flex-col">
      <div
        className="flex shrink-0 flex-wrap items-center justify-between gap-x-2 gap-y-1 border-b border-border px-3 py-1.5 text-xs"
        title="Só aparecem pastas com itens do caso, contados no resultado atual. Clicar no nome soma a pasta; clicar de novo tira."
      >
        <label className="flex items-center gap-1.5">
          <input
            type="checkbox"
            checked={subpastas}
            onChange={(e) => {
              definir("analise.pastas.subpastas", e.target.checked);
              if (temSelecao) set(converterRecorte(filtros, e.target.checked, foras));
            }}
          />
          Incluir subpastas
        </label>
        {temSelecao && (
          <button type="button" className="btn btn-ghost px-1.5 py-0.5 text-xs" onClick={() => set({ fontes: undefined, pastas: undefined })}>
            <RotateCcw className="size-3" /> Limpar seleção
          </button>
        )}
      </div>
      {!!erro && (
        <div className="p-3">
          <Erro erro={erro} />
        </div>
      )}
      {!dados && !erro && <div className="px-3 py-2 text-xs text-faint">Carregando…</div>}
      <div ref={caixa} className="min-h-0 flex-1 overflow-auto py-1">
        <div role="tree" aria-label="Pastas das fontes" aria-multiselectable className="relative" style={{ height: virt.getTotalSize() }}>
          {itens.map((v) => {
            const l = linhas[v.index];
            if (!l) return null;
            const raiz = l.nivel === 1;
            const fonte = porId.get(l.fonte);
            const nome = raiz ? nomeFonte(fonte, l.fonte) : l.nome;
            const Icone = icone(l.nome);
            return (
              <div
                key={l.chave}
                data-index={v.index}
                role="treeitem"
                aria-level={l.nivel}
                aria-expanded={l.temFilhos ? l.aberto : undefined}
                aria-selected={l.marcado}
                tabIndex={v.index === iTab ? 0 : -1}
                title={raiz ? fonte?.caminho : l.pasta.slice(0, -1)}
                onClick={() => {
                  setFoco(l.chave);
                  alternar(l);
                }}
                onKeyDown={(e) => teclado(e, l, v.index)}
                // mais larga que a coluna quando o nome não cabe (rola na horizontal); o fundo é opaco para a contagem,
                // presa à direita, não se misturar ao nome que passa por baixo
                className={clsx(
                  "absolute left-0 top-0 flex w-max min-w-full cursor-pointer select-none items-center gap-1.5 whitespace-nowrap text-[0.8125rem]",
                  l.marcado
                    ? "bg-[color-mix(in_srgb,var(--accent)_14%,var(--surface))] font-medium text-accent"
                    : clsx("bg-surface hover:bg-surface-2", l.n === 0 && "text-faint"),
                )}
                // o recuo para de crescer nos caminhos muito fundos, para o nome e a contagem não sumirem
                style={{ height: ALTURA, transform: `translateY(${v.start}px)`, paddingLeft: 2 + Math.min(l.nivel - 1, 12) * 10 }}
              >
                <span
                  aria-hidden
                  data-seta={l.temFilhos || undefined}
                  className="flex size-5 shrink-0 items-center justify-center text-faint"
                  onClick={(e) => {
                    if (!l.temFilhos) return;
                    e.stopPropagation();
                    setFoco(l.chave);
                    abrirOuFechar(l);
                  }}
                >
                  {l.temFilhos && (l.aberto ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />)}
                </span>
                {raiz ? (
                  <span aria-hidden className="size-2.5 shrink-0 rounded-[3px]" style={{ background: corDaFonte(lista, l.fonte) }} />
                ) : (
                  <Icone aria-hidden className="size-3.5 shrink-0 text-faint" />
                )}
                <span className={clsx("flex-1", raiz && "font-semibold")}>{nome}</span>
                <span
                  className={clsx("sticky right-0 self-stretch bg-inherit pl-1 pr-2 text-xs leading-7 tabular-nums", l.marcado ? "text-accent" : "text-faint")}
                >
                  ({num(l.n)})
                </span>
              </div>
            );
          })}
        </div>
      </div>
      {dados?.sem_busca && (
        <p className="shrink-0 border-t border-border px-3 py-1.5 text-[0.6875rem] leading-snug text-faint">
          Contagens sem a busca por significado (só ela não entra).
        </p>
      )}
    </div>
  );
}
