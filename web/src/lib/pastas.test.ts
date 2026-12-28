import { describe, expect, it } from "vitest";
import type { Schemas } from "@/api/types";
import {
  abrirEmCadeia,
  abrirMarcadas,
  alternarNo,
  ARVORE_FECHADA,
  converterRecorte,
  gravarPastas,
  lerPastas,
  linhasDaArvore,
  montarArvore,
  type Recorte,
  SEM_CAMINHO,
} from "./pastas";

const pastas = (f: Recorte) => lerPastas(f.pastas).map((m) => `${m.fonte}${m.so ? "=" : ":"}${m.pasta}`);
const p = (...entradas: string[]) => entradas.map(encodeURIComponent).join(",");
type NoApi = Schemas["NoPasta"];
const no = (nome: string, n: number, diretos: number, filhos: NoApi[] = []): NoApi => ({ nome, n, diretos, filhos });

describe("parâmetro pastas", () => {
  it("vai e volta com vírgula, %, acento e ':' no nome", () => {
    const marcas = [
      { fonte: 1, pasta: "a, b/100%_ção: =/", so: false },
      { fonte: 2, pasta: "", so: true },
    ];
    const texto = gravarPastas(marcas)!;
    expect(texto.split(",")).toHaveLength(2);
    expect(lerPastas(texto)).toEqual(marcas);
  });

  it("completa a barra, ignora o que não é pasta e o vazio não vira parâmetro", () => {
    expect(lerPastas("3%3Aabc,x,%E0%A4%A,")).toEqual([{ fonte: 3, pasta: "abc/", so: false }]);
    expect(lerPastas(undefined)).toEqual([]);
    expect(gravarPastas([])).toBeUndefined();
  });
});

describe("clique num nó", () => {
  it("soma pastas e fontes; clicar no marcado desmarca", () => {
    let f: Recorte = alternarNo({}, 1, "a/", true);
    f = alternarNo(f, 2, "b/", true);
    f = alternarNo(f, 3, "", true);
    expect(f.fontes).toBe("3");
    expect(pastas(f)).toEqual(["1:a/", "2:b/"]);
    f = alternarNo(f, 1, "a/", true);
    f = alternarNo(f, 3, "", true);
    expect(f).toEqual({ fontes: undefined, pastas: p("2:b/") });
  });

  it("com subpastas, tira a fonte inteira, o que está acima e o que está abaixo", () => {
    expect(alternarNo({ fontes: "1,2" }, 1, "a/b/", true)).toEqual({ fontes: "2", pastas: p("1:a/b/") });
    expect(pastas(alternarNo({ pastas: p("1:a/", "1:c/", "2:a/") }, 1, "a/b/", true))).toEqual(["1:c/", "2:a/", "1:a/b/"]);
    expect(pastas(alternarNo({ pastas: p("1:a/b/", "1:ab/") }, 1, "a/", true))).toEqual(["1:ab/", "1:a/"]);
    expect(alternarNo({ pastas: p("1:a/", "1=c/") }, 1, "", true)).toEqual({ fontes: "1", pastas: undefined });
  });

  it("sem subpastas, cada pasta é só ela e a raiz usa 'id='", () => {
    let f = alternarNo({ fontes: "1" }, 1, "a/", false);
    f = alternarNo(f, 1, "a/b/", false);
    f = alternarNo(f, 1, "", false);
    expect(f.fontes).toBeUndefined();
    expect(pastas(f)).toEqual(["1=a/", "1=a/b/", "1="]);
    // a fonte escolhida pela barra aparece marcada e o clique a tira
    expect(alternarNo({ fontes: "1,2" }, 1, "", false)).toEqual({ fontes: "2", pastas: undefined });
    // fonte fora do caso: só o ``fontes`` a mostra
    expect(alternarNo({}, 4, "", false, true)).toEqual({ fontes: "4", pastas: undefined });
  });

  it("a caixa converte as marcações", () => {
    const sem = converterRecorte({ fontes: "1,4", pastas: p("2:a/") }, false, new Set([4]));
    expect(sem.fontes).toBe("4");
    expect(pastas(sem)).toEqual(["2=a/", "1="]);
    const com = converterRecorte({ fontes: "4", pastas: p("2=a/", "2=a/b/", "2=c/", "1=", "1=x/") }, true);
    expect(com.fontes).toBe("4,1");
    expect(pastas(com)).toEqual(["2:a/", "2:c/"]);
  });
});

describe("a árvore", () => {
  const resposta = [
    {
      fonte_id: 1,
      n: 5,
      diretos: 0,
      filhos: [no("data", 3, 0, [no("data", 3, 0, [no("app", 3, 0, [no("x", 1, 1), no("y", 2, 2)])])]), no("sdcard", 2, 2)],
    },
  ];

  it("monta o caminho de cada nó e põe a marcada que sumiu, com zero, na ordem", () => {
    const [{ no: raiz }] = montarArvore(resposta, [1], lerPastas(p("1:Pictures/a/", "1:zzz/", `1:${SEM_CAMINHO}/`)));
    expect(raiz.filhos.map((f) => f.pasta)).toEqual(["data/", "Pictures/", "sdcard/", "zzz/", `${SEM_CAMINHO}/`]);
    expect(raiz.filhos[1].filhos[0]).toMatchObject({ pasta: "Pictures/a/", n: 0 });
  });

  it("achata só o que está aberto, escondendo a zerada não marcada, e conta conforme a caixa", () => {
    const raizes = montarArvore([{ fonte_id: 1, n: 2, diretos: 1, filhos: [no("vazia", 0, 0), no("cheia", 1, 1)] }], [1, 2], []);
    expect(linhasDaArvore(raizes, new Set(), {}, true).map((l) => [l.chave, l.n, l.temFilhos])).toEqual([
      ["1:", 2, true],
      ["2:", 0, false],
    ]);
    const abertas = linhasDaArvore(raizes, new Set(["1:"]), { pastas: p("1:cheia/") }, false);
    expect(abertas.map((l) => [l.chave, l.n, l.nivel, l.marcado, l.pai])).toEqual([
      ["1:", 1, 1, false, -1],
      ["1:cheia/", 1, 2, true, 0],
      ["2:", 0, 1, false, -1],
    ]);
  });

  it("junta numa linha as pastas em sequência, mas não esconde a marcada", () => {
    const raizes = montarArvore(resposta, [1], []);
    const ver = (f: Recorte) =>
      linhasDaArvore(raizes, new Set(["1:", "1:data/", "1:data/data/", "1:data/data/app/"]), f, true).map((l) => `${l.nivel} ${l.nome} ${l.pasta}`);
    expect(ver({})).toEqual(["1  ", "2 data/…/app data/data/app/", "3 x data/data/app/x/", "3 y data/data/app/y/", "2 sdcard sdcard/"]);
    expect(ver({ pastas: p("1:data/data/") }).slice(1, 3)).toEqual(["2 data/data data/data/", "3 app data/data/app/"]);
  });

  it("abre em cadeia enquanto a única filha não tem item direto", () => {
    const [{ no: raiz }] = montarArvore(resposta, [1], []);
    expect(abrirEmCadeia(1, raiz.filhos[0])).toEqual(["1:data/", "1:data/data/", "1:data/data/app/"]);
    expect(abrirEmCadeia(1, raiz)).toEqual(["1:"]);
  });

  it("abre o caminho até a marcação nova, sem reabrir o que o analista fechou", () => {
    const e = abrirMarcadas(ARVORE_FECHADA, p("1:a/b/c/"));
    expect([...e.abertos]).toEqual(["1:", "1:a/", "1:a/b/"]);
    const fechado = { ...e, abertos: new Set<string>() };
    expect(abrirMarcadas(fechado, p("1:a/b/c/"))).toBe(fechado);
    expect([...abrirMarcadas(fechado, p("1:a/b/c/", "2:x/")).abertos]).toEqual(["2:"]);
  });
});
