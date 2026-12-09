import { describe, expect, it } from "vitest";
import type { CamadaRede } from "@/api/types";
import { type FocoRede, caminhosRede, recortarRede } from "./rede";
import caminho from "./rede_caminho.fixture.json";
import fixture from "./rede_recorte.fixture.json";

type No = { id: string; tipo: "titular" | "pessoa" | "grupo" | "conteudo" | "citado" | "financeiro"; titular: boolean; comunidade: number | null };
type Aresta = { source: string; target: string; camada: CamadaRede; n: number };

// O mesmo caso de teste do servidor (tests/test_rede_saidas.py): a figura da tela e a exportada são iguais.
describe("recortarRede", () => {
  const grafo = fixture.grafo as { nos: No[]; arestas: Aresta[] };
  for (const c of fixture.casos)
    it(c.nome, () => {
      const r = recortarRede(grafo, new Set(c.camadas as CamadaRede[]), c.minimo, c.foco as FocoRede | null, c.comunidade);
      expect(r.nos.map((n) => n.id).sort()).toEqual(c.esperado.nos);
      expect(r.arestas.map((e) => `${e.source}|${e.target}|${e.camada}`).sort()).toEqual(c.esperado.arestas);
    });
});

// O mesmo caso de teste do servidor (tests/test_rede_saidas.py): o pacote portátil mostra o caminho da interface.
describe("caminhosRede", () => {
  const dados = {
    nos: [...new Set(caminho.arestas.flatMap((e) => [e.source, e.target]))].map((id) => ({ id, label: `nome ${id}` })),
    arestas: caminho.arestas.map((e) => ({ ...e, conversas: [7], primeiro: null, ultimo: null })) as unknown as Parameters<typeof caminhosRede>[0]["arestas"],
  };
  for (const c of caminho.casos)
    it(c.nome, () => {
      const r = caminhosRede(dados, c.a, c.b, c.camadas, c.k);
      expect(r.caminhos.map((x) => x.nos)).toEqual(c.esperado);
    });

  it("cada passo traz as ligações do par, observadas antes das da IA, e as conversas", () => {
    const r = caminhosRede(dados, "A", "E", [...caminho.casos[3].camadas]);
    const passo = r.caminhos[0].passos[1]; // B → E (citação da IA)
    expect(r.caminhos[0].nos).toEqual(["A", "B", "E"]);
    expect(passo.ligacoes.map((l) => [l.camada, l.origem, l.conversas])).toEqual([["citacao", "ia", [7]]]);
    expect(r.caminhos[0].passos[0].ligacoes.map((l) => l.camada)).toEqual(["direta", "grupo"]);
    expect(r.rotulos.A).toBe("nome A");
  });
});
