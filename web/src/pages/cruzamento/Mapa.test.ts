import { describe, expect, it } from "vitest";
import { caber, type Caixa, larguraDoTexto, posicionarRotulos, posicoes, tamanhoDoNo } from "./Mapa";

const cobre = (a: Caixa, b: Caixa) => Math.abs(a.x - b.x) < (a.w + b.w) / 2 && Math.abs(a.y - b.y) < (a.h + b.h) / 2;

describe("mapa das fontes", () => {
  it.each([3, 4, 5, 6, 7, 8])("com %i fontes os rótulos não se cobrem nem cobrem as fontes", (n) => {
    const nos = posicoes(n);
    const linhas = nos.flatMap((de, i) => nos.slice(i + 1).map((ate) => ({ de, ate, texto: "888" })));
    const rotulos = posicionarRotulos(linhas, nos);
    const caixas = nos.map((p) => ({ ...p, ...tamanhoDoNo(n) }));
    rotulos.forEach((r, i) => {
      expect([...rotulos.slice(i + 1), ...caixas].filter((o) => cobre(r, o))).toEqual([]);
      expect(r.x - r.w / 2).toBeGreaterThanOrEqual(0);
      expect(r.x + r.w / 2).toBeLessThanOrEqual(640);
    });
    for (const c of caixas) expect(c.x - c.w / 2 >= 0 && c.x + c.w / 2 <= 640 && c.y - c.h / 2 >= 0 && c.y + c.h / 2 <= 320).toBe(true);
  });

  it("com quatro fontes nenhum rótulo fica no cruzamento das diagonais", () => {
    const nos = posicoes(4);
    const linhas = nos.flatMap((de, i) => nos.slice(i + 1).map((ate) => ({ de, ate, texto: "14" })));
    const centro = { x: 320, y: 160, w: 1, h: 1 };
    expect(posicionarRotulos(linhas, nos).filter((r) => cobre(r, centro))).toEqual([]);
  });

  it("nome em maiúsculas é cortado antes do mesmo em minúsculas, e o curto fica inteiro", () => {
    const nome = "Fulano Sintético de Tal";
    expect(caber("Celular A", 134)).toBe("Celular A");
    expect(larguraDoTexto(caber(nome.toUpperCase(), 134))).toBeLessThanOrEqual(134);
    expect(caber(nome.toUpperCase(), 134).length).toBeLessThan(caber(nome, 134).length);
  });
});
