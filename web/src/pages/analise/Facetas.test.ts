import { describe, expect, it } from "vitest";
import { alternar, comContagem } from "./Facetas";

describe("facetas da Análise", () => {
  it("põe a contagem do resultado nas opções do caso, com zero para as ausentes e as novas no fim", () => {
    const op = comContagem(
      [
        { valor: "audio", rotulo: "Áudio" },
        { valor: "texto", rotulo: "Texto" },
      ],
      new Map([
        ["texto", 7],
        ["video", 2],
      ]),
    );
    expect(op.map((o) => [o.valor, o.n])).toEqual([
      ["audio", 0],
      ["texto", 7],
      ["video", 2],
    ]);
  });

  it("sem contagem ainda, não mostra número", () => {
    expect(comContagem([{ valor: "a", rotulo: "A" }], undefined)[0].n).toBeUndefined();
  });

  it("clicar soma e tira a opção da lista do filtro", () => {
    expect(alternar(undefined, "a")).toBe("a");
    expect(alternar("a", "b")).toBe("a,b");
    expect(alternar("a,b", "a")).toBe("b");
    expect(alternar("a", "a")).toBeUndefined();
  });
});
