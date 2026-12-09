import { describe, expect, it } from "vitest";
import { analisar, casaConsulta } from "./busca";
import casos from "./busca.casos.json";

describe("gramática da busca (a tabela de casos é a mesma do Python)", () => {
  for (const c of casos)
    it(JSON.stringify(c.q), () => {
      const r = analisar(c.q);
      expect(r.grupos).toEqual(c.grupos);
      expect(r.ignorados).toEqual(c.ignorados);
    });
});

describe("casaConsulta (o que conta como acerto na conversa)", () => {
  const casa = (texto: string, q: string) => casaConsulta(texto, analisar(q));
  it("sem acento, caixa e por começo de palavra", () => {
    expect(casa("Vou PAGAR amanhã", "pagamento OU amanha")).toBe(true);
    expect(casa("Vou pagar", "pag")).toBe(true);
  });
  it("frase inteira e em ordem; E exige todos", () => {
    expect(casa("o pacote chegou", '"pacote chegou"')).toBe(true);
    expect(casa("chegou o pacote", '"pacote chegou"')).toBe(false);
    expect(casa("pacote sem nada", "pacote chegou")).toBe(false);
  });
  it("negação exclui e consulta vazia não casa", () => {
    expect(casa("pacote chegou", "pacote NÃO chegou")).toBe(false);
    expect(casa("pacote partiu", "pacote -chegou")).toBe(true);
    expect(casa("qualquer coisa", "")).toBe(false);
  });
});
