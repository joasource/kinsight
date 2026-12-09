// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { faixaDe, intervaloDoInstante, periodoDe, rotuloIntervalo } from "./LinhaTempo";

const semanas = [
  { inicio: "2024-03-04T00:00", t: 100, de: "2024-03-04", ate: "2024-03-10" },
  { inicio: "2024-03-11T00:00", t: 200, de: "2024-03-11", ate: "2024-03-17" },
  { inicio: "2024-03-18T00:00", t: 300, de: "2024-03-18", ate: "2024-03-24" },
];

describe("linha do tempo", () => {
  it("arraste vira de/até em dias inteiros, em qualquer direção", () => {
    expect(periodoDe(semanas, 0, 1)).toEqual({ de: "2024-03-04", ate: "2024-03-17" });
    expect(periodoDe(semanas, 2, 1)).toEqual({ de: "2024-03-11", ate: "2024-03-24" });
    expect(periodoDe(semanas, -3, 9)).toEqual({ de: "2024-03-04", ate: "2024-03-24" });
    expect(periodoDe([], 0, 0)).toBeNull();
  });

  it("sombreia os intervalos que o período toca", () => {
    expect(faixaDe(semanas)).toBeNull();
    expect(faixaDe(semanas, "2024-03-12", "2024-03-12")).toEqual([1, 1]);
    expect(faixaDe(semanas, "2024-03-10", "2024-03-18")).toEqual([0, 2]);
    expect(faixaDe(semanas, "2024-03-15")).toEqual([1, 2]);
    expect(faixaDe(semanas, undefined, "2024-03-04")).toEqual([0, 0]);
    expect(faixaDe(semanas, "2025-01-01", "2025-02-01")).toBeNull();
  });

  it("acha o intervalo do item destacado", () => {
    expect(intervaloDoInstante(semanas, 99)).toBe(-1);
    expect(intervaloDoInstante(semanas, 100)).toBe(0);
    expect(intervaloDoInstante(semanas, 250)).toBe(1);
    expect(intervaloDoInstante(semanas, 9999)).toBe(2);
    expect(intervaloDoInstante(semanas, null)).toBe(-1);
  });

  it("rótulos por granularidade", () => {
    expect(rotuloIntervalo({ inicio: "2024-03-06T14:00", de: "2024-03-06" }, "hora")).toBe("06/03/24 14h");
    expect(rotuloIntervalo(semanas[0], "dia")).toBe("04/03/24");
    expect(rotuloIntervalo(semanas[0], "semana")).toBe("sem. 04/03/24");
    expect(rotuloIntervalo({ inicio: "2024-03-01T00:00", de: "2024-03-01" }, "mes")).toMatch(/mar/);
  });
});
