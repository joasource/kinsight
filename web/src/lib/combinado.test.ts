import { describe, expect, it } from "vitest";
import {
  blocoDe,
  combinadoParaTexto,
  combinadosDoCaso,
  contarBlocos,
  descrever,
  type Grupo,
  juntar,
  lerCombinado,
  limparVazios,
  mesmoCombinado,
  negar,
  niveis,
  textoCombinado,
  tirar,
} from "./combinado";

const PIX = { f: { tag: "pix" }, r: "pix" };
const MADRUGADA = { f: { hora_de: "0", hora_ate: "5" }, r: "madrugada" };
const CONVERSA = { f: { conversas: "7" } };
const nome = (b: { f: Record<string, string> }) => Object.keys(b.f).join("+");

describe("filtro combinado", () => {
  it("descreve com parênteses só onde precisa", () => {
    const g: Grupo = { o: "ou", i: [PIX, { o: "e", i: [CONVERSA, { ...MADRUGADA, n: 1 }] }] };
    expect(descrever(g, nome)).toBe("pix OU (conversas E NÃO madrugada)");
    expect(descrever({ ...g, n: 1 }, nome)).toBe("NÃO (pix OU (conversas E NÃO madrugada))");
    expect(descrever({ o: "e", i: [PIX] }, nome)).toBe("pix");
  });

  it("edita pelo caminho", () => {
    let g: Grupo = { o: "e", i: [PIX, { o: "ou", i: [] }] };
    g = juntar(g, [1], CONVERSA);
    g = negar(g, [1, 0]);
    expect(g.i[1]).toEqual({ o: "ou", i: [{ ...CONVERSA, n: 1 }] });
    expect(negar(g, [1, 0]).i[1]).toEqual({ o: "ou", i: [CONVERSA] });
    expect(contarBlocos(g)).toBe(2);
    expect(niveis(g)).toBe(2);
    expect(tirar(g, [0]).i).toHaveLength(1);
    expect(limparVazios({ o: "e", i: [PIX, { o: "ou", i: [] }] })).toEqual({ o: "e", i: [PIX] });
  });

  it("lê o da URL e recusa o ilegível", () => {
    const g: Grupo = { o: "e", i: [PIX] };
    expect(lerCombinado(textoCombinado(g))).toEqual(g);
    expect(lerCombinado(JSON.stringify(PIX))).toEqual(g); // bloco sozinho vira grupo
    expect(lerCombinado("{")).toBeNull();
    expect(lerCombinado(JSON.stringify({ o: "talvez", i: [] }))).toBeNull();
  });

  it("bloco dos filtros da barra: sem modo, sem a busca por significado, sem o próprio combinado", () => {
    expect(blocoDe({ q: "pix", modo: "semantica", itens: "audio", combinado: "{}" })).toEqual({ f: { itens: "audio" } });
    expect(blocoDe({ q: "pix" }, "Busca")).toEqual({ f: { q: "pix" }, r: "Busca" });
    expect(blocoDe({ modo: "exata" })).toBeNull();
  });

  it("salvos por caso e comparação sem contar a ordem das chaves", () => {
    const g: Grupo = { o: "ou", i: [MADRUGADA, PIX] };
    const t = combinadoParaTexto("Noite | pix", g, "caso-x")!;
    expect(t.startsWith("caso-x|Noite / pix|{")).toBe(true);
    expect(combinadosDoCaso([t], "caso-x")[0].nome).toBe("Noite / pix");
    expect(combinadosDoCaso([t], "outro")).toEqual([]);
    const outraOrdem = JSON.stringify({ i: [{ r: "madrugada", f: { hora_ate: "5", hora_de: "0" } }, PIX], o: "ou" });
    expect(mesmoCombinado(textoCombinado(g), outraOrdem)).toBe(true);
    expect(mesmoCombinado(textoCombinado(g), textoCombinado({ ...g, o: "e" }))).toBe(false);
  });
});
