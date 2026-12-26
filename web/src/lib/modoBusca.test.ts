import { describe, expect, it } from "vitest";
import { aoBuscar, modoAoClicar, modoMarcado, modoPadrao, temOu } from "./modoBusca";

describe("modo da busca", () => {
  it("o padrão é a preferência só na página que a usa e com índice", () => {
    expect(modoPadrao(true, true, "hibrida")).toBe("hibrida");
    expect(modoPadrao(true, true, "semantica")).toBe("semantica");
    expect(modoPadrao(true, false, "hibrida")).toBe("exata");
    expect(modoPadrao(true, undefined, "hibrida")).toBe("exata"); // o /meta ainda não chegou
    expect(modoPadrao(false, true, "hibrida")).toBe("exata"); // Painel e Rede
  });

  it("busca sem modo na URL é por palavras; caixa sem busca mostra o padrão", () => {
    expect(modoMarcado({}, "hibrida")).toBe("hibrida");
    expect(modoMarcado({ q: "pix" }, "hibrida")).toBe("exata");
    expect(modoMarcado({ q: "pix", modo: "semantica" }, "hibrida")).toBe("semantica");
    expect(modoMarcado({ modo: "exata" }, "hibrida")).toBe("exata");
  });

  it("só a busca nova recebe o padrão", () => {
    expect(aoBuscar({}, "pix", "hibrida")).toEqual({ q: "pix", modo: "hibrida" });
    expect(aoBuscar({}, "pix", "exata")).toEqual({ q: "pix" });
    expect(aoBuscar({}, "  ", "hibrida")).toEqual({ q: "  " });
    expect(aoBuscar({ q: "pi" }, "pix", "hibrida")).toEqual({ q: "pix" });
    expect(aoBuscar({ modo: "exata" }, "pix", "hibrida")).toEqual({ q: "pix" });
  });

  it("Palavras fica explícito quando o padrão é outro", () => {
    expect(modoAoClicar("exata", "hibrida")).toBe("exata");
    expect(modoAoClicar("exata", "exata")).toBeUndefined();
    expect(modoAoClicar("hibrida", "hibrida")).toBe("hibrida");
  });

  it("OU entre aspas não separa alternativas", () => {
    expect(temOu("arma OU pistola")).toBe(true);
    expect(temOu("arma pistola")).toBe(false);
    expect(temOu('"arma OU pistola"')).toBe(false);
    expect(temOu("arma OU")).toBe(false);
  });
});
