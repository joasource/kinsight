// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import type { MomentoForaDoPadrao } from "@/api/types";
import { detalheUnidade, urlConversaDoMomento, urlMomento } from "./Momentos";

const u = (x: Partial<MomentoForaDoPadrao["unidades"][number]>) => ({
  id: 1,
  rotulo: "A",
  itens: null,
  normal: null,
  horas: null,
  item_id: 9,
  conversa_id: 3,
  ...x,
});

describe("momentos fora do padrão", () => {
  it("descreve o que cada aparelho fez", () => {
    expect(detalheUnidade("pico", u({ itens: 34, normal: 0.42 }))).toBe("34 itens (normal 0,4)");
    expect(detalheUnidade("silencio", u({ horas: 30 }))).toBe("parou por 30 h");
    expect(detalheUnidade("silencio", u({ horas: 84 }))).toBe("parou por 4 dias");
    expect(detalheUnidade("apagadas", u({ itens: 12 }))).toBe("12 apagados");
  });
  it("abre a conversa do aparelho no item do momento", () => {
    expect(urlConversaDoMomento(u({}))).toBe("/conversas/3?audio=9");
    expect(urlConversaDoMomento(u({ conversa_id: null }))).toBeNull();
  });
  it("abre a aba No mesmo momento a partir do item", () => {
    const m = { item_id: 7, inicio_local: "2024-01-16 14:20:00" } as MomentoForaDoPadrao;
    expect(urlMomento(m)).toBe("/analise?audio=7&rel=momento");
  });
});
