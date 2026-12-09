import { describe, expect, it } from "vitest";
import { buscarEntidades, caminhoDaApi, chaveDoPedido, respostaIaRede, variantePorParametros } from "./adaptador";

describe("caminhoDaApi", () => {
  it("aceita o caminho absoluto da API", () => {
    expect(caminhoDaApi("/api/stats/painel/caso?caso=x")).toEqual({ caminho: "/stats/painel/caso", busca: "?caso=x" });
  });
  it("acha a API em file:// no Windows e no Linux", () => {
    expect(caminhoDaApi("file:///C:/api/stats/painel/tempo")?.caminho).toBe("/stats/painel/tempo");
    expect(caminhoDaApi("file:///home/ana/caso/api/casos")?.caminho).toBe("/casos");
  });
  it("não toca em endereços de fora nem em arquivos do pacote", () => {
    expect(caminhoDaApi("https://exemplo.com/api/x")).toBeNull();
    expect(caminhoDaApi("file:///C:/pacote/app/portatil.js")).toBeNull();
    expect(caminhoDaApi("/apicultura/x")).toBeNull();
  });
});

describe("chaveDoPedido", () => {
  it("ignora o caso e ordena a query", () => {
    expect(chaveDoPedido("/x", "?b=2&caso=c&a=1")).toBe("/x?a=1&b=2");
    expect(chaveDoPedido("/x", "")).toBe("/x");
  });
});

describe("buscarEntidades", () => {
  const lista = [
    { nome: "Paulo Almeida", apelidos: "Paulão", telefones: ["(27) 99888-7766"] },
    { nome: "Marta Lopes", apelidos: null, telefones: [] },
  ];
  it("acha por nome sem acento, apelido e telefone; vazio devolve tudo", () => {
    expect(buscarEntidades(lista, "paulao").map((e) => e.nome)).toEqual(["Paulo Almeida"]);
    expect(buscarEntidades(lista, "MARTA").map((e) => e.nome)).toEqual(["Marta Lopes"]);
    expect(buscarEntidades(lista, "99888").map((e) => e.nome)).toEqual(["Paulo Almeida"]);
    expect(buscarEntidades(lista, "  ")).toHaveLength(2);
    expect(buscarEntidades(lista, "zzz")).toEqual([]);
  });
});

describe("variantePorParametros", () => {
  const variantes: { p: Record<string, string>; k: string }[] = [
    { p: {}, k: "/rede#0" },
    { p: { de: "2024-01-01", separar: "1,3", contas: "5:separada,12:oculta" }, k: "/rede#1" },
  ];
  it("sem parâmetros é a rede do recorte; o caso e a ordem não contam", () => {
    expect(variantePorParametros(variantes, "")).toBe("/rede#0");
    expect(variantePorParametros(variantes, "?caso=op")).toBe("/rede#0");
    expect(variantePorParametros(variantes, "?contas=5%3Aseparada%2C12%3Aoculta&separar=1%2C3&de=2024-01-01&caso=op")).toBe("/rede#1");
  });
  it("filtro que nenhuma visão guardou não tem rede no pacote", () => {
    expect(variantePorParametros(variantes, "?de=2024-02-01")).toBeNull();
    expect(variantePorParametros(variantes, "?de=2024-01-01")).toBeNull();
  });
});

describe("respostaIaRede", () => {
  const ia = {
    relacoes: { "a|b": { a: "a", b: "b", relacao: { estado: "confirmado" } } },
    papeis: { a: { no: "a", papel: { estado: "sugestao" } } },
    lista: { relacoes: [], papeis: [] },
  };
  it("devolve o que a IA descreveu, com o par em qualquer ordem", () => {
    expect(respostaIaRede(ia, "/rede/ia", new URLSearchParams())).toBe(ia.lista);
    expect(respostaIaRede(ia, "/rede/relacao", new URLSearchParams("a=b&b=a&contas=1:junta"))).toBe(ia.relacoes["a|b"]);
    expect(respostaIaRede(ia, "/rede/papel", new URLSearchParams("no=a"))).toBe(ia.papeis.a);
  });
  it("o que a IA não descreveu volta como ainda não gerado, sem material para pedir de novo", () => {
    expect(respostaIaRede(ia, "/rede/relacao", new URLSearchParams("a=x&b=y"))).toMatchObject({
      a: "x",
      b: "y",
      relacao: null,
      material: { itens: 0, chamadas: 0 },
    });
    expect(respostaIaRede(ia, "/rede/papel", new URLSearchParams("no=z"))).toMatchObject({ no: "z", papel: null, material: null });
  });
});
