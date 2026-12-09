// Confere uma resposta do servidor emulado contra o modelo da API (`web/openapi.json`), como o `conferir()` do servidor real nos
// testes: campo obrigatório ausente, tipo errado, valor fora do enum e campo que o modelo não tem (`extra="forbid"`) são erros.
// Só o que o OpenAPI do pydantic usa (ref, anyOf, enum, type, properties, required, items, additionalProperties).
import openapi from "../../../openapi.json";

type Esquema = {
  $ref?: string;
  anyOf?: Esquema[];
  allOf?: Esquema[];
  enum?: unknown[];
  const?: unknown;
  type?: string;
  properties?: Record<string, Esquema>;
  required?: string[];
  items?: Esquema;
  additionalProperties?: boolean | Esquema;
};

const ESQUEMAS = (openapi as unknown as { components: { schemas: Record<string, Esquema> } }).components.schemas;

function conferir(valor: unknown, e: Esquema, caminho: string, erros: string[]): void {
  if (e.$ref) {
    const nome = e.$ref.split("/").pop()!;
    const alvo = ESQUEMAS[nome];
    if (!alvo) return void erros.push(`${caminho}: modelo ${nome} não existe`);
    return conferir(valor, alvo, caminho, erros);
  }
  if (e.allOf) return e.allOf.forEach((x) => conferir(valor, x, caminho, erros));
  if (e.anyOf) {
    const tentativas = e.anyOf.map((x) => {
      const m: string[] = [];
      conferir(valor, x, caminho, m);
      return m;
    });
    if (!tentativas.some((m) => m.length === 0)) erros.push(`${caminho}: nenhuma alternativa serve (${tentativas.map((m) => m[0]).join(" | ")})`);
    return;
  }
  if (e.const !== undefined) return void (valor !== e.const && erros.push(`${caminho}: esperado ${JSON.stringify(e.const)}`));
  if (e.enum) return void (!e.enum.includes(valor) && erros.push(`${caminho}: ${JSON.stringify(valor)} fora do enum`));
  switch (e.type) {
    case "null":
      return void (valor !== null && erros.push(`${caminho}: esperado null`));
    case "string":
      return void (typeof valor !== "string" && erros.push(`${caminho}: esperado texto, veio ${JSON.stringify(valor)}`));
    case "boolean":
      return void (typeof valor !== "boolean" && erros.push(`${caminho}: esperado booleano, veio ${JSON.stringify(valor)}`));
    case "integer":
      return void (!Number.isInteger(valor) && erros.push(`${caminho}: esperado inteiro, veio ${JSON.stringify(valor)}`));
    case "number":
      return void (typeof valor !== "number" && erros.push(`${caminho}: esperado número, veio ${JSON.stringify(valor)}`));
    case "array":
      if (!Array.isArray(valor)) return void erros.push(`${caminho}: esperado lista`);
      if (e.items) valor.forEach((v, i) => conferir(v, e.items!, `${caminho}[${i}]`, erros));
      return;
    case "object": {
      if (valor === null || typeof valor !== "object" || Array.isArray(valor)) return void erros.push(`${caminho}: esperado objeto`);
      const o = valor as Record<string, unknown>;
      if (e.properties) {
        for (const k of e.required ?? []) if (!(k in o)) erros.push(`${caminho}.${k}: obrigatório ausente`);
        for (const [k, v] of Object.entries(o)) {
          if (!(k in e.properties)) erros.push(`${caminho}.${k}: campo que o modelo não tem`);
          else conferir(v, e.properties[k], `${caminho}.${k}`, erros);
        }
      } else if (typeof e.additionalProperties === "object") {
        for (const [k, v] of Object.entries(o)) conferir(v, e.additionalProperties, `${caminho}.${k}`, erros);
      }
      return;
    }
    default:
      return; // sem tipo (qualquer valor), como `dict[str, Any]`
  }
}

/** Erros da resposta contra o modelo `nome` de `components.schemas` (lista vazia = confere). */
export function errosDoContrato(nome: string, valor: unknown): string[] {
  const erros: string[] = [];
  conferir(valor, { $ref: `#/components/schemas/${nome}` }, nome, erros);
  return erros;
}
