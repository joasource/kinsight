// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import type { Cruzamento, FonteCruzada, NumeroCruzado } from "@/api/types";
import { comEscolhas, filtrar, filtrosLigados, lerEscolhas, ordenar, SEM_FILTROS, totalDoEscopo } from "./escolhas";

const fonte = (id: number, imei = `${id}`): FonteCruzada => ({
  id,
  tipo: "ufdr",
  rotulo: `Celular ${id}`,
  itens: 1,
  modelo: null,
  aparelho: null,
  imei,
  titulares: [],
});
const numero = (n: string, fontes: number[], comConversa = fontes, contato = false): NumeroCruzado => ({
  numero: n,
  telefone: n,
  rotulo: null,
  por_fonte: Object.fromEntries(
    fontes.map((f) => [f, { nomes: [`Contato ${n}`], conversas: comConversa.includes(f) ? [f] : [], grupos: 0, itens: 1, contato }]),
  ),
  conversas: [],
  fontes_com_conversa: comConversa.length,
  itens: 1,
});
const fontes = new Map([1, 2, 3].map((i) => [i, fonte(i)]));
const c: Cruzamento = {
  varias: true,
  fontes: [...fontes.values()],
  numeros_total: 500,
  numeros: [numero("111", [1, 2]), numero("222", [1, 2, 3], [1], true), numero("333", [2, 3])],
  arquivos_total: 9,
  pares: [{ a: 1, b: 2, numeros: 40, numeros_com_conversa: 1, grupos: 0, entre: 0, arquivos: 2 }],
};

describe("escolhas da mesa do cruzamento", () => {
  it("lê e escreve a URL sem os padrões, ignorando o que não vale", () => {
    expect(lerEscolhas(new URLSearchParams("ver=nada&fontes=2,x,-1,2,1&num=agenda,outro"))).toMatchObject({
      ver: "numeros",
      fontes: [1, 2],
      numeros: ["agenda"],
      sel: null,
      faltam: false,
    });
    const p = comEscolhas(new URLSearchParams("x=1"), { ver: "mapa", fontes: [1, 3], faltam: true, tipos: ["imagem"], sel: "n:111" });
    expect(lerEscolhas(p)).toMatchObject({ ver: "mapa", fontes: [1, 3], faltam: true, tipos: ["imagem"], sel: "n:111" });
    expect(comEscolhas(p, { ...SEM_FILTROS, ver: "numeros", sel: null }).toString()).toBe("x=1");
    expect(filtrosLigados(lerEscolhas(p))).toBe(3);
  });

  it("marcar fontes deixa só o que está em todas, e os filtros se somam", () => {
    const de = (query: string) => filtrar(c, fontes, lerEscolhas(new URLSearchParams(query))).achado.numeros.map((n) => n.numero);
    expect(de("")).toEqual(["111", "222", "333"]);
    expect(de("fontes=1")).toEqual(["111", "222"]);
    expect(de("fontes=1,3")).toEqual(["222"]);
    expect(de("num=conversa")).toEqual(["111", "333"]);
    expect(de("num=tres,agenda")).toEqual(["222"]);
    expect(de("q=333")).toEqual(["333"]);
  });

  it("só há total do servidor sem marca ou com um par", () => {
    expect(totalDoEscopo(c, [], "numeros")).toBe(500);
    expect(totalDoEscopo(c, [1, 2], "numeros")).toBe(40);
    expect(totalDoEscopo(c, [1, 2], "arquivos")).toBe(2);
    expect(totalDoEscopo(c, [1], "numeros")).toBeNull();
    expect(totalDoEscopo(c, [1, 2, 3], "arquivos")).toBeNull();
  });

  it("ordena mantendo os empates e deixa o que não tem valor no fim nos dois sentidos", () => {
    const l = [
      { n: 2, i: "a" },
      { n: null, i: "b" },
      { n: 5, i: "c" },
      { n: 2, i: "d" },
    ];
    expect(ordenar(l, (x) => x.n, false).map((x) => x.i)).toEqual(["a", "d", "c", "b"]);
    expect(ordenar(l, (x) => x.n, true).map((x) => x.i)).toEqual(["c", "a", "d", "b"]);
  });
});
