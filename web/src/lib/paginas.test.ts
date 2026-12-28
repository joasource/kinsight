// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { GRUPOS, montarMenu, PAGINAS, SECOES } from "./paginas";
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
    expect(ids(montarMenu(base, "classico", false)).slice(0, 5)).toEqual(["painel", "analise", "leitor", "conversas", "explorar"]);
    expect(ids(montarMenu(base, "abas", false)).slice(0, 3)).toEqual(["painel", "conversas", "leitor"]);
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

  it("seções: toda página está numa (só Casos fora) e as de cada uma ficam juntas", () => {
    const secoes = SECOES.map((s) => s.id as string);
    expect(PAGINAS.filter((p) => p.secao === null).map((p) => p.id)).toEqual(["casos"]);
    expect(PAGINAS.filter((p) => p.secao !== null && !secoes.includes(p.secao))).toEqual([]);
    const blocos = PAGINAS.map((p) => p.secao).filter((s, i, l) => s !== l[i - 1]);
    expect(blocos.filter((s) => s !== null)).toEqual(secoes);
    expect(new Set(blocos).size).toBe(blocos.length);
  });

  it("ordem salva antes das seções novas não perde página", () => {
    // A lista gravada pelo editor traz todas as páginas da versão em que a pessoa ordenou.
    const antiga = ["painel", "explorar", "analise", "triagem", "pessoas", "conversas", "rede", "leitor", "fontes", "admin"];
    const m = montarMenu(com({ "navegacao.ordem": antiga }), "classico", true);
    expect([...ids(m)].sort()).toEqual(PAGINAS.map((p) => p.id).sort());
    const daLeitura = m.todas.filter((p) => p.secao === "leitura").map((p) => p.id);
    expect(daLeitura).toEqual(["explorar", "analise", "conversas", "leitor"]);
  });

  it("ordem padrão do layout em abas", () => {
    // prettier-ignore
    expect(ids(montarMenu(base, "abas", true))).toEqual([
      "painel", "conversas", "leitor", "explorar", "analise", "emails", "arquivos", "notas", "calendario", "fotos", "atividade",
      "atividade-aparelho", "pessoas", "participantes", "vozes", "rostos", "triagem", "sintese", "calibracao", "consumo", "rede",
      "cruzamento", "entre-casos", "identificadores", "espelhos", "fontes", "processamento", "tarefas", "portatil", "pacote-ia", "caso",
      "casos", "admin",
    ]);
  });

  it("grupos do layout em abas: na ordem padrão, sem fila longa demais para a tela", () => {
    const { todas } = montarMenu(base, "abas", true);
    const blocos = todas.map((p) => p.grupo).filter((g, i, l) => g !== l[i - 1]);
    expect(blocos).toEqual(GRUPOS.map((g) => g.id));
    for (const g of GRUPOS) expect(todas.filter((p) => p.grupo === g.id).length, g.id).toBeLessThanOrEqual(8);
  });
});
