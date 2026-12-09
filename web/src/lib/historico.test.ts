import { describe, expect, it } from "vitest";
import { comBusca, historicoDo, POR_CASO, semHistorico } from "./historico";

describe("histórico da busca", () => {
  it("guarda a mais nova no fim, sem repetir, separado por caso", () => {
    let l: string[] = [];
    for (const t of ["pix", "obra", "pix"]) l = comBusca(l, "caso-x", t) ?? l;
    l = comBusca(l, "outro", "carro") ?? l;
    expect(historicoDo(l, "caso-x")).toEqual(["pix", "obra"]);
    expect(historicoDo(l, "outro")).toEqual(["carro"]);
    expect(comBusca(l, "outro", "carro")).toBeNull(); // já é a última
    expect(comBusca(l, "caso-x", " a ")).toBeNull(); // curta demais
    expect(historicoDo(semHistorico(l, "caso-x"), "caso-x")).toEqual([]);
  });

  it("limita cada caso e o total", () => {
    let l: string[] = [];
    for (let i = 0; i < POR_CASO + 5; i++) l = comBusca(l, "a", `termo ${i}`)!;
    expect(historicoDo(l, "a")).toHaveLength(POR_CASO);
    expect(historicoDo(l, "a")[0]).toBe(`termo ${POR_CASO + 4}`);
    for (const c of ["b", "c", "d", "e"]) for (let i = 0; i < POR_CASO; i++) l = comBusca(l, c, `t ${i}`)!;
    expect(l.length).toBeLessThanOrEqual(200);
  });
});
