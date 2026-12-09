import clsx from "clsx";
import { ChevronDown, ChevronLeft, ChevronRight, RefreshCw, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { CaixasEmail, FioEmail } from "@/api/types";
import { MenuMarcadores } from "@/components/AcoesLote";
import { num } from "@/lib/format";

/** Categorias do Gmail que viram aba. "Compras" (do Takeout) e rótulos ficam só na lateral. */
const ABAS = ["Principal", "Promoções", "Social", "Atualizações", "Fóruns"] as const;

/** Abas que existem: só quando o recorte tem categorias do Gmail (Apple e UFDR não têm: nenhuma aba). */
export function abasDe(caixas: CaixasEmail | undefined): { nome: string; n: number }[] {
  if (!caixas) return [];
  const cat = new Map(caixas.categorias.map((c) => [c.nome, c.n]));
  if (!ABAS.some((a) => a !== "Principal" && cat.has(a)) && !cat.has("Pessoal")) return [];
  // cada e-mail tem uma categoria só: o Principal é o que não está nas outras (Pessoal ou sem categoria)
  const fora = caixas.categorias.filter((c) => c.nome !== "Pessoal").reduce((s, c) => s + c.n, 0);
  return ABAS.filter((a) => a === "Principal" || cat.has(a)).map((a) => ({
    nome: a,
    n: a === "Principal" ? Math.max(0, caixas.total - fora) : (cat.get(a) ?? 0),
  }));
}

type Selecao = "todos" | "nenhum" | "lidos" | "nao_lidos";

/** Barra de ferramentas da lista no PC: seleção com menu, atualizar, ações da seleção, "1–N de M" e setas; abaixo, as abas. */
export default function Barra({
  itens,
  sel,
  onSel,
  alvo,
  total,
  pagina,
  porPagina,
  onPagina,
  onAtualizar,
  atualizando,
  abas,
  aba,
  onAba,
  podeEditar,
}: {
  itens: FioEmail[];
  sel: ReadonlySet<string>;
  onSel: (s: Set<string>) => void;
  alvo: number[];
  total: number;
  pagina: number;
  porPagina: number;
  onPagina: (p: number) => void;
  onAtualizar: () => void;
  atualizando: boolean;
  abas: { nome: string; n: number }[];
  aba: string;
  onAba: (a: string) => void;
  podeEditar: boolean;
}) {
  const [menu, setMenu] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!menu) return;
    const fora = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setMenu(false);
    document.addEventListener("mousedown", fora);
    return () => document.removeEventListener("mousedown", fora);
  }, [menu]);
  const escolher = (como: Selecao) => {
    const f = como === "todos" ? itens : como === "lidos" ? itens.filter((x) => !x.nao_lido) : como === "nao_lidos" ? itens.filter((x) => x.nao_lido) : [];
    onSel(new Set(f.map((x) => x.fio)));
    setMenu(false);
  };
  const todos = itens.length > 0 && sel.size === itens.length;
  const ini = total ? pagina * porPagina + 1 : 0;
  const fim = Math.min(total, (pagina + 1) * porPagina);
  return (
    <div className="border-b border-border">
      <div className="flex items-center gap-1 px-3 py-1.5">
        <div ref={ref} className="relative flex items-center">
          <input
            type="checkbox"
            className="size-4 cursor-pointer accent-[var(--color-accent)]"
            checked={todos}
            ref={(e) => {
              if (e) e.indeterminate = sel.size > 0 && !todos;
            }}
            disabled={!podeEditar}
            onChange={(e) => {
              escolher(todos || sel.size ? "nenhum" : "todos");
              e.currentTarget.blur(); // foco num campo desligaria as teclas 1 a 0 dos marcadores
            }}
            aria-label="Selecionar todos os fios da página"
          />
          <button className="btn btn-ghost p-1" onClick={() => setMenu((m) => !m)} aria-expanded={menu} aria-label="Opções de seleção" disabled={!podeEditar}>
            <ChevronDown className="size-3.5" />
          </button>
          {menu && (
            <ul className="fade-in absolute left-0 top-full z-30 mt-1 w-40 rounded-xl border border-border bg-surface p-1 text-sm shadow-xl" role="menu">
              {(
                [
                  ["todos", "Todos"],
                  ["nenhum", "Nenhum"],
                  ["lidos", "Lidos"],
                  ["nao_lidos", "Não lidos"],
                ] as [Selecao, string][]
              ).map(([k, rotulo]) => (
                <li key={k}>
                  <button role="menuitem" className="w-full rounded-lg px-2 py-1.5 text-left hover:bg-surface-2" onClick={() => escolher(k)}>
                    {rotulo}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
        <button className="btn btn-ghost p-1.5" onClick={onAtualizar} aria-label="Atualizar" title="Atualizar a lista e as contagens">
          <RefreshCw className={clsx("size-4", atualizando && "animate-spin")} />
        </button>
        {sel.size > 0 && (
          <span className="ml-2 flex items-center gap-1.5 text-xs">
            <span className="chip border-accent text-accent">
              {num(sel.size)} {sel.size === 1 ? "selecionado" : "selecionados"}
              <button className="ml-1 opacity-70 hover:opacity-100" onClick={() => onSel(new Set())} aria-label="Limpar a seleção" title="Limpar a seleção">
                <X className="size-3" />
              </button>
            </span>
            <MenuMarcadores ids={alvo} dica="Põe ou tira marcadores da mensagem mais recente de cada fio selecionado" />
          </span>
        )}
        <span className="flex-1" />
        <span data-testid="emails-contagem" className="text-xs text-muted">
          {total ? `${num(ini)}–${num(fim)} de ${num(total)}` : "0 fios"}
        </span>
        <button className="btn btn-ghost p-1.5" onClick={() => onPagina(pagina - 1)} disabled={pagina <= 0} aria-label="Página anterior">
          <ChevronLeft className="size-4" />
        </button>
        <button className="btn btn-ghost p-1.5" onClick={() => onPagina(pagina + 1)} disabled={fim >= total} aria-label="Próxima página">
          <ChevronRight className="size-4" />
        </button>
      </div>
      {abas.length > 0 && (
        <div className="flex px-2" role="tablist" aria-label="Categorias do Gmail">
          {abas.map((a) => (
            <button
              key={a.nome}
              role="tab"
              aria-selected={aba === a.nome}
              onClick={() => onAba(aba === a.nome ? "" : a.nome)}
              className={clsx(
                "-mb-px flex items-center gap-2 border-b-[3px] px-5 py-2.5 text-sm transition",
                aba === a.nome ? "border-accent font-medium text-accent" : "border-transparent text-muted hover:bg-surface-3",
              )}
            >
              {a.nome}
              <span className="font-mono text-xs text-faint">{num(a.n)}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
