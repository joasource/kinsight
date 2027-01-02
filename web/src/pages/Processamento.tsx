// Central de processamento: cada etapa do caso (ou de uma conversa) com o que está feito, pendente e
// desatualizado, o botão que completa o que falta e o "Refazer tudo…" (sobrescreve o resultado anterior).
// Caso com várias fontes: "Por etapa" (cada cartão resume quantas fontes têm pendência) ou "Por fonte" (a tabela
// fontes × etapas, com ▶ para rodar uma etapa só numa fonte); a escolha fica nas preferências, por aparelho. O
// seletor (?fontes=1,3, o mesmo do Painel) restringe a Central (contagens e tarefas) aos itens das fontes marcadas;
// sem marcar, todas. Para um item só, o menu Processar fica no próprio item.
// Lê-se de cima: a trilha das etapas leva a cada cartão; os concluídos ficam recolhidos; o que não é o caminho
// principal (Refazer, Versões, importar) fica no menu ⋯; as inclusões (Google Fotos, Promoções, navegação) valem
// para todos os botões; o chip do cabeçalho mostra os pré-requisitos da máquina. A tarefa que roda aparece no cartão
// da etapa (as outras, no topo), o botão estima o tempo e cada cartão diz quando a etapa rodou por último.
import clsx from "clsx";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowRight,
  CircleDashed,
  Dices,
  Eye,
  FileAudio,
  FileText,
  Film,
  Fingerprint,
  Hash,
  Image as ImageIcon,
  KeyRound,
  ListChecks,
  Mic,
  Play,
  ReceiptText,
  RotateCcw,
  ScanFace,
  Search,
  Sparkles,
  Users,
  Images,
  X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "@/api/client";
import type { ConversaDetalhe, SituacaoEtapas } from "@/api/types";
import AdotarTranscricao from "@/components/AdotarTranscricao";
import { ImportarTranscricoes } from "@/components/ImportarTranscricoes";
import { FontesSuspenso, corDaFonte, lerFontes } from "@/components/FontesChips";
import { Cabecalho } from "@/components/Layout";
import NovaAnalise from "@/components/NovaAnalise";
import { useTarefasAtivas } from "@/components/Tarefas";
import { Carregando, Erro } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { nomeConversa, num } from "@/lib/format";
import { usePreferencia } from "@/lib/preferencias";
import { detalheFonte, nomeFonte, useFontes } from "@/lib/fontes";
import { Etapa, type ItemMenu, pendentesDe, Sequencia } from "./processamento/etapas";
import { Contador, NaFila, useLancar, useOperacao, VerBaixaConfianca, VerItens } from "./processamento/comum";
import { TarefasAtivas } from "./processamento/TarefasAtivas";
import { type Alvo, ConfirmarRefazer } from "./processamento/refazer";
import { type EtapaLinha, LinhasFonte, numeros, ResumoFontes } from "./processamento/fontes";
import { type ColunaMatriz, MatrizFontes } from "./processamento/Matriz";
import { CalcularHashes } from "./processamento/Hashes";
import { PrepararMiniaturas } from "./processamento/Miniaturas";
import { TentarDicionario } from "./processamento/Dicionario";
import { TentarForcaBruta } from "./processamento/ForcaBruta";
import { TentarFatura } from "./processamento/Fatura";
import { VerArquivosSenha } from "./processamento/VerSenhas";
import { InformarSenhas } from "./processamento/Senhas";
import { VersoesTranscricao } from "./processamento/Versoes";
import { BaseIped } from "./processamento/BaseIped";
import { AcoesRostos } from "./processamento/Rostos";
import { type Inclusoes, LinhaInclusoes, paramsInclusoes, SEM_INCLUSOES } from "./processamento/Inclusoes";
import { type BlocoTrilha, Trilha } from "./processamento/Trilha";
import { ChipRequisitos, JanelaRequisitos } from "./processamento/Requisitos";
import { estimativa, TarefaNoCartao, tarefasPorEtapa, UltimaExecucaoLinha, useAndamento } from "./processamento/Andamento";

/** Fontes escolhidas mostradas pelo nome ao lado do botão; o resto vira "+N". */
const FONTES_A_VISTA = 3;

export default function Processamento() {
  const { podeEditar, admin } = useAuth();
  const [sp, setSp] = useSearchParams();
  const conversa = Number(sp.get("conversa")) || undefined;
  const fontes = useFontes();
  // Na ordem do id, como na barra de filtros: é ela que dá a cor de cada fonte.
  const opcoesFonte = [...fontes.lista].sort((a, b) => a.id - b.id).map((f) => ({ id: f.id, nome: nomeFonte(f, f.id), detalhe: detalheFonte(f) }));
  // As fontes só valem no caso todo (cada conversa é de uma fonte só).
  const escolhidas = !conversa && fontes.varias ? opcoesFonte.filter((f) => lerFontes(sp.get("fontes")).includes(f.id)) : [];
  const ids = escolhidas.map((f) => f.id);
  const filtrado = ids.length > 0;
  const idsTexto = ids.join(",") || undefined;
  const escolherFontes = (v: number[]) => setSp(v.length ? { fontes: v.join(",") } : {}, { replace: true });
  // O nome da fonte marcada, ou quantas são, para o subtítulo e a sequência.
  const rotuloDoEscopo = !filtrado ? undefined : escolhidas.length === 1 ? escolhidas[0].nome : `${escolhidas.length} fontes`;
  const [listaFontes, setListaFontes] = useState(false);
  const [analise, setAnalise] = useState(false);
  const [adotar, setAdotar] = useState<string | null>(null);
  const [importandoTranscricoes, setImportandoTranscricoes] = useState(false);
  const [versoes, setVersoes] = useState(false);
  const [baseIped, setBaseIped] = useState(false);
  const [refazer, setRefazer] = useState<{ alvo: Alvo; n: number } | null>(null);
  const lancar = useLancar();
  const [paralelo, setParalelo] = useState("");
  // Google Fotos, Promoções e Social do Gmail e navegação: fora por padrão; marcadas, valem para tudo (não ficam salvas).
  const [inclusoes, setInclusoes] = useState<Inclusoes>(SEM_INCLUSOES);
  const { googleFotos, promocoes, atividade } = inclusoes;
  const [requisitos, setRequisitos] = useState(false);
  const operacao = useOperacao();
  const [miniaturas, setMiniaturas] = useState<{ fontes: number[] } | null>(null);
  const [hashes, setHashes] = useState<{ fontes: number[] } | null>(null);
  const [senhas, setSenhas] = useState(false);
  const [dicionario, setDicionario] = useState(false);
  const [forcaBruta, setForcaBruta] = useState(false);
  const [fatura, setFatura] = useState(false);
  const [arquivosSenha, setArquivosSenha] = useState(false);
  // O que foi posto na fila por cada botão (etapa + escopo): fica "na fila" até a tarefa sair das ativas.
  const ativas = useTarefasAtivas();
  const [lancados, setLancados] = useState<{ etapa: Etapa; conversa?: number; fontes: number[]; id: number; em: number }[]>([]);
  const lancarEm = (etapa: Etapa, fs: number[]) =>
    lancar.mutate(
      {
        etapas: [etapa],
        conversa,
        ...(fs.length ? { fontes: fs } : {}),
        ...(etapa === "classificacao" && paralelo ? { paralelo: Math.min(64, Math.max(1, Number(paralelo))) } : {}),
        ...paramsInclusoes(inclusoes),
      },
      { onSuccess: (ts) => setLancados((l) => [{ etapa, conversa, fontes: fs, id: ts[ts.length - 1].id, em: Date.now() }, ...l]) },
    );
  // Vale o que foi lançado no caso todo ou num conjunto de fontes que contém as pedidas.
  const naFila = (etapa: Etapa, fs: number[]) =>
    lancados.find(
      (l) =>
        l.etapa === etapa &&
        l.conversa === conversa &&
        (!l.fontes.length || (fs.length > 0 && fs.every((f) => l.fontes.includes(f)))) &&
        // Até a lista de ativas ser relida depois do lançamento, a tarefa conta como na fila.
        (ativas.dataUpdatedAt < l.em || ativas.data?.some((t) => t.id === l.id)),
    )?.id;
  const {
    data: s,
    error,
    isLoading,
    isPlaceholderData: atualizando,
  } = useQuery({
    queryKey: ["processamento", conversa ?? null, idsTexto ?? null, promocoes, atividade, googleFotos],
    queryFn: () =>
      api.get<SituacaoEtapas>("/processamento", {
        conversa,
        fontes: idsTexto,
        promocoes: promocoes || undefined,
        atividade: atividade || undefined,
        google_fotos: googleFotos || undefined,
      }),
    // Marcar "Incluir…" ou trocar de fonte refaz a conta (alguns segundos em casos grandes): os números de antes
    // ficam na tela, esmaecidos e sem botões de ação, em vez de a página voltar a "Carregando".
    placeholderData: keepPreviousData,
  });
  const conv = useQuery({
    queryKey: ["conversa", conversa],
    queryFn: () => api.get<ConversaDetalhe>(`/conversas/${conversa}`),
    enabled: !!conversa,
  });
  // Tarefa rodando em cada etapa, estimativa dos botões e última execução (numa conversa só, sem histórico: as
  // execuções são do caso).
  const andamento = useAndamento(ativas.data);
  const rodando = tarefasPorEtapa(andamento.data, ativas.data);
  const botao = (etapa: Etapa, rotulo: string, n: number) => {
    if (!podeEditar || n <= 0) return null;
    const fila = naFila(etapa, ids);
    const est = estimativa(andamento.data?.etapas[etapa]?.ritmo, n);
    return fila ? (
      <NaFila id={fila} />
    ) : (
      <button className="btn" disabled={lancar.isPending} onClick={() => lancarEm(etapa, ids)} title={est?.dica}>
        <Play className="size-3.5" /> {rotulo}
        {est && <span className="font-normal text-muted">· {est.texto}</span>}
      </button>
    );
  };
  // Com várias fontes: os cartões só resumem ("3 fontes com pendência") e a tabela fontes × etapas mostra cada uma.
  const [visao, setVisao] = usePreferencia("processamento.visao");
  const rolagem = useRef<HTMLDivElement>(null);
  const verMatriz = visao === "fonte" && !!s?.por_fonte;
  const verPorFonte = () => {
    setVisao("fonte");
    // o link fica no fim de um cartão lá embaixo: a tabela aparece em cima, logo depois da Sequência
    rolagem.current?.scrollTo?.({ top: 0 });
  };
  const resumo = (etapa: EtapaLinha) => (s?.por_fonte ? <ResumoFontes etapa={etapa} fontes={s.por_fonte} verPorFonte={verPorFonte} /> : null);
  const colunas: ColunaMatriz[] = !s
    ? []
    : [
        { etapa: "transcricao" as const, n: 1, curto: "Transcrição", titulo: "Transcrição dos áudios" },
        { etapa: "texto_imagens" as const, n: "2a", curto: "OCR", titulo: "Texto das imagens (OCR)" },
        { etapa: "texto_documentos" as const, n: "2b", curto: "PDF", titulo: "Texto dos documentos (PDF)" },
        { etapa: "fala_videos" as const, n: "2c", curto: "Fala vídeos", titulo: "Fala dos vídeos" },
        { etapa: "descricao" as const, n: 3, curto: "Descrição", titulo: "Descrição por IA" },
        { etapa: "classificacao" as const, n: 4, curto: "Triagem", titulo: "Classificação (triagem por IA)" },
        ...(s.busca ? [{ etapa: "busca" as const, n: 5, curto: "Busca", titulo: "Busca por significado", semBotao: s.busca.parametros_mudaram }] : []),
        ...(s.vozes ? [{ etapa: "vozes" as const, n: 6, curto: "Vozes", titulo: "Vozes" }] : []),
        ...(s.rostos ? [{ etapa: "rostos" as const, n: 7, curto: "Rostos", titulo: "Rostos" }] : []),
        ...(s.identificadores ? [{ etapa: "identificadores" as const, n: 8, curto: "Identificadores", titulo: "Identificadores citados" }] : []),
        { etapa: "sintese" as const, n: s.busca ? 9 : 5, curto: "Síntese", titulo: "Síntese (dossiês das conversas)" },
      ];
  // Miniaturas não são etapa: continuam com uma linha por fonte no cartão delas.
  const linhas = (etapa: EtapaLinha, semBotao = false) =>
    s?.por_fonte ? (
      <LinhasFonte
        etapa={etapa}
        semBotao={semBotao}
        fontes={s.por_fonte}
        opcoes={opcoesFonte}
        escolher={(f) => escolherFontes([f])}
        podeLancar={podeEditar}
        ocupado={lancar.isPending}
        naFila={(e, f) => naFila(e, [f])}
        prepararMiniaturas={(f) => setMiniaturas({ fontes: [f] })}
        calcularHashes={(f) => setHashes({ fontes: [f] })}
        lancar={(e, f) => lancarEm(e, [f])}
      />
    ) : null;
  // Só onde já há algo feito (o que falta é com o botão de cima).
  const refazerTudo = (alvo: Alvo, n: number, feitos: number): ItemMenu | null =>
    podeEditar && n > 0 && feitos > 0
      ? {
          rotulo: "Refazer tudo…",
          aviso: true,
          dica: "Processa de novo todos os itens da etapa, substituindo o resultado atual",
          onClick: () => setRefazer({ alvo, n }),
        }
      : null;
  // O que pede atenção mesmo com tudo feito: o cartão não recolhe e a trilha marca "a conferir".
  const alertas: Partial<Record<Etapa, boolean>> = !s
    ? {}
    : {
        transcricao: s.transcricao.nao_adotadas > 0,
        classificacao: s.classificacao.desatualizados > 0,
        busca: !!s.busca?.parametros_mudaram,
        rostos: !!s.rostos && (s.rostos.erros > 0 || s.rostos.avisos.some((a) => a.tipo !== "gpu")),
        sintese: s.sintese.desatualizados > 0,
      };
  const blocos: BlocoTrilha[] = !s
    ? []
    : colunas.map((c) => ({ ...c, ...numeros(s, c.etapa), falta: pendentesDe(s)[c.etapa], alerta: alertas[c.etapa], rodando: !!rodando[c.etapa] }));
  // Cartões concluídos começam recolhidos; o que o analista abre ou fecha fica até sair da página.
  const [abertos, setAbertos] = useState<Partial<Record<Etapa, boolean>>>({});
  const [irPara, setIrPara] = useState<Etapa | null>(null);
  const ir = (e: Etapa) => {
    setAbertos((a) => ({ ...a, [e]: true }));
    if (verMatriz) setVisao("etapa");
    setIrPara(e);
  };
  useEffect(() => {
    if (!irPara) return;
    document.getElementById(`etapa-${irPara}`)?.scrollIntoView?.({ behavior: "smooth", block: "start" });
    setIrPara(null);
  }, [irPara, verMatriz]);
  const ultima = (e: Etapa) => !conversa && andamento.data?.etapas[e]?.ultima;
  const cartao = (e: Etapa) => {
    const t = rodando[e];
    const u = ultima(e);
    return {
      id: `etapa-${e}`,
      // com tarefa rodando, o cartão não recolhe: o andamento fica à vista
      alerta: !!alertas[e] || !!t,
      aberto: abertos[e],
      onAberto: (v: boolean) => setAbertos((a) => ({ ...a, [e]: v })),
      andamento: (t || u) && (
        <>
          {t && <TarefaNoCartao tarefa={t} />}
          {u && <UltimaExecucaoLinha u={u} />}
        </>
      ),
    };
  };

  return (
    <div className="flex h-full flex-col">
      <Cabecalho
        titulo="Central de processamento"
        sub={
          conversa
            ? `Só a conversa ${conv.data ? nomeConversa(conv.data) : `#${conversa}`}.`
            : rotuloDoEscopo
              ? `Só ${ids.length === 1 ? "a fonte " : ""}${rotuloDoEscopo}: as contagens e os botões tratam só os itens ${ids.length > 1 ? "delas" : "dela"}.`
              : "O que já foi feito em cada etapa do caso, o que falta e o que ficou desatualizado. Para um item só, use o menu Processar no próprio item."
        }
      >
        <ChipRequisitos onAbrir={() => setRequisitos(true)} />
        {conversa ? (
          <>
            <Link to={`/conversas/${conversa}`} className="btn">
              Abrir a conversa
            </Link>
            <button className="btn btn-ghost" onClick={() => setSp({})}>
              Ver o caso todo
            </button>
          </>
        ) : null}
      </Cabecalho>
      {!conversa && fontes.varias && (
        <div className="k-fb flex flex-wrap items-center gap-1.5 border-b border-border px-6 py-3">
          <FontesSuspenso embutido fontes={opcoesFonte} valor={ids} onChange={escolherFontes} aberto={listaFontes} onAberto={setListaFontes} />
          {escolhidas.slice(0, FONTES_A_VISTA).map((f) => (
            <span key={f.id} className="chip min-w-0 max-w-64 text-text" title={f.nome} style={{ borderColor: corDaFonte(opcoesFonte, f.id) }}>
              <span className="size-2 shrink-0 rounded-full" style={{ background: corDaFonte(opcoesFonte, f.id) }} />
              <span className="truncate">{f.nome}</span>
              <button onClick={() => escolherFontes(ids.filter((x) => x !== f.id))} className="text-faint hover:text-danger" aria-label={`Tirar ${f.nome}`}>
                <X className="size-3" />
              </button>
            </span>
          ))}
          {escolhidas.length > FONTES_A_VISTA && (
            <button type="button" className="chip hover:text-text" onClick={() => setListaFontes(true)} title="Ver todas as fontes escolhidas">
              +{escolhidas.length - FONTES_A_VISTA}
            </button>
          )}
        </div>
      )}
      <div ref={rolagem} className="min-h-0 flex-1 overflow-y-auto p-6">
        <div
          className={`relative mx-auto max-w-4xl space-y-3 transition-opacity ${atualizando ? "pointer-events-none opacity-50" : ""}`}
          aria-busy={atualizando}
        >
          {atualizando && (
            <p role="status" className="absolute -top-5 left-0 text-xs text-muted">
              Atualizando os números…
            </p>
          )}
          {error ? (
            <Erro erro={error} />
          ) : isLoading || !s ? (
            <Carregando />
          ) : (
            <>
              <TarefasAtivas exceto={Object.values(rodando).map((t) => t.id)} />
              <Trilha blocos={blocos} ir={ir} />
              <LinhaInclusoes
                valor={inclusoes}
                onChange={setInclusoes}
                // numa conversa escolhida o Google Fotos já entra
                contagens={{
                  googleFotos: conversa ? 0 : s.google_fotos,
                  promocoes: s.classificacao.gmail_promocoes,
                  atividade: s.classificacao.atividade_fora,
                }}
              />
              {podeEditar && <Sequencia inclusoes={inclusoes} key={idsTexto ?? ""} s={s} conversa={conversa} fontes={ids} rotulo={rotuloDoEscopo} />}

              {s.por_fonte && (
                <div className="flex justify-end pt-1">
                  <div className="inline-flex rounded-lg border border-border p-0.5 text-xs" role="group" aria-label="Ver a Central">
                    {(
                      [
                        ["etapa", "Por etapa"],
                        ["fonte", "Por fonte"],
                      ] as const
                    ).map(([v, rotulo]) => (
                      <button
                        key={v}
                        type="button"
                        aria-pressed={visao === v}
                        className={clsx("rounded-md px-3 py-1.5", visao === v ? "bg-accent/15 font-medium text-accent" : "text-muted hover:text-text")}
                        onClick={() => setVisao(v)}
                      >
                        {rotulo}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {verMatriz && s.por_fonte ? (
                <MatrizFontes
                  fontes={s.por_fonte}
                  colunas={colunas}
                  opcoes={opcoesFonte}
                  escolher={(f) => escolherFontes([f])}
                  podeLancar={podeEditar}
                  ocupado={lancar.isPending}
                  naFila={(e, f) => naFila(e, [f])}
                  lancar={(e, f) => lancarEm(e, [f])}
                />
              ) : (
                <>
                  <Etapa
                    {...cartao("transcricao")}
                    n={1}
                    titulo="Transcrição dos áudios"
                    porFonte={resumo("transcricao")}
                    icone={<FileAudio />}
                    descricao="Whisper local nos áudios sem texto; o texto novo passa a ser usado e o original da fonte fica guardado."
                    feito={s.transcricao.com_texto}
                    total={s.transcricao.com_texto + s.transcricao.pendentes}
                    acoes={botao("transcricao", `Transcrever ${num(s.transcricao.pendentes)}`, s.transcricao.pendentes)}
                    menu={[
                      refazerTudo("transcricao", s.transcricao.elegiveis, s.transcricao.com_texto),
                      !conversa &&
                        !filtrado && {
                          rotulo: "Versões…",
                          dica: "Versões da transcrição: qual está em uso, adotar outra ou voltar à original",
                          onClick: () => setVersoes(true),
                        },
                      podeEditar &&
                        !conversa &&
                        !filtrado && {
                          rotulo: "Importar transcrições de um pacote…",
                          dica: "Traz para o caso as transcrições escritas à mão no leitor exportado ou no Caso portátil (arquivo Levar todas)",
                          onClick: () => setImportandoTranscricoes(true),
                        },
                      admin &&
                        !conversa &&
                        !filtrado && {
                          rotulo: "Base do IPED…",
                          dica: "Traz as transcrições da base transcriptions.db do IPED, casando os áudios pelo MD5",
                          onClick: () => setBaseIped(true),
                        },
                    ]}
                  >
                    <Contador n={s.transcricao.pendentes} rotulo="sem texto" cor="accent" />
                    <VerItens etapa="transcricao" n={s.transcricao.pendentes} conversa={conversa} fontes={ids} />
                    <Contador n={s.transcricao.sem_arquivo} rotulo="sem arquivo" />
                    <VerBaixaConfianca n={s.transcricao.duvidosas} conversa={conversa} fontes={ids} />
                    {s.transcricao.nao_adotadas > 0 && podeEditar && !conversa && !filtrado && s.transcricao.versao_nao_adotada ? (
                      <button
                        className="chip border-warn/50 text-warn hover:border-warn"
                        title="Transcrições do Whisper já feitas que ainda não estão em uso (a tarefa terminou antes de adotar). Abre a confirmação."
                        onClick={() => setAdotar(s.transcricao.versao_nao_adotada)}
                      >
                        <b className="tabular-nums">{num(s.transcricao.nao_adotadas)}</b> transcrições prontas, ainda não em uso · Adotar…
                      </button>
                    ) : s.transcricao.nao_adotadas > 0 ? (
                      <button
                        className="chip border-warn/50 text-warn hover:border-warn"
                        title="Transcrições do Whisper feitas em lote que ainda não estão em uso"
                        onClick={() => setVersoes(true)}
                      >
                        <b className="tabular-nums">{num(s.transcricao.nao_adotadas)}</b> transcrições novas não adotadas
                      </button>
                    ) : null}
                  </Etapa>

                  {/* 2. Texto das mídias: três etapas, cada uma com o seu botão, o seu tempo e o seu refazer. */}
                  {(
                    [
                      {
                        etapa: "texto_imagens",
                        n: "2a",
                        titulo: "Texto das imagens (OCR)",
                        icone: <ImageIcon />,
                        descricao: "Texto que aparece nas imagens (OCR), tudo local.",
                      },
                      {
                        etapa: "texto_documentos",
                        n: "2b",
                        titulo: "Texto dos documentos (PDF)",
                        icone: <FileText />,
                        descricao: "Texto dos PDFs; as páginas escaneadas passam pelo OCR, tudo local.",
                      },
                      {
                        etapa: "fala_videos",
                        n: "2c",
                        titulo: "Fala dos vídeos",
                        icone: <Film />,
                        descricao: "Fala dos vídeos transcrita com o Whisper (usa a GPU).",
                      },
                    ] as const
                  ).map((m) => {
                    const e = s[m.etapa];
                    return (
                      <Etapa
                        key={m.etapa}
                        {...cartao(m.etapa)}
                        n={m.n}
                        titulo={m.titulo}
                        porFonte={resumo(m.etapa)}
                        icone={m.icone}
                        descricao={m.descricao}
                        feito={e.feitos}
                        total={e.com_arquivo}
                        acoes={botao(m.etapa, `Processar ${num(e.pendentes)}`, e.pendentes)}
                        menu={[refazerTudo(m.etapa, e.elegiveis, e.feitos)]}
                      >
                        <Contador n={e.falhas} rotulo="com falha (tentados de novo a cada rodada)" cor="warn" />
                        <VerItens etapa={m.etapa} n={e.pendentes} conversa={conversa} fontes={ids} />
                      </Etapa>
                    );
                  })}

                  <Etapa
                    {...cartao("descricao")}
                    n={3}
                    titulo="Descrição por IA (imagens e vídeos)"
                    porFonte={resumo("descricao")}
                    icone={<ImageIcon />}
                    descricao="O modelo de visão do perfil descreve as imagens e analisa os vídeos (quadros, texto na tela e fala). Lento e não calibrado: sugestão para revisar. Miniaturas, figurinhas animadas e arquivos corrompidos ficam de fora."
                    feito={s.descricao.feitos}
                    total={s.descricao.feitos + s.descricao.pendentes}
                    acoes={botao("descricao", `Descrever ${num(s.descricao.pendentes)}`, s.descricao.pendentes)}
                    menu={[refazerTudo("descricao", s.descricao.elegiveis, s.descricao.feitos)]}
                  >
                    <Contador n={s.descricao.pendentes - s.descricao.falhas} rotulo="sem descrição" cor="accent" />
                    <Contador n={s.descricao.falhas} rotulo="com falha (tentados de novo a cada rodada)" cor="warn" />
                    <VerItens etapa="descricao" n={s.descricao.pendentes} conversa={conversa} fontes={ids} />
                  </Etapa>

                  <Etapa
                    {...cartao("classificacao")}
                    n={4}
                    titulo="Classificação (triagem por IA)"
                    porFonte={resumo("classificacao")}
                    icone={<Sparkles />}
                    descricao={
                      s.classificacao.nunca
                        ? "Ainda não há classificação. Na primeira vez, prefira a análise completa: cada conversa é lida em ordem, com memória dos assuntos."
                        : "Os pendentes e desatualizados são classificados um a um, cada item com as mensagens anteriores da conversa como contexto."
                    }
                    feito={s.classificacao.classificados - s.classificacao.desatualizados}
                    total={s.classificacao.classificaveis}
                    acoesAbaixo
                    acoes={
                      podeEditar && (
                        <>
                          <label
                            className="flex items-center gap-2 rounded-lg border border-border px-2.5 py-1 text-xs text-muted"
                            title="Conversas classificadas ao mesmo tempo (vazio: o do perfil). Baixe se o provedor responder 429."
                          >
                            <span className="whitespace-nowrap">Em paralelo</span>
                            <input
                              className="input h-7 w-24 text-center"
                              type="number"
                              min={1}
                              max={64}
                              placeholder="perfil"
                              value={paralelo}
                              onChange={(e) => setParalelo(e.target.value)}
                            />
                          </label>
                          {!s.classificacao.nunca &&
                            botao(
                              "classificacao",
                              `Classificar ${num(s.classificacao.pendentes + s.classificacao.desatualizados)}`,
                              s.classificacao.pendentes + s.classificacao.desatualizados,
                            )}
                          <button className={clsx("btn", s.classificacao.nunca && "btn-primary")} onClick={() => setAnalise(true)}>
                            <Sparkles className="size-3.5" /> Análise completa…
                          </button>
                        </>
                      )
                    }
                    menu={[refazerTudo("classificacao", s.classificacao.classificaveis, s.classificacao.classificados)]}
                  >
                    <Contador n={s.classificacao.pendentes} rotulo="ainda não classificados" cor="accent" />
                    {s.classificacao.desatualizados > 0 && (
                      <span className="chip border-warn/50 text-warn" title="O texto (transcrição, texto extraído ou descrição) mudou depois da classificação">
                        <AlertTriangle className="size-3" /> <b className="tabular-nums">{num(s.classificacao.desatualizados)}</b> desatualizados
                      </span>
                    )}
                    <VerItens etapa="classificacao" n={s.classificacao.pendentes + s.classificacao.desatualizados} conversa={conversa} fontes={ids} />
                    {!conversa && (
                      <Link to="/triagem" className="chip hover:border-accent">
                        Revisar a triagem <ArrowRight className="size-3" />
                      </Link>
                    )}
                  </Etapa>

                  {s.busca && (
                    <Etapa
                      {...cartao("busca")}
                      n={5}
                      titulo="Busca por significado"
                      porFonte={resumo("busca")}
                      icone={<Search />}
                      descricao="Vetores de significado (embeddings) do texto dos itens, pelo modelo local, para a busca por significado e para achar itens parecidos. Lê o texto que as etapas 1 a 3 produzem."
                      feito={s.busca.indexados}
                      total={s.busca.com_transcricao}
                      acoes={!(filtrado && s.busca.parametros_mudaram) && botao("busca", `Indexar ${num(pendentesDe(s).busca)}`, pendentesDe(s).busca)}
                      menu={[!(filtrado && s.busca.parametros_mudaram) && refazerTudo("busca", s.busca.com_transcricao, s.busca.indexados)]}
                    >
                      <Contador n={s.busca.pendentes} rotulo="a indexar" cor="accent" />
                      {s.busca.parametros_mudaram && (
                        <span className="chip border-warn/50 text-warn" title="O índice inteiro será refeito; por fonte, não roda até lá">
                          <AlertTriangle className="size-3" /> modelo ou parâmetros mudaram: indexe o caso todo
                        </span>
                      )}
                      <span className="chip">modelo {s.busca.modelo}</span>
                    </Etapa>
                  )}

                  {s.vozes && (
                    <Etapa
                      {...cartao("vozes")}
                      n={6}
                      titulo="Vozes"
                      porFonte={resumo("vozes")}
                      icone={<Mic />}
                      descricao="Impressão de voz de cada áudio (local, na GPU) e agrupamento dos áudios pela voz, com sugestão de quem fala. Por fonte, calcula só as impressões dela; o agrupamento junta sempre o caso todo, porque o mesmo falante aparece em várias fontes."
                      feito={s.vozes.feitos}
                      total={s.vozes.com_arquivo}
                      acoes={botao("vozes", `Vozes de ${num(s.vozes.pendentes)}`, s.vozes.pendentes)}
                      menu={[refazerTudo("vozes", s.vozes.com_arquivo, s.vozes.feitos)]}
                    >
                      <Contador n={s.vozes.pendentes} rotulo="sem impressão de voz" cor="accent" />
                      <Link to="/vozes" className="chip hover:border-accent">
                        Vozes <ArrowRight className="size-3" />
                      </Link>
                    </Etapa>
                  )}

                  {s.rostos && (
                    <Etapa
                      {...cartao("rostos")}
                      n={7}
                      titulo="Rostos"
                      acoesAbaixo
                      porFonte={resumo("rostos")}
                      icone={<ScanFace />}
                      descricao="Rostos das imagens, dos vídeos e das fotos de perfil (local, GPU se houver), com a qualidade de cada um, para a busca e o agrupamento. Pista para orientar a análise, não perícia de comparação facial."
                      feito={s.rostos.feitos}
                      total={s.rostos.com_arquivo}
                      acoes={
                        podeEditar && <AcoesRostos rostos={s.rostos} googleFotos={googleFotos} fontes={ids} ritmo={andamento.data?.etapas.rostos?.ritmo} />
                      }
                      menu={[
                        podeEditar &&
                          s.rostos.erros > 0 && {
                            rotulo: `Refazer os ${num(s.rostos.erros)} com erro…`,
                            aviso: true,
                            dica: "Examina de novo os que deram erro; os que deram certo ficam",
                            onClick: () => setRefazer({ alvo: "rostos", n: s.rostos!.erros + s.rostos!.pendentes }),
                          },
                      ]}
                    >
                      <Contador n={s.rostos.pendentes} rotulo="a examinar" cor="accent" />
                      <Contador n={s.rostos.erros} rotulo="com erro" cor="warn" />
                      {!filtrado && (
                        <span className="chip" title="Rostos achados no caso todo (o agrupamento junta as fontes)">
                          <b className="tabular-nums">{num(s.rostos.rostos)}</b> rostos achados
                        </span>
                      )}
                      {s.rostos.avisos.length > 0 && (
                        <button
                          className="chip border-warn/50 text-warn hover:border-warn"
                          title={s.rostos.avisos.map((a) => a.mensagem).join(" ")}
                          onClick={() => setRequisitos(true)}
                        >
                          <AlertTriangle className="size-3 shrink-0" /> falta preparar os rostos · ver pré-requisitos
                        </button>
                      )}
                      <Link to="/pessoas" className="chip hover:border-accent">
                        Identificar pessoas <ArrowRight className="size-3" />
                      </Link>
                    </Etapa>
                  )}

                  {s.identificadores && (
                    <Etapa
                      {...cartao("identificadores")}
                      n={8}
                      titulo="Identificadores citados"
                      porFonte={resumo("identificadores")}
                      icone={<Fingerprint />}
                      descricao="Telefones, CPF/CNPJ, chaves PIX, e-mails, placas e outros identificadores citados no texto, para cruzar conversas e aparelhos. Por regra, sem IA; roda sozinho no fim da importação, da transcrição e do texto das mídias."
                      feito={s.identificadores.lidos}
                      total={s.identificadores.com_texto}
                      acoes={botao("identificadores", `Ler ${num(s.identificadores.pendentes)}`, s.identificadores.pendentes)}
                      menu={[refazerTudo("identificadores", s.identificadores.com_texto, s.identificadores.lidos)]}
                    >
                      <Contador n={s.identificadores.pendentes} rotulo="a ler" cor="accent" />
                      {s.identificadores.ocorrencias != null && (
                        <span className="chip">
                          <b className="tabular-nums">{num(s.identificadores.ocorrencias)}</b> ocorrências no caso
                        </span>
                      )}
                      <Link to="/identificadores" className="chip hover:border-accent">
                        Identificadores citados <ArrowRight className="size-3" />
                      </Link>
                    </Etapa>
                  )}

                  <Etapa
                    {...cartao("sintese")}
                    n={s.busca ? 9 : 5}
                    titulo="Síntese (dossiês das conversas)"
                    porFonte={resumo("sintese")}
                    icone={<ListChecks />}
                    descricao="Dossiê de cada conversa com itens relevantes, a partir da classificação. Desatualizado: a classificação ou a revisão mudou depois."
                    feito={s.sintese.feitos - s.sintese.desatualizados}
                    total={s.sintese.conversas}
                    acoes={botao("sintese", `Redigir ${num(s.sintese.pendentes + s.sintese.desatualizados)}`, s.sintese.pendentes + s.sintese.desatualizados)}
                    menu={[refazerTudo("sintese", s.sintese.conversas, s.sintese.feitos)]}
                  >
                    <Contador n={s.sintese.pendentes} rotulo="sem dossiê" cor="accent" />
                    {s.sintese.desatualizados > 0 && (
                      <span className="chip border-warn/50 text-warn">
                        <AlertTriangle className="size-3" /> <b className="tabular-nums">{num(s.sintese.desatualizados)}</b> desatualizados
                      </span>
                    )}
                    <Link to="/sintese" className="chip hover:border-accent">
                      Síntese do caso, relatório e leitor <ArrowRight className="size-3" />
                    </Link>
                  </Etapa>
                </>
              )}

              {((s.exibicao?.videos ?? 0) > 0 ||
                !!s.miniaturas?.midias ||
                !!s.hashes?.com_arquivo ||
                !!s.membros?.length ||
                (s.protecao && (s.protecao.protegidos > 0 || s.protecao.sem_sucesso > 0 || s.protecao.abertos > 0))) && (
                <h2 className="px-1 pt-3 text-xs font-semibold uppercase tracking-wide text-faint">Manutenção</h2>
              )}

              {s.exibicao && s.exibicao.videos > 0 && (
                <Etapa
                  titulo="Vídeos para o navegador"
                  icone={<Film />}
                  descricao="O navegador não toca alguns vídeos (HEVC do iPhone, MPEG-4 antigo, 10 bits, HDR). Para esses, o kinsight faz uma cópia H.264 só para assistir; o original não muda (hash, download e relatório seguem com ele). Sem esta tarefa, a cópia é feita quando alguém abre o vídeo."
                  feito={s.exibicao.compativeis + s.exibicao.prontos}
                  total={s.exibicao.videos}
                  acoes={
                    podeEditar && (
                      <>
                        {s.exibicao.nao_examinados + s.exibicao.pendentes > 0 && (
                          <button className="btn" disabled={operacao.isPending} onClick={() => operacao.mutate({ operacao: "preparar_videos" })}>
                            <Film className="size-3.5" /> Preparar {num(s.exibicao.nao_examinados + s.exibicao.pendentes)}
                          </button>
                        )}
                        {s.exibicao.falhas > 0 && (
                          <button
                            className="btn"
                            disabled={operacao.isPending}
                            onClick={() => operacao.mutate({ operacao: "preparar_videos", parametros: { refazer: true } })}
                          >
                            <RotateCcw className="size-3.5" /> Tentar de novo {num(s.exibicao.falhas)}
                          </button>
                        )}
                      </>
                    )
                  }
                >
                  <Contador n={s.exibicao.pendentes} rotulo="precisam da cópia" cor="accent" />
                  <Contador n={s.exibicao.nao_examinados} rotulo="ainda não examinados" />
                  {s.exibicao.prontos > 0 && (
                    <span className="chip">
                      <b className="tabular-nums">{num(s.exibicao.prontos)}</b> com cópia pronta
                    </span>
                  )}
                  {s.exibicao.compativeis > 0 && (
                    <span className="chip">
                      <b className="tabular-nums">{num(s.exibicao.compativeis)}</b> tocam como estão
                    </span>
                  )}
                  <Contador n={s.exibicao.falhas} rotulo="falharam" cor="warn" />
                </Etapa>
              )}

              {!!s.hashes?.com_arquivo && (
                <Etapa
                  titulo="Hashes dos arquivos (SHA-256 e MD5)"
                  icone={<Hash />}
                  porFonte={linhas("hashes")}
                  descricao="Calcula os hashes individuais (SHA-256 e MD5) que faltam nas extrações e telemáticas, inclusive dentro de zips. Não altera arquivos originais nem marca hash_ok sem referência da origem."
                  feito={s.hashes.com_arquivo - s.hashes.pendentes}
                  total={s.hashes.com_arquivo}
                  acoes={
                    podeEditar &&
                    s.hashes.pendentes > 0 && (
                      <button className="btn" onClick={() => setHashes({ fontes: ids })}>
                        <Hash className="size-3.5" /> Calcular {num(s.hashes.pendentes)}
                      </button>
                    )
                  }
                >
                  <Contador n={s.hashes.sem_sha256} rotulo="sem SHA-256" cor="accent" />
                  <Contador n={s.hashes.sem_md5} rotulo="sem MD5" cor="accent" />
                </Etapa>
              )}

              {!!s.miniaturas?.midias && (
                <Etapa
                  titulo="Miniaturas da galeria"
                  icone={<Images />}
                  porFonte={linhas("miniaturas")}
                  descricao="As miniaturas de fotos, vídeos e capas de PDF são feitas quando aparecem na galeria. Esta tarefa faz antes as que faltam, para a Análise rolar sem esperar; enquanto ela roda, a galeria pode ficar mais lenta."
                  feito={s.miniaturas.prontas}
                  total={s.miniaturas.midias - s.miniaturas.com_senha}
                  acoes={
                    podeEditar &&
                    s.miniaturas.pendentes > 0 && (
                      <button className="btn" onClick={() => setMiniaturas({ fontes: ids })}>
                        <Images className="size-3.5" /> Preparar {num(s.miniaturas.pendentes)}
                      </button>
                    )
                  }
                >
                  <Contador n={s.miniaturas.pendentes} rotulo="a fazer" cor="accent" />
                  <Contador n={s.miniaturas.com_senha} rotulo="PDF com senha, sem miniatura" />
                  {s.por_fonte && <span className="chip">o mesmo arquivo em duas fontes conta em cada uma</span>}
                </Etapa>
              )}

              {!!s.protecao && (s.protecao.protegidos > 0 || s.protecao.sem_sucesso > 0 || s.protecao.abertos > 0) && (
                <Etapa
                  titulo="Arquivos protegidos por senha"
                  acoesAbaixo
                  icone={<KeyRound />}
                  descricao="PDF, Word, Excel, PowerPoint ou zip comum com senha (o kinsight ainda não lê texto de Office, com ou sem senha, nem o conteúdo de um zip). A senha que abrir um entra no catálogo do caso e é testada de graça nos próximos; sendo PDF, o texto já sai lido na mesma rodada."
                  feito={s.protecao.abertos}
                  total={s.protecao.protegidos + s.protecao.sem_sucesso + s.protecao.abertos}
                  acoes={
                    podeEditar && (
                      <>
                        <button className="btn" onClick={() => setArquivosSenha(true)}>
                          <Eye className="size-3.5" /> Ver arquivos
                        </button>
                        {(s.protecao.protegidos > 0 || s.protecao.sem_sucesso > 0) && (
                          <>
                            <button className="btn" onClick={() => setSenhas(true)}>
                              <KeyRound className="size-3.5" /> Informar senha
                            </button>
                            <button className="btn" onClick={() => setDicionario(true)}>
                              <ListChecks className="size-3.5" /> Tentar por dicionário
                            </button>
                            <button className="btn" onClick={() => setForcaBruta(true)}>
                              <Dices className="size-3.5" /> Força bruta
                            </button>
                            <button className="btn" onClick={() => setFatura(true)}>
                              <ReceiptText className="size-3.5" /> Senha de fatura
                            </button>
                          </>
                        )}
                      </>
                    )
                  }
                >
                  <Contador n={s.protecao.protegidos} rotulo="ainda sem nenhuma senha tentada" cor="accent" />
                  <Contador n={s.protecao.sem_sucesso} rotulo="com senha tentada, sem sucesso" cor="warn" />
                </Etapa>
              )}

              {!!s.membros?.length && (
                <Etapa
                  titulo="Membros dos grupos"
                  icone={<Users />}
                  descricao="O relatório da extração lista os participantes dos grupos misturando quem já tinha saído. O banco do WhatsApp dentro do UFDR diz quem saiu ou foi removido (com a data, no Android), quando cada um entrou e quem criou o grupo. Fontes importadas daqui em diante já vêm lidas; as importadas antes precisam desta tarefa (relê o UFDR, que precisa estar conectado)."
                  feito={s.membros.filter((f) => f.lido_em).length}
                  total={s.membros.length}
                  acoes={
                    podeEditar &&
                    s.membros.some((f) => !f.lido_em) && (
                      <button
                        className="btn"
                        disabled={operacao.isPending}
                        onClick={() =>
                          s
                            .membros!.filter((f) => !f.lido_em)
                            .forEach((f) => operacao.mutate({ operacao: "completar_membros", parametros: { fonte_id: f.fonte_id } }))
                        }
                      >
                        <Users className="size-3.5" /> Ler {num(s.membros.filter((f) => !f.lido_em).length)}{" "}
                        {s.membros.filter((f) => !f.lido_em).length === 1 ? "fonte" : "fontes"}
                      </button>
                    )
                  }
                >
                  <Contador n={s.membros.filter((f) => !f.lido_em).length} rotulo="fontes ainda não lidas" cor="accent" />
                  {s.membros.some((f) => f.lido_em) && (
                    <span className="chip">
                      <b className="tabular-nums">{num(s.membros.reduce((t, f) => t + (f.ex_membros ?? 0), 0))}</b> ex-membros
                    </span>
                  )}
                </Etapa>
              )}

              <p className="flex items-center gap-1.5 px-1 text-xs text-faint">
                <CircleDashed className="size-3.5" /> As tarefas entram na fila do caso e rodam uma de cada vez; o andamento aparece aqui e em Tarefas.
              </p>
            </>
          )}
        </div>
      </div>
      {analise && <NovaAnalise conversa={conversa} onClose={() => setAnalise(false)} />}
      {versoes && (
        <VersoesTranscricao
          onClose={() => setVersoes(false)}
          onAdotar={(v) => {
            setVersoes(false);
            setAdotar(v);
          }}
        />
      )}
      {baseIped && <BaseIped onClose={() => setBaseIped(false)} />}
      {adotar && <AdotarTranscricao versao={adotar} onClose={() => setAdotar(null)} />}
      {importandoTranscricoes && <ImportarTranscricoes onClose={() => setImportandoTranscricoes(false)} />}
      {refazer && (
        <ConfirmarRefazer inclusoes={inclusoes} alvo={refazer.alvo} n={refazer.n} conversa={conversa} fontes={ids} onClose={() => setRefazer(null)} />
      )}
      {requisitos && <JanelaRequisitos onClose={() => setRequisitos(false)} />}
      {miniaturas && <PrepararMiniaturas fontes={miniaturas.fontes} onClose={() => setMiniaturas(null)} />}
      {senhas && <InformarSenhas onClose={() => setSenhas(false)} />}
      {dicionario && <TentarDicionario onClose={() => setDicionario(false)} />}
      {forcaBruta && <TentarForcaBruta onClose={() => setForcaBruta(false)} />}
      {fatura && <TentarFatura onClose={() => setFatura(false)} />}
      {arquivosSenha && <VerArquivosSenha onClose={() => setArquivosSenha(false)} />}
      {hashes && <CalcularHashes fontes={hashes.fontes} onClose={() => setHashes(null)} />}
    </div>
  );
}
