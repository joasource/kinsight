// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import type { SugestaoRosto } from "@/api/types";
import { tituloSugestao } from "./comum";

const sugestao = (s: Partial<SugestaoRosto>) =>
  ({ tipo: "documento", entidade: null, nome: null, nome_sugerido: null, telefone_fmt: null, ...s }) as SugestaoRosto;

describe("título da sugestão de rosto", () => {
  it("usa o nome lido no documento quando a sugestão foi gravada sem ele", () => {
    expect(tituloSugestao(sugestao({ nome_sugerido: "Fulana Exemplo" }))).toBe("Fulana Exemplo");
  });
  it("sem nome legível, diz isso em vez de um traço", () => {
    expect(tituloSugestao(sugestao({}))).toBe("nome não lido");
    expect(tituloSugestao(sugestao({ tipo: "selfie" }))).toBe("—");
  });
});
