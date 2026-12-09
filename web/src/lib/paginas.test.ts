// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { montarMenu } from "./paginas";
import type { Valores } from "./preferencias";

const base = {
  "navegacao.ordem": [],
  "navegacao.ocultos": [],
  "navegacao.favoritos": [],
  "navegacao.nomes": [],
  "navegacao.inicio": "painel",
} as unknown as Valores;
const com = (v: Partial<Record<keyof Valores, unknown>>) => ({ ...base, ...v }) as Valores;
const ids = (m: ReturnType<typeof montarMenu>) => m.todas.map((p) => p.id);

describe("menu", () => {
  it("sem escolhas: ordem padrão de cada layout e Administração só para admin", () => {
    expect(ids(montarMenu(base, "classico", false)).slice(0, 3)).toEqual(["painel", "explorar", "analise"]);
    expect(ids(montarMenu(base, "abas", false)).slice(0, 3)).toEqual(["painel", "conversas", "emails"]);
    expect(ids(montarMenu(base, "classico", false))).not.toContain("admin");
    expect(ids(montarMenu(base, "classico", true))).toContain("admin");
  });

  it("ordem relativa, nomes próprios, favoritos e ocultos", () => {
    const m = montarMenu(
      com({
        "navegacao.ordem": ["conversas", "explorar"],
        "navegacao.nomes": ["explorar=Mídias"],
        "navegacao.favoritos": ["rede", "admin", "vozes"],
        "navegacao.ocultos": ["vozes"],
      }),
      "classico",
      false,
    );
    expect(ids(m).slice(0, 2)).toEqual(["conversas", "explorar"]);
    expect(m.todas.find((p) => p.id === "explorar")?.nome).toBe("Mídias");
    // Favorita escondida ou sem acesso não aparece.
    expect(m.favoritas.map((p) => p.id)).toEqual(["rede"]);
    expect(m.ocultas.has("vozes")).toBe(true);
  });

  it("página inicial: só página que existe, não externa e com acesso", () => {
    expect(montarMenu(com({ "navegacao.inicio": "conversas" }), "abas", false).inicio.to).toBe("/conversas");
    expect(montarMenu(com({ "navegacao.inicio": "leitor" }), "abas", false).inicio.to).toBe("/");
    expect(montarMenu(com({ "navegacao.inicio": "admin" }), "abas", false).inicio.to).toBe("/");
    expect(montarMenu(com({ "navegacao.inicio": "sumiu" }), "abas", true).inicio.to).toBe("/");
  });
});
