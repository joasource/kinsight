// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from "vitest";
import { buscaRostoAoVivo, definirAoVivoParaTeste, notasDaConsulta, notasDoFiltro, responderAoVivo, usarFetchOriginal, type BuscaLocal } from "./aoVivo";

const busca = (id: number, itens: [number, number][]): BuscaLocal => ({
  id,
  origem: "rosto",
  rosto_id: id * 10,
  grupo_id: null,
  minimo: 0.45,
  motivo: null,
  criado_em: "2026-01-01T00:00:00Z",
  cortado: false,
  resultados: itens.map(([item, s], k) => ({ rosto_id: 100 + k, anexo_id: 500 + k, item_id: item, grupo_id: null, similaridade: s })),
});

describe("busca de rosto ao vivo", () => {
  beforeEach(() =>
    definirAoVivoParaTeste(true, [
      busca(1, [
        [7, 0.8],
        [8, 0.5],
        [7, 0.6],
      ]),
      busca(2, [
        [7, 0.7],
        [9, 0.9],
      ]),
    ]),
  );

  it("ao menos um: o melhor par de cada item", () => {
    const n = notasDoFiltro([1, 2], []);
    expect([...n.entries()].sort()).toEqual([
      [7, 0.8],
      [8, 0.5],
      [9, 0.9],
    ]);
  });

  it("todos: só o item que tem todas as buscas, com o pior dos melhores", () => {
    expect([...notasDoFiltro([], [1, 2]).entries()]).toEqual([[7, 0.7]]);
  });

  it("lê o filtro da URL e ignora busca desconhecida", () => {
    expect(notasDaConsulta(new URLSearchParams(""))).toBeNull();
    expect(notasDaConsulta(new URLSearchParams("rostos=99"))?.size).toBe(0);
    expect(notasDaConsulta(new URLSearchParams("e_rostos=1,2"))?.get(7)).toBe(0.7);
  });

  it("sem servidor local não responde nada", async () => {
    definirAoVivoParaTeste(false);
    expect(buscaRostoAoVivo()).toBe(false);
    expect(await responderAoVivo("GET", "/rostos/buscas", new URLSearchParams(), {})).toBeUndefined();
  });

  it("foto nova: uma busca por rosto escolhido, pelo número da foto e com o rosto contado a partir de zero", async () => {
    const pedidos: unknown[] = [];
    usarFetchOriginal((async (_url: unknown, init?: RequestInit) => {
      pedidos.push(JSON.parse(String(init?.body)));
      return new Response(JSON.stringify({ resultados: [], cortado: false }));
    }) as typeof fetch);
    definirAoVivoParaTeste(true);
    const r = await responderAoVivo("POST", "/rostos/filtro", new URLSearchParams(), { foto: { sha256: "f1", nome: "a.jpg", seqs: [1, 3] }, minimo: 0.5 });
    expect(pedidos).toEqual([
      { foto: "f1", seqs: [0], minimo: 0.5, motivo: null },
      { foto: "f1", seqs: [2], minimo: 0.5, motivo: null },
    ]);
    expect((r?.corpo as { itens: { origem: string; descricao: string }[] }).itens).toMatchObject([
      { origem: "foto", descricao: "a.jpg" },
      { origem: "foto", descricao: "a.jpg" },
    ]);
    definirAoVivoParaTeste(true, [
      { id: 1, origem: "rosto", rosto_id: 1, grupo_id: null, minimo: 0.35, motivo: null, criado_em: "", cortado: false, resultados: [] },
      { id: 2, origem: "rosto", rosto_id: 2, grupo_id: null, minimo: 0.35, motivo: null, criado_em: "", cortado: false, resultados: [] },
    ]);
  });

  it("lista as buscas da sessão e a referência do filtro", async () => {
    const l = await responderAoVivo("GET", "/rostos/buscas", new URLSearchParams(), {});
    expect((l?.corpo as { itens: { id: number }[] }).itens.map((i) => i.id)).toEqual([2, 1]);
    const f = await responderAoVivo("GET", "/rostos/filtro", new URLSearchParams("ids=1,5"), {});
    expect(f?.corpo).toMatchObject({ faltam: [5] });
  });
});
