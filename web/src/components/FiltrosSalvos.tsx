import clsx from "clsx";
import { Bookmark, BookmarkPlus, Check, Globe, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useCaso } from "@/lib/caso";
import { CHAVES, type Filtros, mesmosFiltros, salvoParaTexto, salvosDoCaso } from "@/lib/filtros";
import { travada, usePreferencia } from "@/lib/preferencias";

/** Filtros salvos com nome, na barra de filtros (Explorador, Painel e Rede usam os mesmos). Ficam com o usuário,
 *  em todos os aparelhos; o que cita coisas de um caso (conta, conversa, pessoa, fonte, marcador) só aparece nele. */
export default function FiltrosSalvos({ filtros, set }: { filtros: Filtros; set: (p: Partial<Filtros>) => void }) {
  const { caso } = useCaso();
  const [lista, setLista] = usePreferencia("filtros.salvos");
  const [aberto, setAberto] = useState(false);
  const [nome, setNome] = useState("");
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!aberto) return;
    const fora = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setAberto(false);
    document.addEventListener("mousedown", fora);
    return () => document.removeEventListener("mousedown", fora);
  }, [aberto]);

  const salvos = salvosDoCaso(lista, caso?.slug);
  const atual = salvos.find((s) => mesmosFiltros(s.filtros, filtros));
  const temFiltro = CHAVES.some((k) => k !== "modo" && filtros[k]);
  const preso = travada("filtros.salvos");

  const aplicar = (f: Filtros) => {
    set(Object.fromEntries(CHAVES.map((k) => [k, f[k]])));
    setAberto(false);
  };
  const salvar = () => {
    const texto = salvoParaTexto(nome, filtros, caso?.slug ?? "");
    if (!texto) return;
    // Mesmo nome no mesmo alcance (este caso ou todos) substitui o anterior.
    const [alcance, novo] = texto.split("|");
    setLista([...lista.filter((x) => !x.startsWith(`${alcance}|${novo}|`)), texto].slice(-100));
    setNome("");
  };

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        className={clsx("btn", (aberto || atual) && "border-accent text-accent")}
        onClick={() => setAberto((a) => !a)}
        title={atual ? `Filtro salvo: ${atual.nome}` : "Filtros salvos com nome"}
        aria-expanded={aberto}
      >
        <Bookmark className={clsx("size-4", atual && "fill-current")} />
        <span className="k-so-pc max-w-40 truncate">{atual ? atual.nome : "Salvos"}</span>
      </button>
      {aberto && (
        <div className="fade-in absolute right-0 top-full z-30 mt-1 w-80 max-w-[calc(100vw-2rem)] rounded-xl border border-border bg-surface p-2 shadow-xl">
          {salvos.length === 0 ? (
            <div className="px-2 py-3 text-xs text-faint">
              Nenhum filtro salvo{caso ? " para este caso" : ""}. Monte os filtros e dê um nome abaixo para voltar a eles com um clique.
            </div>
          ) : (
            <ul className="max-h-72 overflow-y-auto">
              {salvos.map((s) => (
                <li key={s.texto} className="group flex items-center gap-1 rounded-lg hover:bg-surface-2">
                  <button
                    type="button"
                    className="flex min-w-0 flex-1 items-center gap-2 px-2 py-1.5 text-left text-sm"
                    onClick={() => aplicar(s.filtros)}
                    title={s.caso ? "Usa coisas deste caso: só aparece nele" : "Vale em todos os casos"}
                  >
                    {s === atual ? <Check className="size-3.5 shrink-0 text-accent" /> : <span className="size-3.5 shrink-0" />}
                    <span className="min-w-0 flex-1 truncate">{s.nome}</span>
                    {!s.caso && <Globe className="size-3 shrink-0 text-faint" aria-label="em todos os casos" />}
                  </button>
                  {!preso && (
                    <button
                      type="button"
                      className="rounded p-1.5 text-faint opacity-60 hover:text-danger group-hover:opacity-100"
                      onClick={() => setLista(lista.filter((x) => x !== s.texto))}
                      title="Apagar este filtro salvo"
                      aria-label={`Apagar ${s.nome}`}
                    >
                      <Trash2 className="size-3.5" />
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
          {!preso && (
            <form
              className="mt-2 flex gap-1.5 border-t border-border pt-2"
              onSubmit={(e) => {
                e.preventDefault();
                salvar();
              }}
            >
              <input
                className="input min-w-0 flex-1 py-1 text-sm"
                placeholder={temFiltro ? "Nome para os filtros atuais" : "Escolha filtros para salvar"}
                disabled={!temFiltro}
                maxLength={60}
                value={nome}
                onChange={(e) => setNome(e.target.value)}
                aria-label="Nome do filtro"
              />
              <button type="submit" className="btn btn-primary px-2 py-1 text-xs" disabled={!temFiltro || !nome.trim()}>
                <BookmarkPlus className="size-3.5" /> Salvar
              </button>
            </form>
          )}
        </div>
      )}
    </div>
  );
}
