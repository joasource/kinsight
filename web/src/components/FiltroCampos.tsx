import clsx from "clsx";
import { Check, ChevronDown, Search } from "lucide-react";
import { useState } from "react";
import type { Estado } from "@/lib/filtros";
import { num } from "@/lib/format";
import { BotoesEstado } from "./BotoesEstado";

/** "a,b" (da URL) → ["a", "b"]. */
export const lerLista = (v?: string | null) => (v ? v.split(",").filter(Boolean) : []);
/** ["a", "b"] → "a,b"; vazio vira undefined (some da URL). */
export const juntarLista = (l: string[]) => (l.length ? l.join(",") : undefined);

export interface Opcao {
  /** "" é a opção padrão (nada no filtro): fica marcada quando não há valor. */
  v: string;
  rotulo: string;
  n?: number;
  dica?: string;
}

/** Seção do painel de filtros. No celular vira sanfona (fechada, a não ser que tenha filtro ativo). */
export function Secao({ titulo, ativos, onLimpar, children }: { titulo: string; ativos: number; onLimpar: () => void; children: React.ReactNode }) {
  const [aberta, setAberta] = useState(() => ativos > 0 || !window.matchMedia?.("(max-width: 900px)").matches);
  return (
    <section className="mb-3 flex break-inside-avoid flex-col gap-3 rounded-xl border border-border bg-surface p-3">
      <header className="flex items-center gap-2">
        <button type="button" className="flex min-w-0 flex-1 items-center gap-2 text-left" onClick={() => setAberta((a) => !a)} aria-expanded={aberta}>
          <ChevronDown className={clsx("size-4 shrink-0 text-faint transition", !aberta && "-rotate-90")} />
          <span className="text-sm font-semibold text-text">{titulo}</span>
          {ativos > 0 && <span className="rounded-full bg-accent/15 px-1.5 text-[0.6875rem] font-semibold text-accent">{ativos}</span>}
        </button>
        {ativos > 0 && (
          <button type="button" className="text-xs text-faint hover:text-danger" onClick={onLimpar}>
            limpar
          </button>
        )}
      </header>
      {aberta && <div className="flex flex-col gap-3">{children}</div>}
    </section>
  );
}

/** Um filtro: rótulo, o que vale quando nada está marcado e a explicação ao passar o mouse. */
export function Campo({ rotulo, dica, vazio, children }: { rotulo: string; dica?: string; vazio?: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5" title={dica}>
      <div className="flex items-baseline gap-2">
        <span className="label">{rotulo}</span>
        {vazio && <span className="text-[0.6875rem] text-faint">{vazio}</span>}
      </div>
      {children}
    </div>
  );
}

/** Valores em E e NÃO das opções (o clique na opção é o OU); sem ``e``, só o NÃO. */
export type Estados = { e?: string[]; nao: string[]; onMarcar: (v: string, estado: Estado) => void };

/** Opções à vista, em botões. ``unico``: só uma por vez (clicar na marcada desmarca); senão, quantas quiser
 * (qualquer uma delas vale). */
export function Opcoes({
  opcoes,
  valor,
  onChange,
  unico,
  estados,
}: {
  opcoes: Opcao[];
  valor: string[];
  onChange: (v: string[]) => void;
  unico?: boolean;
  estados?: Estados;
}) {
  const clicar = (v: string) => {
    if (estados) return estados.onMarcar(v, "ou");
    if (v === "") return onChange([]);
    if (unico) return onChange(valor.includes(v) ? [] : [v]);
    onChange(valor.includes(v) ? valor.filter((x) => x !== v) : [...valor, v]);
  };
  return (
    <div className="flex flex-wrap gap-1.5" role="group">
      {opcoes.map((o) => {
        const on = o.v === "" ? !valor.length : valor.includes(o.v);
        const exigido = !!estados?.e?.includes(o.v);
        const excluido = !!estados?.nao.includes(o.v);
        const botao = (
          <button
            key={o.v}
            type="button"
            aria-pressed={on}
            title={o.dica}
            onClick={() => clicar(o.v)}
            className={clsx(
              "inline-flex max-w-full items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs transition",
              excluido
                ? "border-danger bg-danger/10 font-medium text-danger line-through"
                : on || exigido
                  ? "border-accent bg-accent/15 font-medium text-accent"
                  : "border-border bg-surface-2 text-muted hover:border-border-strong hover:text-text",
            )}
          >
            {!unico && (
              <span className={clsx("grid size-3.5 shrink-0 place-items-center rounded border", on ? "border-accent bg-accent" : "border-border-strong")}>
                {on && <Check className="size-2.5 text-surface" strokeWidth={3.5} />}
              </span>
            )}
            <span className="truncate">{o.rotulo}</span>
            {o.n !== undefined && <span className={clsx("tabular-nums", on ? "text-accent/80" : "text-faint")}>{num(o.n)}</span>}
          </button>
        );
        if (!estados) return botao;
        return (
          <span key={o.v} className="group inline-flex max-w-full items-center gap-0.5">
            {botao}
            <BotoesEstado
              rotulo={o.rotulo}
              e={exigido}
              nao={excluido}
              onE={estados.e && (() => estados.onMarcar(o.v, "e"))}
              onNao={() => estados.onMarcar(o.v, "nao")}
            />
          </span>
        );
      })}
    </div>
  );
}

/** Lista longa (categorias, marcadores): busca + caixas de marcar; as marcadas ficam em cima. Até 8 opções, vira
 * botões como as outras. */
export function ListaMarcar({
  opcoes,
  valor,
  onChange,
  buscar,
  estados,
}: {
  opcoes: Opcao[];
  valor: string[];
  onChange: (v: string[]) => void;
  buscar: string;
  estados?: Estados;
}) {
  const [q, setQ] = useState("");
  if (opcoes.length <= 8) return <Opcoes opcoes={opcoes} valor={valor} onChange={onChange} estados={estados} />;
  const marcado = (v: string) => valor.includes(v) || !!estados?.e?.includes(v) || !!estados?.nao.includes(v);
  const norm = (s: string) => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
  const visiveis = opcoes.filter((o) => marcado(o.v) || norm(o.rotulo).includes(norm(q))).sort((a, b) => Number(marcado(b.v)) - Number(marcado(a.v)));
  return (
    <div className="rounded-lg border border-border bg-surface-2/60">
      <div className="relative border-b border-border">
        <Search className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-faint" />
        <input className="w-full bg-transparent py-1.5 pl-8 pr-2 text-xs outline-none" placeholder={buscar} value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      <div className="max-h-44 overflow-y-auto p-1">
        {visiveis.map((o) => {
          const on = valor.includes(o.v);
          const excluido = !!estados?.nao.includes(o.v);
          const linha = (
            <label key={o.v} title={o.dica} className="flex min-w-0 flex-1 cursor-pointer items-center gap-2 rounded-md px-2 py-1 text-xs hover:bg-surface-3">
              <input
                type="checkbox"
                className="accent-[var(--accent)]"
                checked={on}
                onChange={() => (estados ? estados.onMarcar(o.v, "ou") : onChange(on ? valor.filter((x) => x !== o.v) : [...valor, o.v]))}
              />
              <span className={clsx("min-w-0 flex-1 truncate", excluido ? "text-danger line-through" : on ? "font-medium text-text" : "text-muted")}>
                {o.rotulo}
              </span>
              {o.n !== undefined && <span className="tabular-nums text-faint">{num(o.n)}</span>}
            </label>
          );
          if (!estados) return linha;
          return (
            <div key={o.v} className="group flex items-center gap-1 pr-1">
              {linha}
              <BotoesEstado
                rotulo={o.rotulo}
                e={!!estados.e?.includes(o.v)}
                nao={excluido}
                onE={estados.e && (() => estados.onMarcar(o.v, "e"))}
                onNao={() => estados.onMarcar(o.v, "nao")}
              />
            </div>
          );
        })}
        {!visiveis.length && <p className="px-2 py-1.5 text-xs text-faint">Nada com “{q}”.</p>}
      </div>
    </div>
  );
}

/** Faixa numérica (de–até), em dois campos. */
export function Faixa({
  de,
  ate,
  onDe,
  onAte,
  min,
  max,
  phDe,
  phAte,
}: {
  de?: string;
  ate?: string;
  onDe: (v: string) => void;
  onAte: (v: string) => void;
  min?: number;
  max?: number;
  phDe: string;
  phAte: string;
}) {
  return (
    <div className="flex items-center gap-1.5">
      <input
        className="input w-full"
        type="number"
        inputMode="numeric"
        min={min}
        max={max}
        placeholder={phDe}
        value={de ?? ""}
        onChange={(e) => onDe(e.target.value)}
      />
      <span className="text-xs text-faint">a</span>
      <input
        className="input w-full"
        type="number"
        inputMode="numeric"
        min={min}
        max={max}
        placeholder={phAte}
        value={ate ?? ""}
        onChange={(e) => onAte(e.target.value)}
      />
    </div>
  );
}
