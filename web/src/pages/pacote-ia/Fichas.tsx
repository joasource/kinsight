import clsx from "clsx";

/** Opções como botões que se ligam e desligam (várias ao mesmo tempo). */
export function Fichas<T extends string | number>({
  opcoes,
  valor,
  onChange,
  rotulo,
}: {
  opcoes: { valor: T; rotulo: string; dica?: string }[];
  valor: T[];
  onChange: (v: T[]) => void;
  rotulo: string;
}) {
  return (
    <div className="flex flex-wrap gap-1.5" role="group" aria-label={rotulo}>
      {opcoes.map((o) => {
        const ligada = valor.includes(o.valor);
        return (
          <button
            key={String(o.valor)}
            type="button"
            title={o.dica}
            aria-pressed={ligada}
            className={clsx("chip", ligada && "border-accent bg-accent-soft text-accent")}
            onClick={() => onChange(ligada ? valor.filter((x) => x !== o.valor) : [...valor, o.valor])}
          >
            {o.rotulo}
          </button>
        );
      })}
    </div>
  );
}
