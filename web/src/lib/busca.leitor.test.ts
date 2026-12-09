// O leitor exportado (JS puro, sem módulos) porta a gramática de busca.ts em js/00-busca.js. Aqui o texto da parte é executado como o
// navegador o faz e conferido contra a mesma tabela de casos, e contra o TS nas marcas do destaque.
import { describe, expect, it } from "vitest";
import { marcasTermos, termosBusca } from "./busca";
import casos from "./busca.casos.json";

const fonte = Object.values(
  import.meta.glob("../../../src/kinsight/export/leitor/js/00-busca.js", { query: "?raw", import: "default", eager: true }),
)[0] as string;
const leitor = new Function(
  `${fonte}; return { analisar, casadorBusca, termosBusca, marcasTermos, vizinhaMaisProxima, recortarJanela, janelaAoRedor, estenderJanela, limitesJanela };`,
)() as {
  analisar: (q: string) => unknown;
  casadorBusca: (q: string) => ((t: string) => boolean) | null;
  termosBusca: (q: string) => string[];
  marcasTermos: (t: string, termos: string[]) => [number, number][];
  vizinhaMaisProxima: (ids: number[], ref: number, presente: (i: number) => boolean) => number | null;
  recortarJanela: (pos: number[], a: number, b: number, minimo: number) => [number, number];
  janelaAoRedor: (pos: number[], k: number, lado: number) => [number, number];
  estenderJanela: (pos: number[], pa: number, pb: number, dir: number, passo: number, maximo: number) => [number, number];
  limitesJanela: (pos: number[], total: number, pa: number, pb: number) => [number, number];
};

describe("leitor: gramática igual à do servidor", () => {
  for (const c of casos)
    it(JSON.stringify(c.q), () => {
      expect(leitor.analisar(c.q)).toEqual({ grupos: c.grupos, ignorados: c.ignorados });
    });
});

describe("leitor: casador e destaque", () => {
  const casa = (q: string, t: string) => leitor.casadorBusca(q)!(t);
  it("acento, começo de palavra e E", () => {
    expect(casa("joao entreg", "João vai ENTREGAR amanhã")).toBe(true);
    expect(casa("joao pix", "João vai entregar")).toBe(false);
  });
  it("frase, OU e negação", () => {
    expect(casa('"vou entregar"', "eu vou entregar hoje")).toBe(true);
    expect(casa('"vou entregar"', "vou hoje entregar")).toBe(false);
    expect(casa('pix OU "vou entregar"', "mandei o pix")).toBe(true);
    expect(casa("pix NÃO boleto", "pix e boleto")).toBe(false);
    expect(casa("pix -boleto", "só o pix")).toBe(true);
  });
  it("busca vazia não restringe", () => {
    expect(leitor.casadorBusca("a")).toBeNull();
    expect(leitor.casadorBusca("")).toBeNull();
  });
  it("destaque igual ao do TS", () => {
    for (const [q, t] of [
      ["joao entreg", "João vai ENTREGAR amanhã, joão."],
      ['"vou entregar" -boleto', "Eu vou, entregar? vou entregar!"],
      ["cafe", "Café com cafeína e CAFÉ"],
    ]) {
      expect(leitor.termosBusca(q)).toEqual(termosBusca(q));
      expect(leitor.marcasTermos(t, leitor.termosBusca(q))).toEqual(marcasTermos(t, termosBusca(q)));
    }
  });
});

describe("leitor: âncora ao trocar o nível", () => {
  const ids = [1, 2, 3, 4, 5, 6];
  const fica =
    (...v: number[]) =>
    (i: number) =>
      v.includes(i);
  it("o próprio item, se ficou", () => expect(leitor.vizinhaMaisProxima(ids, 3, fica(1, 3, 6))).toBe(3));
  it("a vizinha mais próxima", () => expect(leitor.vizinhaMaisProxima(ids, 3, fica(1, 6))).toBe(1));
  it("empate escolhe a seguinte", () => expect(leitor.vizinhaMaisProxima(ids, 3, fica(2, 4))).toBe(4));
  it("nada ficou ou referência desconhecida", () => {
    expect(leitor.vizinhaMaisProxima(ids, 3, fica())).toBeNull();
    expect(leitor.vizinhaMaisProxima(ids, 99, fica(1))).toBeNull();
  });
});

describe("leitor: janela de desenho da conversa", () => {
  const todos = Array.from({ length: 1000 }, (_, i) => i);
  const pares = todos.filter((i) => i % 2 === 0); // filtro que esconde os ímpares
  it("recorta pelos índices da conversa, contando só o que aparece", () => {
    expect(leitor.recortarJanela(pares, 100, 200, 10)).toEqual([50, 100]);
  });
  it("abre para os lados até o mínimo quando o filtro deixou pouco dentro", () => {
    const poucos = [5, 400, 401, 900];
    expect(leitor.recortarJanela(poucos, 300, 310, 3)).toEqual([0, 3]);
    expect(leitor.recortarJanela(poucos, 0, 1, 3)).toEqual([0, 3]);
    expect(leitor.recortarJanela(poucos, 950, 990, 3)).toEqual([1, 4]);
    expect(leitor.recortarJanela([1, 2], 0, 0, 300)).toEqual([0, 2]);
    expect(leitor.recortarJanela([], 0, 10, 300)).toEqual([0, 0]);
  });
  it("centra no item pedido, ou no que vem depois dele se ele não aparece", () => {
    expect(leitor.janelaAoRedor(todos, 500, 250)).toEqual([250, 751]);
    expect(leitor.janelaAoRedor(pares, 501, 10)).toEqual([241, 262]);
    expect(leitor.janelaAoRedor(todos, 3, 250)).toEqual([0, 254]);
    expect(leitor.janelaAoRedor(todos, 999, 250)).toEqual([749, 1000]);
    expect(leitor.janelaAoRedor(todos, -1, 5)).toEqual([0, 6]);
  });
  it("estende na ponta e solta a outra ao passar do máximo", () => {
    expect(leitor.estenderJanela(todos, 100, 600, 1, 300, 1500)).toEqual([100, 900]);
    expect(leitor.estenderJanela(todos, 100, 1300, 1, 300, 1500)).toEqual([100, 1000]);
    expect(leitor.estenderJanela(todos, 0, 1000, 1, 300, 1500)).toEqual([0, 1000]);
    expect(leitor.estenderJanela(todos, 400, 1000, -1, 300, 600)).toEqual([100, 700]);
    expect(leitor.estenderJanela(todos, 100, 300, -1, 300, 1500)).toEqual([0, 300]);
  });
  it("volta aos limites em índices da conversa, que sobrevivem a mudar o filtro", () => {
    expect(leitor.limitesJanela(pares, 1000, 10, 20)).toEqual([20, 40]);
    expect(leitor.limitesJanela(pares, 1000, 0, 500)).toEqual([0, 1000]);
    expect(leitor.limitesJanela(pares, 1000, 490, 500)).toEqual([980, 1000]);
  });
});
