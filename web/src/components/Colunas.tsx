import clsx from "clsx";
import { ArrowDown, ArrowUp, ChevronDown, ChevronUp, Columns3, Eye, EyeOff, Lock, RotateCcw } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { CHAVES_LISTAS, definir, mudadas, travada, usePreferencias, voltarPadrao } from "@/lib/preferencias";

// Colunas do Explorador: quais aparecem e em que ordem, e a ordenação com que a lista abre. Preferência do usuário
// (lib/preferencias.ts, chaves listas.explorador.*). A caixa de seleção fica sempre primeiro e o conteúdo não se
// esconde; no celular cada item vira cartão e a ordem não se aplica (só o que está escondido).

export const COLUNAS_EXPLORADOR = [
  { id: "data", rotulo: "Data e hora" },
  { id: "conversa", rotulo: "Conversa e conta" },
  { id: "conteudo", rotulo: "Conteúdo", fixa: true },
  { id: "selos", rotulo: "Selos (tipo, duração, relevância, situação)" },
] as const;

/** Partes do conteúdo que dá para esconder (não mudam de lugar). */
export const PARTES_EXPLORADOR = [
  { id: "resumo", rotulo: "Resumo da IA" },
  { id: "etiquetas", rotulo: "Marcadores e nota do analista" },
] as const;

export const ORDENS_EXPLORADOR = { ts: "Data", duracao: "Duração", confianca: "Confiança", ocorrencias: "Ocorrências", llm: "Relevância (IA)" } as const;
export type OrdemExplorador = keyof typeof ORDENS_EXPLORADOR;

/** Colunas na ordem escolhida, o que está escondido e a ordenação ao abrir. */
export function useColunasExplorador() {
  const v = usePreferencias();
  const ordem = v["listas.explorador.colunas"];
  const ocultas = new Set(v["listas.explorador.ocultas"]);
  const padrao = COLUNAS_EXPLORADOR.map((c) => c.id as string);
  // Coluna que a pessoa nunca ordenou (ou nova numa versão) vai para o fim.
  const pos = (id: string) => (ordem.includes(id) ? ordem.indexOf(id) : 100 + padrao.indexOf(id));
  const colunas = [...COLUNAS_EXPLORADOR].sort((a, b) => pos(a.id) - pos(b.id));
  const [campo, dir] = v["listas.explorador.ordenacao"].split(":") as [OrdemExplorador, "asc" | "desc"];
  return {
    colunas,
    oculta: (id: string) => ocultas.has(id) && id !== "conteudo",
    /** Posição da coluna na linha (CSS order), na ordem escolhida. */
    lugar: (id: string) => colunas.findIndex((c) => c.id === id),
    ordenacao: { campo, dir },
  };
}

/** Editor das colunas, partes e ordenação padrão (no botão Colunas do Explorador e em Personalizar). */
export function EditorColunasExplorador() {
  const { colunas, oculta, ordenacao } = useColunasExplorador();
  const v = usePreferencias();
  const preso = CHAVES_LISTAS.some((k) => k.startsWith("listas.explorador.") && travada(k));
  const ocultas = v["listas.explorador.ocultas"];
  const alternar = (id: string) => definir("listas.explorador.ocultas", ocultas.includes(id) ? ocultas.filter((x) => x !== id) : [...ocultas, id]);
  const mover = (i: number, d: number) => {
    const ids = colunas.map((c) => c.id as string);
    [ids[i], ids[i + d]] = [ids[i + d], ids[i]];
    definir("listas.explorador.colunas", ids);
  };
  const ordenar = (campo: string, dir: string) => definir("listas.explorador.ordenacao", `${campo}:${dir}`);

  return (
    <div className={clsx("grid grid-cols-[minmax(0,1fr)] gap-3", preso && "pointer-events-none opacity-50")}>
      {preso && (
        <div className="flex items-center gap-1 text-xs text-warn">
          <Lock className="size-3" /> definido pelo administrador
        </div>
      )}
      <div>
        <div className="label mb-1">Colunas</div>
        <ul className="grid grid-cols-[minmax(0,1fr)] gap-0.5">
          {colunas.map((c, i) => {
            const fixa = "fixa" in c && c.fixa;
            const esc = !fixa && oculta(c.id);
            return (
              <li key={c.id} className="flex items-center gap-1 rounded-lg px-1 py-0.5 hover:bg-surface-2">
                <span className={clsx("min-w-0 flex-1 truncate text-sm", esc && "text-faint line-through")}>{c.rotulo}</span>
                <button
                  type="button"
                  className="rounded p-1 text-faint hover:text-text disabled:opacity-30"
                  disabled={i === 0}
                  onClick={() => mover(i, -1)}
                  aria-label={`Subir ${c.rotulo}`}
                  title="Mais para a esquerda"
                >
                  <ChevronUp className="size-3.5" />
                </button>
                <button
                  type="button"
                  className="rounded p-1 text-faint hover:text-text disabled:opacity-30"
                  disabled={i === colunas.length - 1}
                  onClick={() => mover(i, 1)}
                  aria-label={`Descer ${c.rotulo}`}
                  title="Mais para a direita"
                >
                  <ChevronDown className="size-3.5" />
                </button>
                <button
                  type="button"
                  className="rounded p-1 text-faint hover:text-text disabled:opacity-30"
                  disabled={fixa}
                  onClick={() => alternar(c.id)}
                  aria-label={esc ? `Mostrar ${c.rotulo}` : `Esconder ${c.rotulo}`}
                  title={fixa ? "Sempre à vista" : esc ? "Mostrar" : "Esconder"}
                >
                  {esc ? <EyeOff className="size-3.5" /> : <Eye className="size-3.5" />}
                </button>
              </li>
            );
          })}
        </ul>
      </div>
      <div>
        <div className="label mb-1">Dentro do conteúdo</div>
        {PARTES_EXPLORADOR.map((p) => (
          <label key={p.id} className="flex cursor-pointer items-center gap-2 rounded-lg px-1 py-1 text-sm hover:bg-surface-2">
            <input type="checkbox" className="accent-[var(--accent)]" checked={!oculta(p.id)} onChange={() => alternar(p.id)} />
            {p.rotulo}
          </label>
        ))}
      </div>
      <div>
        <div className="label mb-1">Ordenação ao abrir</div>
        <div className="flex items-center gap-1.5">
          <select
            className="input min-w-0 flex-1 py-1 text-sm"
            value={ordenacao.campo}
            onChange={(e) => ordenar(e.target.value, ordenacao.dir)}
            aria-label="Ordenação ao abrir"
          >
            {Object.entries(ORDENS_EXPLORADOR).map(([k, r]) => (
              <option key={k} value={k}>
                {r}
              </option>
            ))}
          </select>
          <button
            type="button"
            className="btn px-2 py-1 text-xs"
            onClick={() => ordenar(ordenacao.campo, ordenacao.dir === "asc" ? "desc" : "asc")}
            title="Inverter"
          >
            {ordenacao.dir === "asc" ? <ArrowUp className="size-3.5" /> : <ArrowDown className="size-3.5" />}
            {ordenacao.dir === "asc" ? "crescente" : "decrescente"}
          </button>
        </div>
      </div>
    </div>
  );
}

const CHAVES_EXPLORADOR = CHAVES_LISTAS.filter((k) => k.startsWith("listas.explorador."));

/** Botão Colunas da barra do Explorador. */
export function BotaoColunas() {
  usePreferencias(); // para o "Padrão" acompanhar
  const [aberto, setAberto] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!aberto) return;
    const fora = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setAberto(false);
    document.addEventListener("mousedown", fora);
    return () => document.removeEventListener("mousedown", fora);
  }, [aberto]);
  const mudou = mudadas().some((k) => CHAVES_EXPLORADOR.includes(k));
  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        className={clsx("btn px-2 py-1 text-xs", (aberto || mudou) && "border-accent text-accent")}
        onClick={() => setAberto((a) => !a)}
        aria-expanded={aberto}
        title="Escolher colunas e a ordenação com que a lista abre"
      >
        <Columns3 className="size-3.5" /> Colunas
      </button>
      {aberto && (
        <div className="fade-in absolute right-0 top-full z-30 mt-1 w-80 max-w-[calc(100vw-2rem)] rounded-xl border border-border bg-surface p-3 shadow-xl">
          <EditorColunasExplorador />
          <div className="mt-3 flex items-center justify-between gap-2 border-t border-border pt-2 text-xs text-faint">
            Vale em todos os seus aparelhos.
            <button type="button" className="btn btn-ghost px-2 py-1 text-xs" disabled={!mudou} onClick={() => voltarPadrao(CHAVES_EXPLORADOR)}>
              <RotateCcw className="size-3.5" /> Padrão
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
