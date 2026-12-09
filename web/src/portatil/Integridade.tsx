import type { ManifestoPacote } from "./manifesto";

export default function Integridade({ m }: { m: ManifestoPacote }) {
  return (
    <div className="mx-auto max-w-4xl space-y-4">
      <h1 className="text-xl font-semibold tracking-tight">Integridade e custódia</h1>

      {m.copias_divergentes > 0 && (
        <div className="card border-warn p-4 text-sm" role="alert">
          {m.copias_divergentes} arquivo(s) copiado(s) com SHA-256 diferente do registrado no arquivo de origem (detalhes no <code>manifesto.json</code>).
        </div>
      )}

      <section className="card p-4 text-sm">
        <h2 className="font-semibold">Origem dos dados</h2>
        <ul className="mt-2 divide-y divide-border">
          {m.fontes.map((f) => (
            <li key={f.id} className="py-2">
              <div className="font-medium">{f.rotulo || `fonte #${f.id}`}</div>
              <div className="break-all text-xs text-muted">{f.sha256 ? `SHA-256 do arquivo de origem: ${f.sha256}` : "sem SHA-256 registrado"}</div>
            </li>
          ))}
        </ul>
        {m.aparelhos.length > 0 && (
          <p className="mt-3 text-xs text-muted">
            Aparelhos: {m.aparelhos.map((a) => [a.fabricante, a.modelo].filter(Boolean).join(" ") || a.nome || `#${a.fonte_id}`).join(" · ")}
          </p>
        )}
      </section>
    </div>
  );
}
