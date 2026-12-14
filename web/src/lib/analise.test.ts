import { describe, expect, it } from "vitest";
import {
  blocoCarregado,
  distancia,
  guardarArranjo,
  juntarPaginas,
  lerArranjo,
  limitarColunas,
  PAINEIS,
  paineisNovos,
  paginasEntre,
  recolocar,
  vizinho,
} from "./analise";

describe("arranjo da mesa", () => {
  const arranjo = {
    grid: { root: { type: "branch", data: [] }, width: 1000, height: 600, orientation: "HORIZONTAL" },
    panels: Object.fromEntries(PAINEIS.map((id) => [id, { id, contentComponent: "painel", tabComponent: "aba", title: "x", params: { a: 1 } }])),
    activeGroup: "1",
  };

  it("guarda em pedaços sem título nem componentes e lê de volta com eles", () => {
    const partes = guardarArranjo(arranjo);
    expect(partes.length).toBeGreaterThan(0);
    expect(partes.every((p) => p.length <= 1800)).toBe(true);
    expect(partes.join("")).not.toContain("contentComponent");
    const lido = lerArranjo(partes, (id) => `T ${id}`) as typeof arranjo;
    expect(lido.activeGroup).toBe("1");
    expect(lido.panels["ver.texto"]).toEqual({ id: "ver.texto", contentComponent: "painel", tabComponent: "aba", title: "T ver.texto" });
  });

  it("recusa arranjo vazio, corrompido ou com painéis de outra versão", () => {
    expect(lerArranjo([], String)).toBeNull();
    expect(lerArranjo(["{nada"], String)).toBeNull();
    expect(lerArranjo(guardarArranjo({ ...arranjo, panels: {} }), String)).toBeNull();
    const comOutro = { ...arranjo, panels: { ...arranjo.panels, novo: { id: "novo" } } };
    expect(lerArranjo(guardarArranjo(comOutro), String)).toBeNull();
    expect(PAINEIS.length).toBe(new Set(PAINEIS).size);
  });

  it("arranjo de antes de um painel novo é lido, e o novo entra ao lado de um vizinho do grupo dele", () => {
    const semRotina = { ...arranjo, panels: { ...arranjo.panels } };
    delete (semRotina.panels as Record<string, unknown>).rotina;
    const lido = lerArranjo(guardarArranjo(semRotina), String) as typeof arranjo;
    expect(Object.keys(lido.panels)).not.toContain("rotina");
    expect(paineisNovos(Object.keys(lido.panels))).toEqual([{ id: "rotina", vizinho: "tabela" }]);
    expect(paineisNovos(PAINEIS)).toEqual([]);
    expect(paineisNovos(PAINEIS.filter((id) => !id.startsWith("ver."))).every((p) => p.vizinho === undefined)).toBe(true);
  });
});

describe("galeria", () => {
  it("setas andam na grade e param na borda", () => {
    // 3 colunas, 8 células: linhas [0 1 2] [3 4 5] [6 7]
    expect(vizinho(-1, "direita", 3, 8)).toBe(0);
    expect(vizinho(1, "direita", 3, 8)).toBe(2);
    expect(vizinho(0, "esquerda", 3, 8)).toBe(0);
    expect(vizinho(1, "abaixo", 3, 8)).toBe(4);
    expect(vizinho(4, "acima", 3, 8)).toBe(1);
    expect(vizinho(1, "acima", 3, 8)).toBe(1);
    expect(vizinho(5, "abaixo", 3, 8)).toBe(7); // a linha de baixo é mais curta: vai para a última
    expect(vizinho(7, "abaixo", 3, 8)).toBe(7);
    expect(vizinho(7, "direita", 3, 8)).toBe(7);
    expect(vizinho(0, "abaixo", 3, 0)).toBe(-1);
  });

  it("colunas ficam entre 2 e 20", () => {
    expect(limitarColunas(1)).toBe(2);
    expect(limitarColunas(7.4)).toBe(7);
    expect(limitarColunas(99)).toBe(20);
  });
});

describe("janelas esparsas", () => {
  it("páginas que cobrem a faixa, dentro do resultado", () => {
    expect(paginasEntre(-50, 250, 200, 1000)).toEqual([0, 1]);
    expect(paginasEntre(4950, 5100, 200, 5010)).toEqual([24, 25]);
    expect(paginasEntre(10, 5, 200, 1000)).toEqual([]);
    expect(paginasEntre(0, 10, 200, 0)).toEqual([]);
  });

  it("junta as pedidas e, passando do máximo, solta as mais longe", () => {
    const antes = [0, 1];
    expect(juntarPaginas(antes, [1], 30)).toBe(antes);
    expect(juntarPaginas(antes, [5], 30)).toEqual([5, 0, 1]);
    expect(juntarPaginas([0, 1, 2, 3], [10, 11], 4)).toEqual([10, 11, 3, 2]);
  });

  it("trecho carregado sem buracos em volta da linha", () => {
    const l = new Array<number | undefined>(10);
    [2, 3, 4, 7].forEach((i) => (l[i] = i));
    expect(blocoCarregado(l, 3)).toEqual([2, 5]);
    expect(blocoCarregado(l, 7)).toEqual([7, 8]);
    expect(blocoCarregado(l, 5)).toEqual([5, 5]);
    expect(blocoCarregado(l, -1)).toEqual([-1, -1]);
  });
});

describe("item que saiu do filtro com a mídia aberta", () => {
  it("volta à posição que tinha, e o seguinte continua sendo o que veio para o lugar dele", () => {
    expect(recolocar([1, 3, 4], 1, 2)).toEqual([1, 2, 3, 4]);
    expect(recolocar([], 0, 2)).toEqual([2]);
    expect(recolocar([1], 5, 2)).toEqual([1, 2]);
  });
});

describe("no mesmo momento", () => {
  it("distância até o item de partida", () => {
    expect([0, -40, 59, 180, -3599, 3900].map(distancia)).toEqual(["0", "−40 s", "+59 s", "+3 min", "−1 h 00", "+1 h 05"]);
  });
});
