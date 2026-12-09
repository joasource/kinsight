import { describe, expect, it } from "vitest";
import { gravarLarguras, lerLarguras, montarGrade } from "./larguras";

const colunas = [
  { id: "data", largura: "8.5rem" },
  { id: "conversa", largura: "minmax(9rem, 1.2fr)" },
];

describe("larguras das colunas da Análise", () => {
  it("lê e grava a lista, limitando e ignorando o que não é número", () => {
    expect(lerLarguras(["conversa=300", "data=5", "x=abc", "tipo=9999"])).toEqual({ conversa: 300, data: 40, tipo: 2000 });
    expect(gravarLarguras({ data: 90, conversa: 300 })).toEqual(["conversa=300", "data=90"]);
  });

  it("sem ajuste usa as larguras do código", () => {
    expect(montarGrade(["4rem"], colunas, {})).toEqual({ grade: "4rem 8.5rem minmax(9rem, 1.2fr)", larguraMinima: "max(68rem, calc(4rem + 8.5rem + 9rem))" });
  });

  it("coluna ajustada vira px na grade e na largura mínima", () => {
    expect(montarGrade(["4rem"], colunas, { conversa: 500 })).toEqual({ grade: "4rem 8.5rem 500px", larguraMinima: "max(68rem, calc(4rem + 8.5rem + 500px))" });
  });
});
