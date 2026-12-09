// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { ABAS_PAINEL, TODOS_BLOCOS } from "./registro";

describe("registro do Painel", () => {
  it("ids de bloco únicos, no formato guardado nas preferências e com o prefixo da aba", () => {
    const ids = TODOS_BLOCOS.map((b) => b.id);
    expect(new Set(ids).size).toBe(ids.length);
    for (const b of TODOS_BLOCOS) {
      expect(b.id).toMatch(/^[a-z0-9-]{1,40}$/);
      expect(b.id.startsWith(`${b.aba}-`)).toBe(true);
    }
    expect(ABAS_PAINEL).toHaveLength(8);
  });
});
