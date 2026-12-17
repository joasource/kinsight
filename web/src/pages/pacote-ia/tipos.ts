// A seleção da página "Pacote para IA" tem o mesmo formato dos parâmetros da operação exportar_markdown: abrir um modelo
// salvo é só misturar os parâmetros dele com o padrão, e salvar é mandar a seleção como está.

export type Recorte = "tudo" | "marcados" | "relevancia" | "fatos_confirmados";
export type Destino = "arquivo" | "ia_local" | "ia_externa";

export interface Selecao {
  conversas: number[];
  contas: number[];
  fontes: number[];
  tipo_conversa: "todas" | "individual" | "grupo";
  participantes: string[];
  de: string;
  ate: string;
  tipos_item: string[];
  acervos: string[];
  conteudo: string[];
  recorte: Recorte;
  marcadores: string[];
  relevancia_min: number;
  apagados: boolean;
  encaminhadas: boolean;
  duplicatas: boolean;
  atividade_completa: boolean;
  resumo_ia: boolean;
  max_tokens_arquivo: number | null;
  dividir_por: "conversa" | "mes";
  destino: Destino;
}

export const CONTEUDOS_PADRAO = ["texto", "transcricao", "ocr", "pdf", "fala", "descricao"];

export const PADRAO: Selecao = {
  conversas: [],
  contas: [],
  fontes: [],
  tipo_conversa: "todas",
  participantes: [],
  de: "",
  ate: "",
  tipos_item: [],
  acervos: [],
  conteudo: CONTEUDOS_PADRAO,
  recorte: "tudo",
  marcadores: [],
  relevancia_min: 1,
  apagados: true,
  encaminhadas: true,
  duplicatas: false,
  atividade_completa: false,
  resumo_ia: true,
  max_tokens_arquivo: 50000,
  dividir_por: "conversa",
  destino: "arquivo",
};

/** O que vai ao servidor: datas vazias viram nulo; as conversas marcadas na lista são a seleção. */
export function paraParametros(s: Selecao): Record<string, unknown> {
  return { ...s, de: s.de || null, ate: s.ate || null };
}

/** Abre um modelo salvo: campos que o modelo não tem (modelo antigo) ficam com o padrão. */
export function doModelo(parametros: Record<string, unknown>): Selecao {
  const m = { ...PADRAO, ...parametros } as Selecao;
  // contas, fontes, tipo de conversa e participantes saíram da tela: viraram filtros da própria lista; modelo antigo que os usava volta sem eles
  return { ...m, contas: [], fontes: [], tipo_conversa: "todas", participantes: [], de: m.de ?? "", ate: m.ate ?? "", destino: PADRAO.destino };
}

/** Liga ou desliga um valor numa lista, sem repetir. */
export function alternar<T>(lista: T[], v: T): T[] {
  return lista.includes(v) ? lista.filter((x) => x !== v) : [...lista, v];
}
