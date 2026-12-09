import type { AudioItem } from "@/api/types";

// Dados fabricados para o teste da página Análise (Analise.test.tsx): só o que a tabela e o menu leem.
export const item = (id: number, p: Partial<AudioItem> = {}) =>
  ({
    id,
    tags: [],
    de_titular: 0,
    remetente: null,
    remetente_nome: "Ana",
    item_tipo: "texto",
    texto: `mensagem ${id}`,
    transcricao: null,
    anexos: [],
    conversa_id: 7,
    conversa_nome: "Grupo Obra",
    fonte_id: 1,
    ts_local: "2024-05-06T10:00:00",
    ts_epoch: 1715000000 + id,
    relevancia: null,
    verificado: false,
    tem_arquivo: false,
    ...p,
  }) as unknown as AudioItem;

/** Página de resultado como o servidor devolve em /audios. */
export const pagina = (itens: AudioItem[], total = itens.length, offset = 0) => ({ itens, total, offset, limit: 200 });

/** Item como /audios/{id} devolve: o item mais o que o liga a outros (tudo vazio por padrão). */
export const detalhe = (id: number, p: Record<string, unknown> = {}) => ({
  ...item(id),
  contexto_antes: [],
  contexto_depois: [],
  ocorrencias: [],
  respondido_por: [],
  resposta_a: null,
  outras_fontes: [],
  conversa_tipo: "grupo",
  conta: "Conta",
  conversa: "Grupo Obra",
  nota: "",
  llm: null,
  detalhes: {},
  regex: {},
  hashes: {},
  ...p,
});
