import { describe, expect, it } from "vitest";
import { type DadosMomento, emVolta, indiceDoItem, somarSegundos } from "./momento";
import fixture from "./momento.fixture.json";

// O mesmo caso de teste do servidor (tests/test_portatil_cruzamento.py): o pacote mostra o que está em volta como a interface.
describe("emVolta", () => {
  const d = fixture.dados as DadosMomento;
  for (const c of fixture.casos)
    it(c.nome, () => {
      const m = emVolta(d, indiceDoItem(d, c.centro), c.antes, c.depois, c.aproximados, c.limite);
      expect(m.linhas.map((k) => d.id[k])).toEqual(c.esperado.ids);
      expect(m.deltas).toEqual(c.esperado.deltas);
      expect([...m.aproximados].sort((a, b) => a - b)).toEqual(c.esperado.aproximados);
      expect(m.total).toBe(c.esperado.total);
      expect(m.cortado).toBe(c.esperado.cortado);
      expect(m.resumo).toEqual(c.esperado.resumo);
    });

  it("item sem horário (fora dos dados) não tem intervalo", () => {
    const m = emVolta(d, indiceDoItem(d, 999));
    expect(m.centroTs).toBeNull();
    expect(m.linhas).toEqual([]);
    expect(m.resumo.itens).toBe(0);
  });
});

describe("somarSegundos", () => {
  it("soma e subtrai sobre o horário local, passando de dia", () => {
    expect(somarSegundos("2024-03-12 14:02:00", -900)).toBe("2024-03-12 13:47:00");
    expect(somarSegundos("2024-03-12 23:59:30", 60)).toBe("2024-03-13 00:00:30");
    expect(somarSegundos("sem data", 5)).toBeNull();
  });
});
