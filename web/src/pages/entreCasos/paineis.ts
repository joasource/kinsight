import type { DockviewApi } from "dockview-react";
import { montarTresPartes } from "@/pages/analise/Doca";
import type { Disposicao } from "@/lib/analise";

// Os painéis da mesa do cruzamento, no dockview da Análise (pages/analise/Doca.tsx): filtros à esquerda, as visões no
// centro e as provas embaixo (horizontal) ou à direita (vertical).

/** As visões do centro que leem o cruzamento; "mensagens" tem consulta própria. Os ids são os do ``ver`` da URL. */
export const VISOES_DE_CHAVES = ["chaves", "matriz", "ligacoes", "tempo"] as const;

export const GRUPOS = {
  esqA: ["tipo"],
  esqB: ["forca", "papel"],
  vis: [...VISOES_DE_CHAVES, "mensagens"],
  provas: ["provas"],
} as const;

export const NOMES: Record<string, string> = {
  tipo: "Tipo de dado",
  forca: "Força e decisão",
  papel: "Como aparece",
  chaves: "Tabela",
  matriz: "Matriz",
  ligacoes: "Ligações",
  tempo: "Linha do tempo",
  mensagens: "Mensagens em comum",
  provas: "Provas",
};
export const nomeDoPainel = (id: string) => NOMES[id] ?? id;

// A esquerda é um pouco mais larga que a da Análise: a aba "Força e decisão" precisa caber.
const PROPORCOES = { esq: 0.2, esqA: 0.5, detH: 0.52, detV: 0.42 };

export function montar(api: DockviewApi, disposicao: Disposicao, titulo: (id: string) => string, grupos: typeof GRUPOS = GRUPOS) {
  montarTresPartes(api, disposicao, titulo, { ...grupos, det: grupos.provas }, PROPORCOES);
}
