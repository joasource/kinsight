import clsx from "clsx";
import { Ban } from "lucide-react";

/** Os botões **E** ("tem que ter") e **⊘** ("não pode ter") de um valor de filtro; o clique no próprio valor é o OU.
 *  Sem ``onE``, só o ⊘ (campo em que o item tem um valor só). Dentro de um ``group``, aparecem ao passar o mouse, no foco
 *  do teclado ou quando ativos; em tela de toque ficam sempre à vista. Com ``recolhe`` (lista estreita), escondido não
 *  ocupa largura, para o nome do valor não ser cortado. */
export function BotoesEstado(p: { rotulo: string; e?: boolean; nao: boolean; onE?: () => void; onNao: () => void; recolhe?: boolean }) {
  const { rotulo, e, nao, onE, onNao, recolhe } = p;
  const base = "grid h-6 shrink-0 place-items-center overflow-hidden rounded text-[0.6875rem] font-bold transition focus-visible:opacity-100";
  const solto = clsx(
    "border-border text-faint opacity-0 hover:text-text group-focus-within:opacity-100 group-hover:opacity-100 [@media(hover:none)]:opacity-100",
    recolhe
      ? "w-0 group-focus-within:w-6 group-focus-within:border group-hover:w-6 group-hover:border [@media(hover:none)]:w-6 [@media(hover:none)]:border"
      : "w-6 border",
  );
  return (
    <span className="flex shrink-0 items-center gap-0.5">
      {onE && (
        <button
          type="button"
          className={clsx(base, e ? "w-6 border border-accent bg-accent text-surface" : solto)}
          onClick={onE}
          aria-pressed={!!e}
          aria-label={`Exigir ${rotulo}`}
          title="E: o item tem que ter"
        >
          E
        </button>
      )}
      <button
        type="button"
        className={clsx(base, nao ? "w-6 border border-danger bg-danger text-white" : solto)}
        onClick={onNao}
        aria-pressed={nao}
        aria-label={`Excluir ${rotulo}`}
        title="NÃO: o item não pode ter"
      >
        <Ban className="size-3.5" />
      </button>
    </span>
  );
}
