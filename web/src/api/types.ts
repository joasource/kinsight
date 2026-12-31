// Tipos das respostas da API. Migrando para os gerados do contrato (schema.d.ts, de web/openapi.json):
// um tipo daqui vira `export type X = Schemas["X"]` quando a rota correspondente ganha response_model.
import type { components } from "./schema";

export type Schemas = components["schemas"];

export type Papel = "admin" | "usuario";
/** Nível de um usuário num caso; admin tem "escrita" em todos. */
export type NivelAcesso = "leitura" | "escrita";

export type Usuario = Schemas["Usuario"];

export type Preferencias = Schemas["Preferencias"];

export type Meta = Schemas["Meta"];

export type StatusTranscricao = NonNullable<AudioItem["status_transcricao"]>;
/** De onde veio o nome mostrado quando não há rótulo do analista (kinsight.nomes). */
export type OrigemNome = NomeAlternativo["origem"];

export type NomeAlternativo = Schemas["NomeAlternativo"];

export type TipoConversa = Conversa["tipo"];

export type AudioItem = Schemas["AudioItem"];

export type TipoItem = AudioItem["item_tipo"];

export type DadosLigacao = Schemas["DadosLigacao"];

export type Anexo = Schemas["Anexo"];

export type TipoExtracao = Extracao["tipo"];

export type QuadroVideo = Schemas["QuadroVideo"];

export type Extracao = Schemas["Extracao"];

export type SituacaoMidia = Schemas["SituacaoMidia"];
export type EstadoVideo = Schemas["EstadoVideo"];

export type PreviaMidia = Schemas["PreviaMidia"];

export type BuscaAcerto = Schemas["BuscaAcerto"];

// ─── Análise por LLM ─────────────────────────────────────────────────────────

export type TriagemEstado = NonNullable<AudioItem["llm_triagem"]>;

export type LlmResultado = Schemas["LlmResultado"];

export type Categoria = Schemas["Categoria"];

export type PerfilLlm = Schemas["PerfilLlm"];

export type PerfisLlm = Schemas["PerfisLlm"];
export type PerfilCriado = Schemas["PerfilCriado"];

export type DeteccaoJanela = Schemas["DeteccaoJanela"];

export type JanelaAplicada = Schemas["JanelaAplicada"];

export type VereditoComparacao = Schemas["VereditoComparacao"];

export type UltimaComparacao = Schemas["UltimaComparacao"];

export type Janela = Schemas["ValoresJanela"];

export type UltimaCalibracao = Schemas["UltimaCalibracao"];

export type ProvaQualidade = Schemas["ProvaQualidade"];

export type MedidaJanela = Schemas["MedidaJanela"];

export type Calibracao = Schemas["Calibracao"];

export type LadoComparacao = Schemas["LadoComparacao"];

export type Comparacao = Schemas["Comparacao"];

export type AnaliseExec = Schemas["AnaliseExec"];

export type LlmResumo = Schemas["LlmResumo"];
export type NaImagem = Schemas["NaImagem"];
export type Facetas = Schemas["Facetas"];
export type Pastas = Schemas["Pastas"];
export type LinhaTempo = Schemas["LinhaTempo"];
export type Rotina = Schemas["Rotina"];
export type Marcador = Schemas["Marcador"];
export type ListaMarcadores = Schemas["ListaMarcadores"];
export type MarcadorSalvo = Schemas["MarcadorSalvo"];
export type MarcadoresAplicados = Schemas["MarcadoresAplicados"];
export type MarcasDoCaso = Schemas["MarcasDoCaso"];
export type PreviaImportarMarcas = Schemas["PreviaImportarMarcas"];
export type MarcadoresImportados = Schemas["MarcadoresImportados"];
export type PreviaImportarTranscricoes = Schemas["PreviaImportarTranscricoes"];
export type TranscricoesImportadas = Schemas["TranscricoesImportadas"];
export type FiltroPronto = Schemas["FiltroPronto"];
export type FiltrosProntos = Schemas["FiltrosProntos"];
export type ContagemCombinado = Schemas["ContagemCombinado"];

export type EstimativaAnalise = Schemas["EstimativaAnalise"];

export type MemoriaConversa = Schemas["MemoriaConversa"];

export type ConversaSintese = Schemas["ConversaSintese"];

export type VersaoClassificacao = Schemas["VersaoClassificacao"];

export type FalanteVoz = Schemas["FalanteVoz"];

export type AudioDetalhe = Schemas["AudioDetalhe"];
export type Momento = Schemas["Momento"];
export type ItemMomento = Schemas["ItemMomento"];
export type Acesso = Schemas["Acesso"];
export type Acessos = Schemas["Acessos"];
export type IpsComuns = Schemas["IpsComuns"];
export type AparelhoGoogle = Schemas["AparelhoGoogle"];
export type ConsultaGoogle = Schemas["ConsultaGoogle"];
export type RetornosGoogle = Schemas["RetornosGoogle"];
export type FonteUfdr = Schemas["FonteUfdr"];
export type ValorNoCaso = Schemas["ValorNoCaso"];
export type NoCasoGoogle = Schemas["NoCasoGoogle"];
export type DadosGoogle = Schemas["DadosGoogle"];
export type LoginGoogle = Schemas["LoginGoogle"];
export type CertidaoGoogle = Schemas["CertidaoGoogle"];
export type DriveFonte = Schemas["DriveFonte"];
export type BackupFonte = Schemas["BackupFonte"];
export type AtividadeFonte = Schemas["AtividadeFonte"];
export type FotosFonte = Schemas["FotosFonte"];
export type ComparacaoEntregas = Schemas["ComparacaoEntregas"];
export type DiferencaEntrega = Schemas["DiferencaEntrega"];
export type MomentosForaDoPadrao = Schemas["MomentosForaDoPadrao"];
export type MomentoForaDoPadrao = Schemas["MomentoForaDoPadrao"];
export type IdentificadorCitado = Schemas["IdentificadorCitado"];
export type ListaIdentificadores = Schemas["ListaIdentificadores"];
export type IdentificadoresDoItem = Schemas["IdentificadoresDoItem"];
export type LigacaoIdentificador = Schemas["LigacaoIdentificador"];

export type PaginaItens = Schemas["PaginaItens"];

export type IdsItens = Schemas["IdsItens"];
export type PosicaoItem = Schemas["PosicaoItem"];

export type Conversa = Schemas["Conversa"];
export type BuscaConversas = Schemas["BuscaConversas"];

export type ConversaLigada = Schemas["ConversaLigada"];

/** Origem de um item numa coleção: anexo de mensagem, status ou arquivo do aparelho sem mensagem. */
export type OrigemColecao = "mensagens" | "status" | "aparelho";

export type Colecao = Schemas["Colecao"];

export type ItemColecao = Schemas["ItemColecao"];

export type ColecaoDetalhe = Schemas["ColecaoDetalhe"];

export type ConversaDetalhe = Schemas["ConversaDetalhe"];

export type ConversaCompartilhada = Schemas["ConversaCompartilhada"];
export type MembroGrupo = Schemas["MembroGrupo"];

export type Participante = Schemas["Participante"];
export type PixAlerta = Schemas["PixResumo"]["alertas"][number];
export type PixResumo = Schemas["PixResumo"];
export type PixEscolha = Schemas["PixEscolha"];
export type PixImportacao = Schemas["PixImportacao"];
export type PixEvento = Schemas["PixEvento"];
export type PixTitularidade = Schemas["PixTitularidade"];
export type PixChave = Schemas["PixChave"];
export type PixDetalhe = Schemas["PixDetalhe"];

// Painel do caso (faixa + 8 abas), rede e espelhos
export type PainelCaso = Schemas["PainelCaso"];
export type PainelVisao = Schemas["PainelVisao"];
export type PainelPessoas = Schemas["PainelPessoas"];
export type AlvoPainel = Schemas["AlvoPainel"];
export type PainelConteudo = Schemas["PainelConteudo"];
export type PainelTempo = Schemas["PainelTempo"];
export type PainelDinheiro = Schemas["PainelDinheiro"];
export type PainelComunicacao = Schemas["PainelComunicacao"];
export type PainelAndamento = Schemas["PainelAndamento"];
export type PainelCustodia = Schemas["PainelCustodia"];
export type Hashes = Schemas["Hashes"];
export type NoRede = Schemas["NoRede"];
export type ArestaRede = Schemas["ArestaRede"];
export type Rede = Schemas["Rede"];
export type CamadaRede = ArestaRede["camada"];
export type ComunidadeRede = Schemas["ComunidadeRede"];
export type IntermediariosRede = Schemas["IntermediariosRede"];
export type CandidatoIntermediario = Schemas["CandidatoIntermediario"];
export type CaminhosRede = Schemas["CaminhosRede"];
export type VisaoRede = Schemas["VisaoRede"];
export type ResumoVisaoRede = Schemas["ResumoVisaoRede"];
export type EstadoVisaoRede = Schemas["EstadoVisaoRede"];
export type AparelhoRede = Schemas["AparelhoRede"];
export type ItemVinculo = Schemas["ItemVinculo"];
export type ItensVinculo = Schemas["ItensVinculo"];
export type IdentidadeRede = Schemas["IdentidadeRede"];
export type RelacaoRede = Schemas["RelacaoRede"];
export type EntradaRelacao = Schemas["EntradaRelacao"];
export type PapelRede = Schemas["PapelRede"];
export type CandidatoPapel = Schemas["CandidatoPapel"];
export type ItemRefRede = Schemas["ItemRefRede"];
export type ListaRedeIA = Schemas["ListaRedeIA"];
export type EstadoIA = Schemas["RegistroRelacao"]["estado"];
export type Repetidos = Schemas["Repetidos"];
export type GrupoRepetido = Schemas["GrupoRepetido"];
export type OcorrenciasRepetido = Schemas["OcorrenciasRepetido"];
export type PadraoRepetido = Schemas["PadraoRepetido"]["id"];

// Central de processamento e cruzamento de fontes
export type SituacaoEtapas = Schemas["SituacaoEtapas"];
export type Requisito = Schemas["Requisito"];
export type AndamentoCentral = Schemas["Andamento"];
export type UltimaExecucao = Schemas["UltimaExecucao"];
export type RitmoEtapa = Schemas["Ritmo"];
export type Cruzamento = Schemas["Cruzamento"];
export type NumeroCruzado = Schemas["NumeroCruzado"];
export type ArquivoCruzado = Schemas["ArquivoCruzado"];
export type ItemArquivo = Schemas["ItemArquivo"];
export type ParFontes = Schemas["ParFontes"];
export type Dialogo = Schemas["Dialogo"];
export type FonteCruzada = Schemas["FonteCruzada"];

export type Auditoria = Schemas["Auditoria"];
export type FusoInstalacao = Schemas["FusoInstalacao"];

// ─── Casos, fontes e tarefas ─────────────────────────────────────────────────

export type ConfigCaso = Schemas["ConfigCaso"];

export type Caso = Schemas["Caso"];
export type CasoSelecionado = Schemas["CasoSelecionado"];
export type ConfigSalva = Schemas["ConfigSalva"];

export type Fonte = Schemas["Fonte"];
export type ResultadoNoCaso = Schemas["ResultadoNoCaso"];

/** Arquivos do aparelho sem vínculo com mensagem: o que entra (ou entraria) e o que fica de fora. */
export type ResultadoArquivosAparelho = Schemas["ResultadoArquivosAparelho"];
/** Registro dos arquivos do aparelho gravado nos parâmetros da fonte (para a metodologia do relatório). */
export type RegistroArquivosAparelho = ResultadoArquivosAparelho & { regras: string; importado_em: string; importado_por: string | null };

// ─── Várias fontes: o que a fonte nova tem em comum com o caso ───────────────

export type FonteDoCaso = Schemas["FonteDoCaso"];

export type NumeroEmComum = Schemas["NumeroEmComum"];

export type Sobreposicao = Schemas["Sobreposicao"];

export type PreviaUfdr = Schemas["PreviaUfdr"];

export type PreviaTranscricoes = Schemas["PreviaTranscricoes"];

export type EstadoTarefa = Schemas["Tarefa"]["estado"];

export type EventoTarefa = Schemas["EventoTarefa"];

/** Prévia e resultado de cada operação, pelo nome dela (contrato: MapaPrevias e MapaResultados). */
export type Previas = Schemas["MapaPrevias"];
export type Resultados = Schemas["MapaResultados"];
export type NomeOperacao = keyof Resultados;

/** Tarefa com o resultado da sua operação: comparar ``t.operacao`` estreita o tipo de ``t.resultado``. */
export type Tarefa = {
  [K in NomeOperacao]: Omit<Schemas["Tarefa"], "operacao" | "resultado"> & { operacao: K; resultado: Resultados[K] | null };
}[NomeOperacao];

export interface JsonSchemaProp {
  type?: string;
  title?: string;
  description?: string;
  default?: unknown;
  enum?: string[];
  anyOf?: JsonSchemaProp[];
  minimum?: number;
  maximum?: number;
  formato?: "arquivo" | "diretorio" | "perfil_llm" | "conversas" | "contas";
  extensoes?: string[];
}

/** O esquema dos parâmetros é um JSON Schema (pydantic); aqui só o que o formulário usa. */
export type Operacao = Omit<Schemas["Operacao"], "schema"> & {
  schema: { properties: Record<string, JsonSchemaProp>; required?: string[] };
};

export type ItemFs = Schemas["ItemFs"];
export type ListagemFs = Schemas["ListagemFs"];
export type FotosPerfil = Schemas["FotosPerfil"];

// ─── Pessoas e entidades ─────────────────────────────────────────────────────

export type TipoEntidade = Schemas["EntidadeResumo"]["tipo"];
export type TipoIdentificador = Schemas["IdentificadorPerfil"]["tipo"];
export type EstadoSugestao = Schemas["IdentificadorPerfil"]["estado"];
export type EntidadeResumo = Schemas["EntidadeResumo"];
export type Identificador = Schemas["IdentificadorPerfil"];
export type ResolucaoEntidade = Schemas["ResolucaoEntidade"];
export type EntidadePerfil = Schemas["EntidadePerfil"];
export type SugestaoResolucao = Schemas["SugestaoResolucao"];
export type Sugestoes = Schemas["Sugestoes"];
export type NaoIdentificado = Schemas["NaoIdentificado"];

// ─── Síntese (Etapa 3c) ──────────────────────────────────────────────────────

export type TipoFato = Fato["tipo"];
export type EstadoFato = Fato["estado"];
export type EstadoFio = Fio["estado"];

export type SintesePanorama = Schemas["SintesePanorama"];
export type DossieResumo = Schemas["DossieResumo"];
export type Identificacao = Schemas["NomeCitado"];
/** Entrada da síntese ou dos pontos de atenção; na cronologia vem também `data`. */
export type EntradaDossie = Schemas["EntradaDossie"] & { data?: string | null };
export type PessoaDossie = Schemas["PessoaDossie"];
export type RefAudio = Schemas["RefAudio"];
export type Fato = Schemas["Fato"];
export type Fio = Schemas["Fio"];
export type DossieDetalhe = Schemas["DossieDetalhe"];
export type EventoLinha = Schemas["EventoLinha"];
export type Tema = Schemas["Tema"];
export type TemaDetalhe = Schemas["TemaDetalhe"];
export type RelatorioGerado = Schemas["RelatorioGerado"];

/** Vozes (agrupamento por semelhança de voz: pista, não perícia de locutor). */
export type Sugestao = Schemas["SugestaoVoz"];
export type Voz = Schemas["Voz"];
export type VozDetalhe = Schemas["VozDetalhe"];
/** Voz de um áudio numa conversa (falante provável pela semelhança de voz). */
export type VozDoAudio = Schemas["VozDoAudio"];
export type PapelVoz = Schemas["VozNaConversa"]["papel"];
/** Uma voz presente na conversa, com o papel dela ali. */
export type VozNaConversa = Schemas["VozNaConversa"];
export type VozesConversa = Schemas["VozesConversa"];
export type VozesSituacao = Schemas["VozesSituacao"];
export type VozesFortes = Schemas["VozesFortes"];

/** Rostos (detecção e comparação automáticas: pista, não perícia de comparação facial). */
export type Rosto = Schemas["Rosto"];
export type OrigemAnexo = Schemas["OrigemAnexo"];
export type OrigemPerfil = Schemas["OrigemPerfil"];
export type OrigemRosto = OrigemAnexo | OrigemPerfil;
export type Faixa = NonNullable<Rosto["faixa"]>;
export type Marca = NonNullable<Rosto["marca"]>;
export type RostosSituacao = Schemas["RostosSituacao"];
export type RostosDoAnexo = Schemas["RostosDoAnexo"];
export type SugestaoRosto = Schemas["SugestaoRosto"];
export type DocumentoDaSugestao = Schemas["DocumentoDaSugestao"];
export type GrupoRosto = Schemas["GrupoRosto"];
export type GruposRostos = Schemas["GruposRostos"];
export type GrupoDetalhe = Schemas["GrupoDetalhe"];
export type FiltroRostos = Schemas["FiltroRostos"];
export type FotoEnviada = Schemas["FotoEnviada"];
export type BuscaResumo = Schemas["BuscaResumo"];
export type BuscasRostos = Schemas["BuscasRostos"];
export type BuscaDetalhe = Schemas["BuscaDetalhe"];

/** Pacote do caso (.zip) já gerado, em exports/pacotes-caso/. */
export type PacoteCaso = Schemas["PacoteCaso"];
export type PreviaPacoteCaso = Schemas["PreviaPacoteCaso"];
export type PacoteImportado = Schemas["PacoteImportado"];
export type PreviaMoverCaso = Schemas["PreviaMoverCaso"];

// ─── Administração e controle do admin ───────────────────────────────────────

export type UsuarioAdm = Schemas["UsuarioAdm"];
export type AcessoUsuario = Schemas["AcessoUsuario"];
export type AcessoCaso = Schemas["AcessoCaso"];
export type PainelTokens = Schemas["PainelTokens"];
export type TokenAcesso = Schemas["TokenAcesso"];
export type CasoDoPainel = Schemas["CasoDoPainel"];
export type ChaveToken = Schemas["ChaveToken"];
export type UsoToken = Schemas["UsoToken"];
export type Execucao = Schemas["Execucao"];
export type EntradaLog = Schemas["EntradaLog"];
export type LogInstancia = Schemas["LogInstancia"];
export type Sobre = Schemas["Sobre"];
export type EstadoModo = Schemas["EstadoModo"];
export type OperacaoAdmin = Schemas["OperacaoAdmin"];
export type OperacaoAdminDetalhe = Schemas["OperacaoAdminDetalhe"];
export type LinhaOperacao = Schemas["LinhaOperacao"];
export type Backup = Schemas["Backup"];
export type PreviaBackup = Schemas["PreviaBackup"];
export type Pendencia = Schemas["Pendencia"];
export type ResultadoAcao = Schemas["ResultadoAcao"];
export type TabelaDados = Schemas["TabelaDados"];
export type PaginaDados = Schemas["PaginaDados"];
export type ContagensProdutos = Schemas["ContagensProdutos"];

// ─── Leitor (assistente de exportação) ───────────────────────────────────────

export type ModeloRecorte = Schemas["ModeloRecorte"];
export type OpcoesLeitor = Schemas["OpcoesLeitor"];
export type Remetente = Schemas["Remetente"];
export type PacoteLeitor = Schemas["PacoteLeitor"];
export type ConversaLeitor = Schemas["ConversaLeitor"];
export type PacotePortatil = Schemas["PacotePortatil"];
export type OpcoesMarkdown = Schemas["OpcoesMarkdown"];
export type ConversaMarkdown = Schemas["ConversaMarkdown"];
export type ModeloMarkdown = Schemas["ModeloMarkdown"];
export type PacoteMarkdown = Schemas["PacoteMarkdown"];

// ─── Calibração da IA ────────────────────────────────────────────────────────

export type AmostraRef = Schemas["AmostraRef"];

export type ItemRef = Schemas["ItemRef"];

export type ParaRotular = Schemas["ParaRotular"];

export type VizinhosRef = Schemas["VizinhosRef"];

export type MetricasRef = Schemas["MetricasRef"];

export type ErroRef = Schemas["ErroRef"];

export type RelatorioRef = Schemas["RelatorioRef"];

export type ResultadoExperimento = Schemas["ResultadoExperimento"];

export type ExperimentoRef = Schemas["ExperimentoRef"];

export type TipoTermo = TermoGlossario["tipo"];

export type TermoGlossario = Schemas["TermoGlossario"];

export type Glossario = Schemas["Glossario"];

export type ExemploTermo = Schemas["ExemploTermo"];

// ─── Transcrição (versões e avaliação às cegas) ─────────────────────────────

export type SituacaoTranscricao = Schemas["SituacaoTranscricao"];

export type Avaliacao = Schemas["Avaliacao"];

export type ContagemAvaliacao = Schemas["ContagemAvaliacao"];

export type AvaliacaoCriada = Schemas["AvaliacaoCriada"];

// Consumo de IA (uso_ia; só o admin)
export type ConsumoIa = Schemas["ConsumoIa"];
export type ProvedorConsumo = Schemas["ProvedorConsumo"];
export type TarefaConsumo = Schemas["TarefaConsumo"];

// ─── E-mails ─────────────────────────────────────────────────────────────────

export type CaixasEmail = Schemas["Caixas"];
export type FioEmail = Schemas["FioEmail"];
export type FiosEmail = Schemas["FiosEmail"];
export type FioAbertoEmail = Schemas["FioAberto"];
export type MensagemEmail = Schemas["Mensagem"];
export type AnexoEmail = Schemas["AnexoEmail"];
export type OriginalEmail = Schemas["OriginalEmail"];

export type RaizArquivos = Schemas["RaizArquivos"];
export type PastaArquivos = Schemas["PastaArquivos"];
export type SubpastaArquivos = Schemas["SubpastaArquivos"];
export type ArquivoAcervo = Schemas["ArquivoAcervo"];
export type LocalArquivos = Schemas["LocalArquivos"];

export type ContaNotas = Schemas["ContaNotas"];
export type AnexoNota = Schemas["AnexoNota"];
export type NotaResumo = Schemas["NotaResumo"];
export type NotaCompleta = Schemas["NotaCompleta"];
export type ListaNotas = Schemas["ListaNotas"];
export type LocalNota = Schemas["LocalNota"];

export type CalendarioAcervo = Schemas["CalendarioAcervo"];
export type Calendarios = Schemas["Calendarios"];
export type EventoAcervo = Schemas["EventoAcervo"];
export type ListaEventos = Schemas["ListaEventos"];
export type LocalEvento = Schemas["LocalEvento"];

export type ContaFotos = Schemas["ContaFotos"];
export type FiltrosFotos = Schemas["FiltrosFotos"];
export type FotoAcervo = Schemas["FotoAcervo"];
export type PaginaFotos = Schemas["PaginaFotos"];
export type LocalFotos = Schemas["LocalFotos"];

export type RegistroAtividade = Schemas["RegistroAtividade"];
export type PaginaAtividade = Schemas["PaginaAtividade"];
export type LocalAtividade = Schemas["LocalAtividade"];
export type PainelAtividadeAparelho = Schemas["PainelAtividadeAparelho"];
export type LinhaDoTempoAtividadeAparelho = Schemas["LinhaDoTempoAtividadeAparelho"];
export type EventoAtividadeAparelho = Schemas["EventoAtividadeAparelho"];

// ─── Cruzamento entre casos ──────────────────────────────────────────────────

export type CasoDoCruzamento = Schemas["CasoDoCruzamento"];
export type CruzamentoEntreCasos = Schemas["CruzamentoEntreCasos"];
export type ChaveCruzada = Schemas["ChaveCruzada"];
export type ParDeCasos = Schemas["ParDeCasos"];
export type ForcaCruzada = ParDeCasos["forca"];
export type FacetasDoCruzamento = Schemas["FacetasDoCruzamento"];
export type ParNaMatriz = Schemas["ParNaMatriz"];
export type OndeAparece = Schemas["OndeAparece"];
export type ChaveComProvas = Schemas["ChaveComProvas"];
export type PapelComProvas = Schemas["PapelComProvas"];
export type Prova = Schemas["Prova"];
export type AnexoDaProva = Schemas["AnexoDaProva"];
export type ChaveIgnorada = Schemas["ChaveIgnorada"];
export type ChaveDescartada = Schemas["ChaveDescartada"];
export type IndexacaoPedida = Schemas["IndexacaoPedida"];
export type MensagensEmComum = Schemas["MensagensEmComum"];
export type ConversasEmComum = MensagensEmComum["conversas"][number];
export type ListaDeMensagensEmComum = Schemas["ListaDeMensagensEmComum"];
export type MensagemCasada = Schemas["MensagemCasada"];
export type LadoDaMensagem = Schemas["LadoDaMensagem"];
export type Diferenca = MensagemCasada["diferencas"][number];
export type FiltroDeDiferenca = Diferenca | "qualquer";
