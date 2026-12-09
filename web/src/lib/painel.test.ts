import { describe, expect, it } from "vitest";
import { alternar, comLargura, largura, mover, ordenar } from "./painel";

const itens = ["a", "b", "c", "d"].map((id) => ({ id }));

describe("painel em blocos", () => {
  it("ordena pela ordem guardada e deixa o que é novo no fim, na ordem do código", () => {
    expect(ordenar(itens, []).map((x) => x.id)).toEqual(["a", "b", "c", "d"]);
    expect(ordenar(itens, ["c", "a"]).map((x) => x.id)).toEqual(["c", "a", "b", "d"]);
    expect(ordenar(itens, ["x", "d"]).map((x) => x.id)).toEqual(["d", "a", "b", "c"]);
  });

  it("move dentro da aba sem mexer na ordem das outras", () => {
    const ordem = ["z1", "b", "z2"];
    const ids = ordenar(itens, ordem).map((x) => x.id); // b, a, c, d
    expect(ids).toEqual(["b", "a", "c", "d"]);
    const nova = mover(ordem, ids, "d", 0);
    expect(nova).toEqual(["z1", "z2", "d", "b", "a", "c"]);
    expect(ordenar(itens, nova).map((x) => x.id)).toEqual(["d", "b", "a", "c"]);
    // Destino fora da lista fica no limite.
    expect(mover([], ["a", "b"], "a", 9)).toEqual(["b", "a"]);
  });

  it("largura escolhida, padrão e valores inválidos", () => {
    expect(largura([], "a", 3)).toBe(3);
    expect(largura(["a=6", "b=2"], "a", 3)).toBe(6);
    expect(largura(["a=5"], "a", 3)).toBe(3);
    // "ab=2" não é a largura de "a".
    expect(largura(["ab=2"], "a", 4)).toBe(4);
    expect(comLargura(["a=6", "b=2"], "a", 4, 3)).toEqual(["b=2", "a=4"]);
    expect(comLargura(["a=6"], "a", 3, 3)).toEqual([]);
  });

  it("alterna presença numa lista", () => {
    expect(alternar(["a"], "b")).toEqual(["a", "b"]);
    expect(alternar(["a", "b"], "a")).toEqual(["b"]);
  });
});
