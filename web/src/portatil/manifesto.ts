// O manifesto dos módulos do pacote (dados/manifesto-modulos.js): o que há no pacote e o recorte aplicado.

export interface ModuloPacote {
  chave: string;
  titulo: string;
  descricao: string;
  fase: string;
  pronto: boolean;
  presente: boolean;
  pagina: string | null;
}

export interface ManifestoPacote {
  versao_formato: number;
  caso: string;
  /** Identifica este pacote no navegador (as marcações de quem abre ficam por ele). */
  pacote_id?: string;
  /** O caso a que o pacote pertence (igual em todos os pacotes dele): as marcações só valem entre pacotes do mesmo caso. Pacote anterior não o traz. */
  caso_uid?: string;
  gerado_em: string;
  /** O fuso do caso (as datas do pacote já estão nele); pacote anterior não o traz. */
  fuso?: string;
  gerado_por: string | null;
  versao_kinsight: string;
  recorte: {
    parcial: boolean;
    descricao: string[];
    modelo_titulo: string | null;
    mensagens_fora: number;
    camadas: string[];
    predefinicao?: { chave: string; titulo: string; alterada: boolean } | null; // a predefinição de que o analista partiu
  };
  modulos: ModuloPacote[];
  conteudo: Record<string, number>;
  conversas_acervo?: number[]; // conversas de acervo (não são diálogo): só na Análise e no Explorador; pacote antigo não traz
  painel_abas?: string[]; // abas do Painel que o pacote leva
  sintese_abas?: string[]; // abas da Síntese: fatos e tempo sempre; temas, fios e dossiês só no pacote do caso inteiro
  contatos?: { contatos: number; ligacoes: number; apagados: number } | null; // linhas das três listas do módulo Contatos
  emails?: {
    fios: number;
    emails: number;
    mensagens: number;
    contas: number;
    originais_html: number;
    so_cabecalho: number;
    html: boolean;
    eml?: number;
    anexos?: number;
    com_anexos?: boolean;
    com_eml?: boolean;
  } | null; // o módulo E-mails
  rede?: { nos: number; arestas: number; visoes: number } | null; // a rede do recorte e as visões salvas do módulo Rede
  cruzamento?: { varias: boolean; fora_do_padrao: boolean; em_volta: number; acessos?: number } | null; // o módulo Cruzamento: o que o pacote leva
  biometria?: { pessoas: number; com_rosto: number; com_voz: number; recortes: number } | null; // as pessoas confirmadas pela voz e pelo rosto
  biometria_grupos?: { grupos_rosto: number; rostos: number; grupos_voz: number; audios_com_voz: number; recortes: number } | null; // os grupos de rosto e de voz (camada biometria_grupos)
  explorador?: number | null; // linhas da tabela do Explorador
  identificadores?: { total: number; gravados: number } | null; // valores no recorte × os que a lista do pacote guarda
  aparelhos: { fonte_id: number; nome: string | null; fabricante: string | null; modelo: string | null; imei: string | null }[];
  fontes: { id: number; tipo: string; rotulo: string | null; sha256: string | null }[];
  copias_divergentes: number;
}

/** Versão do formato que este visualizador entende; pacote mais novo é avisado, não quebrado. */
export const VERSAO_FORMATO_ENTENDIDA = 2;

export function lerManifesto(): ManifestoPacote | null {
  return (window.K?.dados?.["/portatil/manifesto"] as ManifestoPacote | undefined) ?? null;
}

export const temModulo = (m: ManifestoPacote | null, chave: string): boolean => !!m?.modulos.some((x) => x.chave === chave && x.presente);
