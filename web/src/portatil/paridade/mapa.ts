// Mapa de paridade entre a Análise ao vivo e a Análise do Caso portátil (docs/caso-portatil.md, seção 12, "Análise igual à ao vivo").
// Cada coisa que a página Análise usa (chave de filtro, ponto da API, preferência) tem uma classe:
//   A = já igual no pacote · B = vem de graça quando o adaptador responde o ponto (22.2) · C = exige dado novo no pacote
//   D = não se aplica a um pacote somente leitura (22.6).
// `mapa.test.ts` lê o código da interface e falha se algo existir lá sem entrada aqui (a interface ganhou função sem decisão)
// ou se a entrada aqui sumiu de lá (mapa velho). Acrescentar função na interface = acrescentar a linha aqui, com a classe.

import type { Filtros } from "@/lib/filtros";

export type Classe = "A" | "B" | "C" | "D";
export interface Entrada {
  classe: Classe;
  nota: string;
}
/** Etapa do plano (22.5) em que o ponto passa a ser respondido; `null` quando não se responde (D) ou já vale (A). */
export interface Ponto extends Entrada {
  etapa: number | null;
}

/** Chaves de `Filtros` (CHAVES em lib/filtros.ts). */
export const FILTROS: Record<keyof Filtros, Entrada> = {
  contas: { classe: "B", nota: "contas do aparelho (faceta conta)" },
  conversas: { classe: "B", nota: "conversas (faceta conversa)" },
  tipos: { classe: "B", nota: "tipo do item" },
  itens: { classe: "B", nota: "tipo do item (audio, texto, imagem…), separados por vírgula" },
  conteudo: { classe: "B", nota: "natureza do item (conversa, e-mail, ligação, arquivos…): conteudoDoItem espelha SQL_CONTEUDO" },
  de: { classe: "B", nota: "período, início" },
  ate: { classe: "B", nota: "período, fim" },
  q: { classe: "B", nota: "busca de texto comum (seção 21)" },
  status: { classe: "B", nota: "status da transcrição/mídia" },
  origem: { classe: "C", nota: "origem do item na fonte: coluna nova" },
  dur_min: { classe: "B", nota: "duração mínima" },
  dur_max: { classe: "B", nota: "duração máxima" },
  espelhado: { classe: "B", nota: "item espelhado em outra fonte" },
  localizado: { classe: "C", nota: '"localizado" real do arquivo: coluna nova' },
  verificado: { classe: "B", nota: "verificado; grava local (etapa 7)" },
  relevancia_min: { classe: "B", nota: "minha relevância; grava local (etapa 7)" },
  tag: { classe: "B", nota: "marcador" },
  hora_de: { classe: "B", nota: "hora do dia, início" },
  hora_ate: { classe: "B", nota: "hora do dia, fim (pode virar a meia-noite)" },
  dia_semana: { classe: "B", nota: "dia da semana" },
  rotina: { classe: "B", nota: "vários retângulos dia × hora do mapa da Rotina" },
  sha256: { classe: "C", nota: "MD5 ou SHA-256 do item ou anexo (máscara lida do pacote)" },
  llm_rel_min: { classe: "B", nota: "relevância da IA" },
  categoria: { classe: "B", nota: "categoria da triagem" },
  triagem: { classe: "B", nota: "triagem" },
  analisado: { classe: "B", nota: "analisado pela IA" },
  com_midia: { classe: "B", nota: "tem mídia" },
  voz_remetente: { classe: "B", nota: "voz do remetente" },
  remetentes: { classe: "B", nota: "remetentes" },
  com_remetente: { classe: "B", nota: "tem remetente" },
  com_tag: { classe: "B", nota: "tem marcador" },
  com_relevancia: { classe: "B", nota: "tem relevância" },
  modo: { classe: "D", nota: "busca por significado/híbrida precisa de embeddings (22.6); só o modo texto vale" },
  entidade: { classe: "C", nota: "pessoa: contagem viva carrega as fatias (22.4)" },
  identificador: { classe: "C", nota: "identificador: contagem viva carrega as fatias (22.4)" },
  pendente: { classe: "D", nota: "pendente da Central de processamento" },
  apagado: { classe: "B", nota: "apagados/carved" },
  so_miniatura: { classe: "B", nota: "só miniatura (backup)" },
  compartilhado: { classe: "B", nota: 'Drive compartilhado (pacote com os detalhes, camada "origem")' },
  transcricao_manual: { classe: "B", nota: "transcrição escrita à mão neste navegador (editor do leitor)" },
  na_imagem: { classe: "B", nota: "na imagem (IA de visão)" },
  e_na_imagem: { classe: "B", nota: "na imagem: tem que ter cada um" },
  nao_na_imagem: { classe: "B", nota: "na imagem: não pode ter" },
  e_categoria: { classe: "B", nota: "categoria: tem que ter cada uma" },
  nao_categoria: { classe: "B", nota: "categoria: não pode ter" },
  e_tag: { classe: "B", nota: "marcador: tem que ter cada um" },
  nao_tag: { classe: "B", nota: "marcador: não pode ter" },
  e_lugar_reconhecido: { classe: "D", nota: "lugar reconhecido: fora do pacote, como o próprio lugar" },
  nao_lugar_reconhecido: { classe: "D", nota: "lugar reconhecido: fora do pacote, como o próprio lugar" },
  nao_itens: { classe: "B", nota: "tipo de item: fica de fora" },
  categoria_gmail: { classe: "B", nota: 'categoria do Gmail: filtro e contagem (camada "origem")' },
  atividade: { classe: "B", nota: 'grupo da Minha Atividade (camada "origem")' },
  lugar_consultado: { classe: "B", nota: 'lugar consultado na Minha Atividade (camada "origem")' },
  possivel_menor: { classe: "D", nota: "sugestão de prioridade de revisão: fora do pacote por decisão" },
  tipo_imagem: { classe: "D", nota: "tipo de imagem da IA de visão: o pacote não leva o dado" },
  e_tipo_imagem: { classe: "D", nota: "tipo de imagem: tem que ter cada um (o pacote não leva o dado)" },
  nao_tipo_imagem: { classe: "D", nota: "tipo de imagem: não pode ter (o pacote não leva o dado)" },
  lugar_reconhecido: { classe: "D", nota: "palpite do Google pela imagem: fora do pacote por decisão (plano do Google, 11.2)" },
  com_lugar_reconhecido: { classe: "D", nota: "palpite do Google pela imagem: fora do pacote por decisão (plano do Google, 11.2)" },
  fora_da_triagem: { classe: "B", nota: "fora da triagem" },
  fontes: { classe: "B", nota: "fontes" },
  pastas: { classe: "D", nota: "árvore de pastas: só na Análise ao vivo; o pacote fica com a lista de fontes" },
  duplicatas: { classe: "C", nota: "duplicatas: coluna/fatia leve (22.4)" },
  combinado: { classe: "B", nota: "combinado em blocos E/OU/NÃO; motor de blocos na etapa 3" },
  rostos: { classe: "B", nota: "com o servir.py e o arquivo de vetores ao lado, a busca roda no servidor local (aoVivo.ts); sem eles a entrada some" },
  e_rostos: { classe: "B", nota: "com o servir.py e o arquivo de vetores ao lado, a busca roda no servidor local (aoVivo.ts); sem eles a entrada some" },
};

/** Pontos da API que a Análise e seus componentes chamam (parâmetros de caminho como `{}`; sem query). */
export const API: Record<string, Ponto> = {
  "GET /audios": {
    classe: "B",
    etapa: 1,
    nota: "páginas da tabela; filtros e ordem na etapa 2. Divergências conhecidas (etapa 8): nome do remetente (o pacote grava o rótulo do exportador), status_msg e fonte/conta/tipo da conversa quando só há um valor (coluna omitida), de_titular nulo, ordem por relevância do analista",
  },
  "GET /audios/ids": { classe: "B", etapa: 2, nota: "seleção de todos os resultados" },
  "GET /audios/posicao": { classe: "B", etapa: 2, nota: "posição do item na lista (ir para o item)" },
  "GET /audios/pastas": { classe: "D", etapa: null, nota: "árvore de pastas da aba Fontes; o pacote fica com a lista de fontes" },
  "GET /audios/facetas": { classe: "B", etapa: 2, nota: "listas à esquerda, funil das colunas, seções do filtro" },
  "GET /audios/combinado": { classe: "B", etapa: 3, nota: "contagem de cada bloco do combinado" },
  "GET /audios/filtros-prontos": { classe: "B", etapa: 3, nota: "combo Filtro" },
  "GET /audios/na-imagem": { classe: "B", etapa: 2, nota: "lista Na imagem" },
  "GET /audios/rotina": { classe: "B", etapa: 5, nota: "mapa de calor" },
  "GET /audios/linha-tempo": { classe: "B", etapa: 5, nota: "linha do tempo" },
  "GET /audios/{}": { classe: "B", etapa: 1, nota: "detalhe do item (base: analise/itemCompleto.ts)" },
  "GET /audios/{}/parecidos": {
    classe: "C",
    etapa: 6,
    nota: "conferido no servidor: é busca por embeddings. O pacote responde que não há índice; os vizinhos pré-calculados (22.7-5) entram na etapa 8",
  },
  "GET /momento": { classe: "B", etapa: 5, nota: "no mesmo momento" },
  "GET /casos": { classe: "D", etapa: null, nota: "lista de casos: o pacote tem um só (CasoFixo)" },
  "GET /instancia/fuso": { classe: "D", etapa: null, nota: "fuso da instalação: o do pacote vem de /meta (timezone)" },
  "POST /auth/login": { classe: "D", etapa: null, nota: "o pacote não tem login (/auth/me devolve o leitor)" },
  "POST /auth/logout": { classe: "D", etapa: null, nota: "o pacote não tem login" },
  "GET /caso": { classe: "B", etapa: 1, nota: "subconjunto: só as categorias (briefing e o resto da configuração são do caso e não vão no pacote)" },
  "GET /meta": { classe: "B", etapa: 1, nota: "metadados do caso" },
  "GET /fontes": { classe: "B", etapa: 1, nota: "fontes" },
  "GET /marcadores": { classe: "B", etapa: 1, nota: "marcadores do caso + locais" },
  "GET /identificadores/item/{}": {
    classe: "C",
    etapa: 6,
    nota: "o pacote responde lido=false (ainda não lido) até a etapa 8 gravar os identificadores de cada item",
  },
  "GET /anexos/{}/item": { classe: "B", etapa: 6, nota: "ir do anexo ao item" },
  "GET /preferencias": { classe: "B", etapa: 4, nota: "o adaptador passa a guardar e devolver (22.3)" },
  "PUT /preferencias/{}": { classe: "B", etapa: 4, nota: "guarda no armazém do pacote" },
  "GET /llm/itens/{}/versoes": { classe: "D", etapa: null, nota: "versões da análise da IA: o pacote responde lista vazia" },
  "GET /anexos/{}/extracoes": { classe: "B", etapa: 6, nota: "texto extraído do anexo, do que o detalhe leu (o anexo da lista não tem)" },
  "POST /anexos/{}/extracoes/{}/usar": {
    classe: "D",
    etapa: null,
    nota: "trocar a extração em uso: do analista, no servidor (o pacote recusa: somente leitura)",
  },
  "PUT /anexos/{}/extracoes/{}": { classe: "D", etapa: null, nota: "corrigir o texto extraído: do analista, no servidor (recusado)" },
  "POST /rostos/marcar": { classe: "D", etapa: null, nota: "marcar rosto: do analista, no servidor (recusado)" },
  "POST /rostos/filtro": {
    classe: "B",
    etapa: 8,
    nota: "com o servir.py e o arquivo de vetores ao lado, a busca roda no servidor local (aoVivo.ts); sem eles a entrada some",
  },
  "GET /rostos/filtro": {
    classe: "B",
    etapa: 8,
    nota: "com o servir.py e o arquivo de vetores ao lado, a busca roda no servidor local (aoVivo.ts); sem eles a entrada some",
  },
  "POST /rostos/{}/grupo": { classe: "D", etapa: null, nota: "agrupar rosto: do analista, no servidor (recusado)" },
  "GET /rostos/anexo/{}": { classe: "B", etapa: 8, nota: "rostos por anexo: com a camada biometria_grupos o pacote os leva; sem ela responde vazio e avisa" },
  "GET /tarefas": { classe: "D", etapa: null, nota: "tarefas em andamento (faixa de tarefas): o pacote responde lista vazia" },
  "GET /tarefas/{}": { classe: "D", etapa: null, nota: "acompanhar tarefa em andamento" },
  "POST /tarefas": { classe: "D", etapa: null, nota: "Processar…, exportar, análise: operações do servidor" },
  "POST /audios/lote": {
    classe: "B",
    etapa: 7,
    nota: "minha relevância, verificado e marcar: gravam só neste navegador (revisaoLocal.ts), por cima do que o analista deixou",
  },
  "POST /marcadores/aplicar": { classe: "B", etapa: 7, nota: "marcar/tirar: grava local (seção 21.5)" },
  "PATCH /marcadores/{}": { classe: "B", etapa: 7, nota: "renomear e mudar a cor de um marcador do leitor (só neste navegador); o do analista é recusado" },
  "POST /marcadores": { classe: "B", etapa: 7, nota: "criar marcador do leitor (só neste navegador)" },
  "DELETE /marcadores/{}": { classe: "B", etapa: 7, nota: "apagar marcador do leitor; o do analista é recusado" },
};

/** Preferências `analise.*` e `filtros.*` lembradas pela página (etapa 4: o adaptador as guarda por pacote). */
export const PREFERENCIAS: Record<string, Entrada> = {
  "analise.abrir": { classe: "B", nota: "o que abrir ao selecionar" },
  "analise.cabecalho": { classe: "B", nota: "cabeçalho da Análise" },
  "analise.cabecalho.recolhido": { classe: "B", nota: "cabeçalho recolhido" },
  "analise.pastas.subpastas": { classe: "D", nota: "árvore de pastas, só ao vivo" },
  "analise.cinza": { classe: "B", nota: "mídia em cinza" },
  "analise.desfoque": { classe: "B", nota: "mídia desfocada" },
  "analise.disposicao": { classe: "B", nota: "disposição das áreas" },
  "analise.galeria": { classe: "B", nota: "galeria" },
  "analise.galeria.colunas": { classe: "B", nota: "colunas da galeria" },
  "analise.layout": { classe: "B", nota: "arranjo dockview" },
  "analise.linha.granularidade": { classe: "B", nota: "linha do tempo" },
  "analise.linha.serie": { classe: "B", nota: "linha do tempo" },
  "analise.marcadores": { classe: "B", nota: "marcadores à vista" },
  "analise.maximizar": { classe: "B", nota: "maximizar painel" },
  "analise.menu": { classe: "B", nota: "menu de contexto" },
  "analise.midia.info": { classe: "B", nota: "informações da mídia" },
  "analise.tabela.larguras": { classe: "B", nota: "largura das colunas da tabela" },
  "analise.momento.aproximados": { classe: "B", nota: "no mesmo momento" },
  "analise.momento.minutos": { classe: "B", nota: "no mesmo momento" },
  "analise.relacionamentos": { classe: "B", nota: "aba de relacionamentos" },
  "analise.selecionar": { classe: "B", nota: "modo de seleção" },
};

/** Painéis e entradas de menu (levantados à mão da leitura de Analise.tsx; sem fonte estruturada para extrair). */
/** A página E-mails no pacote (`portatil/emails.ts` responde): os pontos que ela usa, com as mesmas classes. */
export const API_EMAILS: Record<string, Entrada> = {
  "GET /emails/caixas": { classe: "B", nota: "gravado por conta, com os marcadores de quem lê somados" },
  "GET /emails": { classe: "B", nota: "lista gravada, filtrada e paginada no navegador" },
  "GET /emails/fio/{}": { classe: "B", nota: "fios em blocos; o anexo e o .eml apontam para os arquivos copiados" },
  "GET /emails/{}/original": { classe: "C", nota: "só com a opção do HTML original" },
  "POST /tarefas": { classe: "D", nota: "montar fios: o botão não aparece no pacote" },
};

export const PAINEIS: Record<string, Entrada> = {
  "Barra de filtros (FilterBar)": { classe: "B", nota: "busca com histórico, ir para o item, seções, chips, Limpar" },
  "Combo Filtro (ComboFiltro)": { classe: "B", nota: "prontos, salvos e combinados" },
  "Filtro rápido e Salvos": { classe: "B", nota: "pelas preferências (etapa 4)" },
  "Filtro combinado em janela": { classe: "B", nota: "blocos com contagem (etapa 3)" },
  "Filtro por rosto (FiltroRosto)": { classe: "B", nota: "só pelo servir.py com o .vetores ao lado; foto nova também exige modelos-rostos/" },
  "Funil nas colunas": { classe: "B", nota: "/audios/facetas" },
  "Listas à esquerda": { classe: "B", nota: "ListaFaceta/ListaNivel" },
  "Painel Filtros": { classe: "B", nota: "PainelFiltros" },
  "Tabela, galeria, linha do tempo, rotina": { classe: "B", nota: "etapas 1, 5" },
  "Visualizador (tela cheia, zoom, setas, informações)": { classe: "B", nota: "etapa 5" },
  "Aba Texto com ocorrências e F3": { classe: "B", nota: "etapa 6" },
  "Na conversa, Anexos, Respostas, No mesmo momento": { classe: "B", nota: "etapas 5 e 6" },
  "Duplicatas, Fontes, Identificadores do item": { classe: "C", nota: "etapa 6, coluna/fatia por item" },
  Parecidos: { classe: "C", nota: "etapa 6, depende de conferir o servidor" },
  "Marcar, tirar, teclas 0–9, cor": { classe: "B", nota: "grava local (etapa 7)" },
  "Minha relevância e verificado": { classe: "B", nota: "grava local (etapa 7)" },
  "Menus de contexto e atalhos": { classe: "B", nota: "mesmo código" },
  "Busca por significado e híbrida": { classe: "D", nota: "22.6" },
  "Pendente da Central e Processar…": { classe: "D", nota: "22.6" },
  "Gerenciar marcadores do caso": { classe: "D", nota: "22.6" },
  "Relatório DOCX/XLSX": { classe: "D", nota: "22.6; o pacote leva o leitor e o CSV" },
};
