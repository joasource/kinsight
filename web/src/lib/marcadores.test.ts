// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { teclaOcupada } from "./atalhos";
import { TECLAS_LIVRES } from "../portatil/servidor/revisaoLocal";
import { alvoDasAcoes, corTexto } from "./marcadores";

const PALETA = ["#660006", ...Array(17).fill("#000001"), "#F06E78"];

describe("marcadores", () => {
  it("texto branco nas cores escuras da paleta e preto nas claras; fora dela, pela luminância", () => {
    expect(corTexto("#660006", PALETA)).toBe("#FFFFFF");
    expect(corTexto("#F06E78", PALETA)).toBe("#000000");
    expect(corTexto("#101010")).toBe("#FFFFFF");
    expect(corTexto("#FAFAFA")).toBe("#000000");
  });

  it("as ações valem para os selecionados ou, sem seleção, para o destacado", () => {
    expect(alvoDasAcoes(new Set([3, 1]), 9)).toEqual([3, 1]);
    expect(alvoDasAcoes(new Set(), 9)).toEqual([9]);
    expect(alvoDasAcoes(new Set(), null)).toEqual([]);
  });

  it("as teclas da relevância (0 a 3) ficam com a gaveta; as outras são livres para os marcadores", () => {
    const v = { "atalhos.teclas": [] as string[] };
    expect(teclaOcupada("2", v)?.id).toBe("gaveta.relevancia-2");
    expect(teclaOcupada("5", v)).toBeNull();
    expect(teclaOcupada("2", { "atalhos.teclas": ["gaveta.relevancia-2=shift+2"] })).toBeNull();
  });
});

it("as teclas dos marcadores de quem lê o pacote são as que nenhum atalho usa", () => {
  expect(TECLAS_LIVRES).toEqual([..."1234567890"].filter((d) => !teclaOcupada(d, { "atalhos.teclas": [] })));
});
