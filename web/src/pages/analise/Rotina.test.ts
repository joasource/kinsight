import { describe, expect, it } from "vitest";
import { lerRotina } from "@/lib/rotina";
import { aplicarRecorte, celulaNoFiltro, diaHoraDe, horaNoFiltro, recorteDe, rotuloRecorte, somarRecorte } from "./Rotina";

describe("rotina (mapa de calor dia × hora)", () => {
  it("célula, dia, hora e retângulo viram filtros de dia_semana e hora", () => {
    // linha 0 = segunda (1), linha 6 = domingo (0)
    expect(recorteDe({ r: 0, h: 14 }, { r: 0, h: 14 })).toEqual({ dia_semana: "1", hora_de: "14", hora_ate: "14" });
    expect(recorteDe({ r: 6, h: null }, { r: 6, h: null })).toEqual({ dia_semana: "0", hora_de: undefined, hora_ate: undefined });
    expect(recorteDe({ r: null, h: 3 }, { r: null, h: 3 })).toEqual({ dia_semana: undefined, hora_de: "3", hora_ate: "3" });
    // arraste de baixo para cima e da direita para a esquerda: sábado e domingo, 20h a 23h
    expect(recorteDe({ r: 6, h: 23 }, { r: 5, h: 20 })).toEqual({ dia_semana: "0,6", hora_de: "20", hora_ate: "23" });
    // todos os dias e todas as horas = sem filtro
    expect(recorteDe({ r: 0, h: 0 }, { r: 6, h: 23 })).toEqual({ dia_semana: undefined, hora_de: undefined, hora_ate: undefined });
  });

  it("o mesmo recorte de novo tira o filtro", () => {
    const novo = { dia_semana: "1", hora_de: "14", hora_ate: "14" };
    expect(aplicarRecorte({}, novo)).toEqual(novo);
    expect(aplicarRecorte({ ...novo, q: "x" }, novo)).toEqual({ dia_semana: undefined, hora_de: undefined, hora_ate: undefined });
    expect(aplicarRecorte({ dia_semana: "1" }, novo)).toEqual(novo);
  });

  it("faixa de hora que vira a meia-noite dá a volta", () => {
    expect([22, 23, 0, 5].every((h) => horaNoFiltro(h, "22", "5"))).toBe(true);
    expect([6, 12, 21].some((h) => horaNoFiltro(h, "22", "5"))).toBe(false);
    expect(horaNoFiltro(8, "8", undefined)).toBe(true);
    expect(horaNoFiltro(7, "8", undefined)).toBe(false);
    expect(celulaNoFiltro(0, 23, { dia_semana: "0,6", hora_de: "22", hora_ate: "5" })).toBe(true);
    expect(celulaNoFiltro(1, 23, { dia_semana: "0,6", hora_de: "22", hora_ate: "5" })).toBe(false);
    expect(celulaNoFiltro(1, 23, {})).toBeNull();
  });

  it("dia e hora do item destacado e o rótulo do recorte", () => {
    expect(diaHoraDe("2024-03-06 14:22:00")).toEqual({ d: 3, h: 14 }); // quarta
    expect(diaHoraDe("2024-03-10T00:05:00")).toEqual({ d: 0, h: 0 }); // domingo
    expect(diaHoraDe(null)).toBeNull();
    expect(rotuloRecorte({ dia_semana: "0,6", hora_de: "22", hora_ate: "5" })).toBe("Dom, Sáb · 22h a 5h");
    expect(rotuloRecorte({ hora_de: "14", hora_ate: "14" })).toBe("14h");
  });
});

describe("rotina: vários retângulos (Ctrl)", () => {
  const a = { dia_semana: "1", hora_de: "14", hora_ate: "14" };
  const b = { dia_semana: "0,6", hora_de: "22", hora_ate: "5" };

  it("Ctrl soma o retângulo novo aos filtros simples e depois aos somados", () => {
    const um = somarRecorte(a, b);
    expect(um).toEqual({ rotina: "1:14-14;0,6:22-5" });
    const dois = somarRecorte(um, recorteDe({ r: null, h: 3 }, { r: null, h: 3 }));
    expect(dois.rotina).toBe("1:14-14;0,6:22-5;:3-3");
    expect(dois.dia_semana).toBeUndefined();
  });

  it("Ctrl num retângulo já somado o tira; o último some com o filtro", () => {
    expect(somarRecorte({ rotina: "1:14-14;0,6:22-5" }, a)).toEqual({ rotina: "0,6:22-5" });
    expect(somarRecorte({ rotina: "1:14-14" }, a).rotina).toBeUndefined();
  });

  it("clique sem Ctrl troca tudo pelo recorte novo", () => {
    expect(aplicarRecorte({ rotina: "1:14-14;:3-3" }, b)).toEqual(b);
    expect(aplicarRecorte({ rotina: "1:14-14" }, a)).toEqual(a);
  });

  it("a célula está no filtro se cai em qualquer retângulo", () => {
    const f = { rotina: "1:14-14;0,6:22-5" };
    expect(celulaNoFiltro(1, 14, f)).toBe(true);
    expect(celulaNoFiltro(6, 2, f)).toBe(true);
    expect(celulaNoFiltro(1, 15, f)).toBe(false);
    expect(celulaNoFiltro(3, 14, f)).toBe(false);
    expect(rotuloRecorte(f)).toBe("Seg · 14h + Dom, Sáb · 22h a 5h");
    expect(lerRotina("9:1-2")).toEqual([]);
  });
});
