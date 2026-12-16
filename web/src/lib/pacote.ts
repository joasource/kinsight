/** Dentro do Caso portátil (o `window.K` do pacote existe): as páginas são só leitura, sem o servidor que recalcularia filtros,
 * escolhas de aparelho e provas; as que dependem disso escondem o controle em vez de deixá-lo pedir o que o pacote não tem. */
export const emPacote = () => typeof window !== "undefined" && !!(window as unknown as { K?: unknown }).K;

/** Aberto pelo servir.py com o arquivo de vetores ao lado: a busca de rosto (entre os rostos do pacote) funciona (portatil/aoVivo.ts). */
export const rostoAoVivo = () => typeof window !== "undefined" && !!(window as unknown as { K_ROSTO_AO_VIVO?: boolean }).K_ROSTO_AO_VIVO;

/** O servidor local também acha o rosto de uma foto nova (tem os modelos ao lado): o envio de foto aparece no pacote. */
export const fotoAoVivo = () => typeof window !== "undefined" && !!(window as unknown as { K_FOTO_AO_VIVO?: boolean }).K_FOTO_AO_VIVO;

/** Esconde o que busca rosto: no pacote sem servidor local não há quem compare os vetores. */
export const semBuscaDeRosto = () => emPacote() && !rostoAoVivo();

/** O pacote leva a tabela dos itens (módulo Explorador)? Sem ela não há como abrir um item pelo número. Fora do pacote, sempre. */
export const pacoteTemItens = () => !emPacote() || "/portatil/explorador" in ((window as unknown as { K?: { dados?: object } }).K?.dados ?? {});

/** A conversa que sustenta uma ligação da rede, como o pacote a gravou (`/portatil/rede/conversas`): o nome e se é grupo. */
export function conversaDaRede(id: number): { nome: string; grupo: boolean } | null {
  const dados = (window as unknown as { K?: { dados?: Record<string, unknown> } }).K?.dados ?? {};
  return ((dados["/portatil/rede/conversas"] as Record<string, { nome: string; grupo: boolean }> | undefined) ?? {})[String(id)] ?? null;
}

/** O pacote leva a IA da rede (relacionamentos e papéis) e os intermediários só com a camada de IA (ver `export/portatil/rede.py`). Fora do pacote, sempre. */
export const pacoteTemIaDaRede = () => !emPacote() || !!(window as unknown as { K?: { carga?: Record<string, string> } }).K?.carga?.["/portatil/rede-ia#ia"];
export const pacoteTemIntermediarios = () =>
  !emPacote() || "/portatil/rede/intermediarios" in ((window as unknown as { K?: { dados?: object } }).K?.dados ?? {});

/** O pacote leva os momentos fora do padrão (picos e silêncios) só quando é o do caso inteiro (ver `export/portatil/cruzamento.py`). Fora do pacote, sempre. */
export const pacoteTemMomentosForaDoPadrao = () =>
  !emPacote() || "/momento/fora-do-padrao" in ((window as unknown as { K?: { dados?: object } }).K?.dados ?? {});

/** O pacote leva a lista por item de "No mesmo momento" (com o módulo Explorador): o painel da Análise refaz a janela no navegador. */
export const pacoteTemEmVolta = () => !!(window as unknown as { K?: { carga?: Record<string, string> } }).K?.carga?.["/portatil/momento"];
