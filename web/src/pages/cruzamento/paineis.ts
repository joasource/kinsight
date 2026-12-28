import type { DockviewApi } from "dockview-react";
import { montarTresPartes } from "@/pages/analise/Doca";
import type { Disposicao } from "@/lib/analise";

// Os painéis da mesa do cruzamento de fontes, no dockview da Análise (pages/analise/Doca.tsx): fontes e filtros à
// esquerda, as visões no centro e o detalhe com os avisos embaixo (horizontal) ou à direita (vertical).

/** As visões do centro; os ids são os do ``ver`` da URL. */
export const VISOES = ["numeros", "grupos", "entre", "arquivos", "mapa", "momentos"] as const;
export type Visao = (typeof VISOES)[number];

export type GruposDoCruzamento = Record<"esqA" | "esqB" | "vis" | "det", readonly string[]>;

/** Sem os momentos no pacote (ele só os leva quando é o do caso inteiro), o painel nem existe. */
export const gruposDoCruzamento = (comMomentos: boolean): GruposDoCruzamento => ({
  esqA: ["fontes"],
  esqB: ["filtros"],
  vis: VISOES.filter((v) => comMomentos || v !== "momentos"),
  det: ["detalhe", "avisos"],
});

export const NOMES: Record<string, string> = {
  fontes: "Fontes",
  filtros: "Filtros",
  numeros: "Números em comum",
  grupos: "Grupos em comum",
  entre: "Entre os aparelhos",
  arquivos: "Arquivos iguais",
  mapa: "Mapa",
  momentos: "Momentos",
  detalhe: "Detalhe",
  avisos: "Avisos",
};
export const nomeDoPainel = (id: string) => NOMES[id] ?? id;

const PROPORCOES = { esq: 0.2, esqA: 0.6, detH: 0.44, detV: 0.38 };

export function montar(api: DockviewApi, disposicao: Disposicao, titulo: (id: string) => string, grupos: GruposDoCruzamento) {
  montarTresPartes(api, disposicao, titulo, grupos, PROPORCOES);
}
