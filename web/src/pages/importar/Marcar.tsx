/** Um grupo do que importar agora; desmarcado, fica para depois. */
export function Marcar({ titulo, detalhe, marcado, onChange }: { titulo: string; detalhe: string; marcado: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="flex cursor-pointer items-start gap-3">
      <input
        type="checkbox"
        className="mt-1 size-4 accent-[var(--accent)]"
        aria-label={titulo}
        checked={marcado}
        onChange={(e) => onChange(e.target.checked)}
      />
      <div className="min-w-0">
        <div className="text-sm font-medium">{titulo}</div>
        <div className="text-xs text-muted">{detalhe}</div>
      </div>
    </label>
  );
}
