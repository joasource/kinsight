import clsx from "clsx";
import { History, Search, X } from "lucide-react";
import { useRef, useState } from "react";
import { useCaso } from "@/lib/caso";
import { comBusca, historicoDo, semHistorico } from "@/lib/historico";
import { travada, usePreferencia } from "@/lib/preferencias";

/** Caixa de busca da barra de filtros com o histórico do caso (como no IPED): abre ao entrar com a caixa vazia ou
 *  com ↓; ↑ ↓ escolhem, Enter usa, Esc fecha. Guarda a busca ao teclar Enter, ao sair da caixa e ao escolher uma
 *  do histórico. */
export function CaixaBusca({
  valor,
  onValor,
  onEnter,
  placeholder,
  title,
}: {
  valor: string;
  onValor: (v: string, agora?: boolean) => void;
  /** Enter na caixa; devolver true = já tratou (ex.: abriu o item pelo número) e não guarda no histórico. */
  onEnter?: () => Promise<boolean>;
  placeholder: string;
  title?: string;
}) {
  const { caso } = useCaso();
  const slug = caso?.slug ?? "";
  const [lista, setLista] = usePreferencia("busca.historico");
  const [aberto, setAberto] = useState(false);
  const [ativo, setAtivo] = useState(-1);
  const input = useRef<HTMLInputElement>(null);
  const preso = travada("busca.historico");

  const todos = historicoDo(lista, slug);
  const filtro = valor.trim().toLowerCase();
  const itens = aberto ? (filtro && ativo < 0 ? todos.filter((t) => t.toLowerCase().includes(filtro) && t.toLowerCase() !== filtro) : todos) : [];
  const guardar = (t: string) => {
    if (preso || !slug) return;
    const nova = comBusca(lista, slug, t);
    if (nova) setLista(nova);
  };
  const usar = (t: string) => {
    onValor(t, true);
    guardar(t);
    setAberto(false);
    setAtivo(-1);
  };

  return (
    <div className="relative">
      <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-faint" />
      <input
        ref={input}
        className="input w-full pl-9"
        data-atalho="busca"
        placeholder={placeholder}
        title={title}
        value={valor}
        role="combobox"
        aria-expanded={itens.length > 0}
        aria-autocomplete="list"
        onChange={(e) => {
          onValor(e.target.value);
          setAtivo(-1);
        }}
        onFocus={() => !valor && setAberto(true)}
        onClick={() => !valor && setAberto(true)}
        onBlur={() => {
          setAberto(false);
          setAtivo(-1);
          guardar(valor);
        }}
        onKeyDown={async (e) => {
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            if (!aberto) {
              if (e.key === "ArrowDown" && todos.length) {
                e.preventDefault();
                setAberto(true);
              }
              return;
            }
            if (!itens.length) return;
            e.preventDefault();
            const d = e.key === "ArrowDown" ? 1 : -1;
            setAtivo((a) => Math.max(-1, Math.min(itens.length - 1, a + d)));
          } else if (e.key === "Escape" && aberto) {
            e.preventDefault();
            e.stopPropagation();
            setAberto(false);
            setAtivo(-1);
          } else if (e.key === "Enter") {
            if (aberto && ativo >= 0 && itens[ativo]) {
              e.preventDefault();
              usar(itens[ativo]);
              return;
            }
            setAberto(false);
            if (!(await onEnter?.())) {
              onValor(valor, true);
              guardar(valor);
            }
          }
        }}
      />
      {itens.length > 0 && (
        <div
          className="fade-in absolute left-0 right-0 top-full z-30 mt-1 rounded-xl border border-border bg-surface p-1 shadow-xl"
          role="listbox"
          aria-label="Buscas anteriores"
        >
          <div className="flex items-center gap-1.5 px-2 pb-1 pt-0.5 text-[0.6875rem] uppercase tracking-wider text-faint">
            <History className="size-3" /> Buscas anteriores neste caso
            {!preso && (
              <button
                type="button"
                className="ml-auto rounded px-1 normal-case tracking-normal hover:text-danger"
                onMouseDown={(e) => {
                  e.preventDefault();
                  setLista(semHistorico(lista, slug));
                  setAberto(false);
                }}
              >
                Limpar histórico
              </button>
            )}
          </div>
          <ul className="max-h-72 overflow-y-auto">
            {itens.map((t, i) => (
              <li key={t} role="option" aria-selected={i === ativo}>
                <div className={clsx("group flex items-center rounded-lg", i === ativo ? "bg-accent-soft text-accent" : "hover:bg-surface-2")}>
                  <button
                    type="button"
                    className="min-w-0 flex-1 truncate px-2 py-1 text-left text-sm"
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => usar(t)}
                  >
                    {t}
                  </button>
                  {!preso && (
                    <button
                      type="button"
                      className="rounded p-1 text-faint opacity-0 hover:text-danger group-hover:opacity-100"
                      onMouseDown={(e) => e.preventDefault()}
                      onClick={() => setLista(lista.filter((x) => x !== `${slug}|${t}`))}
                      aria-label={`Tirar “${t}” do histórico`}
                      title="Tirar do histórico"
                    >
                      <X className="size-3.5" />
                    </button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
