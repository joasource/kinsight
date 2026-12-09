import type { JsonSchemaProp, Operacao } from "@/api/types";
import { CampoCaminho } from "./Caminho";

/** Tipo efetivo de uma propriedade (resolve "anyOf: [X, null]" dos campos opcionais). */
function efetivo(p: JsonSchemaProp): JsonSchemaProp {
  if (p.anyOf) {
    const x = p.anyOf.find((a) => a.type !== "null") ?? {};
    return { ...x, ...p, type: x.type, formato: p.formato ?? x.formato, extensoes: p.extensoes ?? x.extensoes };
  }
  return p;
}

export function valoresPadrao(op: Operacao, ocultos: string[] = []): Record<string, unknown> {
  const v: Record<string, unknown> = {};
  for (const [k, p] of Object.entries(op.schema.properties ?? {})) {
    if (!ocultos.includes(k) && p.default !== undefined) v[k] = p.default;
  }
  return v;
}

/**
 * Formulário gerado a partir do JSON Schema dos parâmetros de uma operação.
 * Caminhos ganham o seletor de pastas do servidor; booleanos viram chave.
 */
export default function SchemaForm({
  op,
  valores,
  onChange,
  ocultos = [],
}: {
  op: Operacao;
  valores: Record<string, unknown>;
  onChange: (v: Record<string, unknown>) => void;
  ocultos?: string[];
}) {
  const props = Object.entries(op.schema.properties ?? {}).filter(([k]) => !ocultos.includes(k));
  const req = op.schema.required ?? [];
  const set = (k: string, v: unknown) => onChange({ ...valores, [k]: v });
  if (!props.length) return null;
  return (
    <div className="space-y-4">
      {props.map(([k, bruto]) => {
        const p = efetivo(bruto);
        const rotulo = (
          <div className="mb-1.5 flex items-baseline gap-1.5 text-sm font-medium">
            {p.title ?? k}
            {!req.includes(k) && <span className="text-xs font-normal text-faint">opcional</span>}
          </div>
        );
        const ajuda = p.description && <div className="mt-1 text-xs text-muted">{p.description}</div>;
        if (p.type === "boolean") {
          return (
            <label key={k} className="flex cursor-pointer items-start gap-3">
              <input type="checkbox" className="mt-1 size-4 accent-[var(--accent)]" checked={!!valores[k]} onChange={(e) => set(k, e.target.checked)} />
              <div>
                <div className="text-sm font-medium">{p.title ?? k}</div>
                {ajuda}
              </div>
            </label>
          );
        }
        if (p.formato === "arquivo" || p.formato === "diretorio") {
          return (
            <div key={k}>
              {rotulo}
              <CampoCaminho modo={p.formato} valor={(valores[k] as string) ?? ""} onChange={(v) => set(k, v || null)} extensoes={p.extensoes} />
              {ajuda}
            </div>
          );
        }
        if (p.enum) {
          return (
            <div key={k}>
              {rotulo}
              <select className="input w-full" value={(valores[k] as string) ?? ""} onChange={(e) => set(k, e.target.value)}>
                {p.enum.map((o) => (
                  <option key={o}>{o}</option>
                ))}
              </select>
              {ajuda}
            </div>
          );
        }
        const numero = p.type === "integer" || p.type === "number";
        return (
          <div key={k}>
            {rotulo}
            <input
              className="input w-full"
              type={numero ? "number" : "text"}
              step={p.type === "number" ? "any" : 1}
              min={p.minimum}
              max={p.maximum}
              value={(valores[k] as string | number | undefined) ?? ""}
              onChange={(e) => set(k, e.target.value === "" ? null : numero ? Number(e.target.value) : e.target.value)}
            />
            {ajuda}
          </div>
        );
      })}
    </div>
  );
}
