import { urlDoFio } from "@/lib/emails";
import { acervosDoCaso, useRedirecionarAcervo } from "@/lib/acervos";
import { useAcertosCortados } from "@/lib/acertosCortados";
import { AdminConversa } from "@/components/AdminAcoes";
import { SeloTranscricao } from "@/components/TranscricaoManual";
import clsx from "clsx";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeftRight,
  BookOpen,
  ChevronDown,
  ChevronRight,
  ChevronUp,
  CircleCheck,
  Cog,
  Copy,
  EyeOff,
  FileText,
  Filter,
  Info,
  Link2,
  Mic,
  PackageOpen,
  Pause,
  Pencil,
  Play,
  Search,
  Smartphone,
  TriangleAlert,
  Users,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, useLayoutEffect } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, urlArquivo, urlExportConversa, urlLeitor } from "@/api/client";
import { Avatar } from "@/components/FotoPerfil";
import type { Anexo, AudioItem, BuscaConversas, Colecao, Conversa, ConversaDetalhe, VozDoAudio, VozesConversa } from "@/api/types";
import AudioDrawer from "@/components/AudioDrawer";
import ExportarLeitor from "@/components/ExportarLeitor";
import ColecaoView from "@/components/Colecao";
import {
  Ampliada,
  Anexos,
  anexosVisiveis,
  Citacao,
  ehAudio,
  ehLinha,
  ItemDrawer,
  LinhaCentral,
  nomeTipo,
  ORDEM_TIPOS,
  Selos,
  textoDoItem,
  TextosAnexos,
} from "@/components/ItemConversa";
import MemoriaIa from "@/components/MemoriaIa";
import { IaBadge } from "@/lib/llm";
import { PALETA } from "@/lib/theme";
import { useMeta } from "@/components/Layout";
import { FontesChips, SeloFonte, corDaFonte, lerFontes } from "@/components/FontesChips";
import { Carregando, Destaque, RelBadge, StatusBadge, Vazio } from "@/components/ui";
import { ChipsMarcadores } from "@/components/Marcadores";
import { useAuth } from "@/lib/auth";
import { useJanela } from "@/lib/janela";
import { usePreferencia, type OrdemConversas } from "@/lib/preferencias";
import { nomeFonte } from "@/lib/fontes";
import { usePC, VoltarCelular } from "@/lib/celular";
import { analisar, casaConsulta, termosBusca } from "@/lib/busca";
import { useAtraso } from "@/lib/atraso";
import {
  data,
  diaExtenso,
  dur,
  hora,
  horas,
  nomeConta,
  nomeConversa,
  num,
  ORIGEM_NOME,
  origemDoNome,
  semAcento,
  rotuloTipoConversa,
  TIPO_CONVERSA,
} from "@/lib/format";
import { Rotular } from "./conversas/Rotular";
import { Repetidos } from "./conversas/Repetidos";
import { AvisosLadoPorVoz, Falantes, IdentificarVoz, NomeFalante, STATUS_MSG, nomeVoz, remetente } from "./conversas/Vozes";
import { Membros, autorDoItem, nomeMembro } from "./conversas/Membros";
import { BarraMarcar, FiltroMarcador, SEM_MARCADOR, useMarcacao } from "./conversas/marcar";

/** Largura mínima da área da conversa para as vozes ficarem ao lado: 22rem da coluna + uns 26rem para os balões. */
const LARGURA_COM_VOZES = 780;

export default function Conversas() {
  const { id } = useParams();
  const nav = useNavigate();
  const [sp, setSp] = useSearchParams();
  const audioSel = sp.get("audio") ? Number(sp.get("audio")) : null;
  // Várias fontes: os dois lados da conversa juntos (?juntos=1) e as cópias repetidas de outra fonte.
  const juntos = sp.get("juntos") === "1";
  const [verDup, setVerDup] = useState(false);
  const alternarJuntos = () =>
    setSp(
      (atual) => {
        const n = new URLSearchParams(atual);
        if (juntos) n.delete("juntos");
        else n.set("juntos", "1");
        return n;
      },
      { replace: true },
    );
  const { data: meta } = useMeta();
  const { podeEditar } = useAuth();
  const [busca, setBusca] = useState("");
  const [conta, setConta] = useState("");
  // Caso com vários aparelhos: as fontes escolhidas ficam no endereço (?fonte=1,3) e acompanham a navegação.
  const fonte = sp.get("fonte") ?? "";
  const fontesSel = useMemo(() => lerFontes(fonte), [fonte]);
  const acervos = useMemo(() => acervosDoCaso(meta?.acervos), [meta?.acervos]);
  const variasFontes = (meta?.fontes.length ?? 0) > 1;
  const fontePorId = useMemo(() => new Map((meta?.fontes ?? []).map((f) => [f.id, f])), [meta?.fontes]);
  const nomeDaFonte = (fid: number) => nomeFonte(fontePorId.get(fid), fid);
  const corFonte = (fid: number) => corDaFonte(meta?.fontes ?? [], fid);
  const escolherFonte = (ids: number[]) => {
    setSp(
      (atual) => {
        const n = new URLSearchParams(atual);
        if (ids.length) n.set("fonte", ids.join(","));
        else n.delete("fonte");
        return n;
      },
      { replace: true },
    );
    // a conta escolhida pode ser de outro aparelho
    if (ids.length && conta && !meta?.contas.find((ct) => String(ct.id) === conta)?.fontes?.some((f) => ids.includes(f))) setConta("");
  };
  const contasVisiveis = useMemo(
    () => (meta?.contas ?? []).filter((ct) => !fontesSel.length || ct.fontes?.some((f) => fontesSel.includes(f))),
    [meta?.contas, fontesSel],
  );
  // `item`: abre já no item (o 1º acerto da busca pelo conteúdo).
  const abrir = (cid: number | string, item?: number) => {
    const q = new URLSearchParams();
    if (fonte) q.set("fonte", fonte);
    if (item) q.set("audio", String(item));
    nav(`/conversas/${cid}${q.size ? `?${q}` : ""}`);
  };
  const [tipo, setTipo] = useState("");
  const [buscaChat, setBuscaChat] = useState("");
  const [rotular, setRotular] = useState(false);
  const [exportar, setExportar] = useState(false);
  const [tocando, setTocando] = useState<number | null>(null);
  const [painelRep, setPainelRep] = useState(false);
  // Filtro de repetidos: todos os repetidos, ou só os compartilhados com uma conversa.
  const [filtroRep, setFiltroRep] = useState<"todos" | number | null>(null);
  // Filtro por falante (voz): uma voz, ou os áudios sem voz. Combina com o de repetidos.
  const [filtroVoz, setFiltroVoz] = useState<number | "sem" | "diverge" | null>(null);
  // A coluna das vozes fica como o analista deixou; quem chega pela página Vozes a vê aberta sem mudar essa escolha.
  const [vozesFixas, setVozesFixas] = usePreferencia("conversas.vozes.painel");
  const [vozesPorLink, setVozesPorLink] = useState(false);
  const painelVoz = vozesFixas || vozesPorLink;
  // A coluna só fica ao lado se sobrar espaço para os balões; a conta depende do menu e do painel do item abertos.
  const [corpo, setCorpo] = useState<HTMLDivElement | null>(null);
  const [apertado, setApertado] = useState(false);
  const estreita = !usePC() || apertado;
  useLayoutEffect(() => {
    if (!corpo || typeof ResizeObserver === "undefined") return;
    const medir = () => setApertado(corpo.clientWidth < LARGURA_COM_VOZES);
    medir();
    const obs = new ResizeObserver(medir);
    obs.observe(corpo);
    return () => obs.disconnect();
  }, [corpo]);
  const alternarVozes = () => {
    setVozesPorLink(false);
    if (painelVoz) {
      if (vozesFixas) setVozesFixas(false);
    } else setVozesFixas(true);
  };
  // Membros do grupo (segundo a fonte) e o filtro por quem mandou: chave do membro ou remetente fora da lista.
  const [painelMembros, setPainelMembros] = useState(false);
  const [filtroMembro, setFiltroMembro] = useState<string | null>(null);
  const [identVoz, setIdentVoz] = useState<number | null>(null);
  // Filtro por tipo de item (texto, áudio, imagem…); vazio = todos.
  const [filtroTipos, setFiltroTipos] = useState<string[]>([]);
  // Filtro por marcador do analista: o nome, SEM_MARCADOR ou nenhum.
  const [filtroMarcador, setFiltroMarcador] = useState<string | null>(null);
  // Cabeçalho da conversa: abre recolhido (uma linha); os detalhes e filtros ficam a um clique.
  const [cabAberto, setCabAberto] = useState(false);
  const [ampliar, setAmpliar] = useState<Anexo | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);

  const lista = useQuery({
    queryKey: ["conversas", conta, tipo, fontesSel.join(",")],
    queryFn: () => api.get<Conversa[]>("/conversas", { conta, tipo, fonte: fontesSel.join(",") }),
  });
  // Coleções do aparelho (todos os vídeos, fotos, documentos): fixas no topo; o id delas começa com "todos-".
  const ehColecao = !!id?.startsWith("todos-");
  const colecoes = useQuery({ queryKey: ["colecoes"], queryFn: () => api.get<Colecao[]>("/colecoes") });
  const conv = useQuery({
    queryKey: ["conversa", id, juntos, verDup],
    queryFn: () => api.get<ConversaDetalhe>(`/conversas/${id}`, { juntos: juntos || undefined, duplicatas: verDup || undefined }),
    enabled: !!id && !ehColecao,
  });
  // E-mail não é conversa: o link antigo (/conversas/<id>, com ou sem ?audio=) vai para o fio na página E-mails.
  const ehEmail = conv.data?.app === "email";
  useEffect(() => {
    if (!ehEmail || !id) return;
    let cancelado = false;
    api
      .get<{ fio: string; conta_id: number | null }>("/emails/localizar", audioSel ? { item: audioSel } : { conversa: id })
      .then((r) => {
        if (!cancelado) nav(urlDoFio(r.fio, r.conta_id), { replace: true });
      })
      .catch(() => undefined);
    return () => {
      cancelado = true;
    };
  }, [ehEmail, id, audioSel, nav]);
  // Acervo (Drive, Fotos, Atividade, Notas, Calendário) também não é conversa: o link antigo vai para a página do acervo.
  useRedirecionarAcervo(conv.data?.acervo, id, audioSel);
  const vozes = useQuery({
    queryKey: ["conversa-vozes", id],
    queryFn: () => api.get<VozesConversa>(`/conversas/${id}/vozes`),
    enabled: !!id && !ehColecao,
  });

  // Ordem da lista: a do servidor é por número de itens; a pessoa pode preferir as mais recentes ou pelo nome.
  const [ordemLista, setOrdemLista] = usePreferencia("listas.conversas.ordenacao");
  // A busca da lista junta NOME e CONTEÚDO: primeiro as conversas cujo nome/número/rótulo casa (na ordem escolhida), depois as que só
  // têm acerto nas mensagens (inclusive no texto lido das mídias), pela relevância do melhor acerto, com trecho e quantidade.
  const buscaAtraso = useAtraso(busca.trim(), 350);
  const porConteudo = useQuery({
    queryKey: ["conversas-busca", buscaAtraso],
    queryFn: () => api.get<BuscaConversas>("/conversas/busca", { q: buscaAtraso }),
    enabled: buscaAtraso.length > 0,
    placeholderData: (anterior) => anterior,
  });
  const achados = buscaAtraso ? porConteudo.data?.achados : undefined;
  const filtradas = useMemo(() => {
    const t = semAcento(busca);
    const consulta = analisar(busca);
    const todas = lista.data ?? [];
    const textoNome = (c: Conversa) => `${nomeConversa(c)} ${c.jid} ${c.numero ?? ""} ${c.rotulo ?? ""} ${c.nome_fonte ?? ""}`;
    const nomes = todas.filter((c) => !t || semAcento(textoNome(c)).includes(t) || casaConsulta(textoNome(c), consulta));
    let r = nomes;
    if (ordemLista === "recentes") r = [...nomes].sort((a, b) => (b.fim ?? "").localeCompare(a.fim ?? ""));
    if (ordemLista === "nome") r = [...nomes].sort((a, b) => nomeConversa(a).localeCompare(nomeConversa(b), "pt-BR", { sensitivity: "base" }));
    if (!achados) return r;
    const nosNomes = new Set(nomes.map((c) => String(c.id)));
    const porId = new Map(todas.map((c) => [String(c.id), c]));
    // a ordem das chaves do servidor é a da relevância
    const soConteudo = Object.keys(achados)
      .filter((k) => !nosNomes.has(k) && porId.has(k))
      .map((k) => porId.get(k)!);
    return [...r, ...soConteudo];
  }, [lista.data, busca, ordemLista, achados]);

  const colecoesVisiveis = useMemo(() => {
    const t = semAcento(busca);
    return tipo
      ? []
      : (colecoes.data ?? []).filter(
          (c) =>
            (c.fonte == null || !fontesSel.length || fontesSel.includes(c.fonte)) && (!t || semAcento(`${c.nome} ${c.curto} ${c.aparelho ?? ""}`).includes(t)),
        );
  }, [colecoes.data, busca, tipo, fontesSel]);
  // Recolhidas quando o caso tem várias fontes (cada uma traz as suas); buscando, ou com uma delas aberta, aparecem.
  const [prefColecoes, setPrefColecoes] = usePreferencia("listas.conversas.colecoes");
  const colecoesAbertas = prefColecoes === "auto" ? !variasFontes : prefColecoes === "abertas";
  const mostrarColecoes = colecoesAbertas || !!busca.trim() || ehColecao;

  // Busca dentro da conversa: a mesma gramática do resto (aspas, OU, NÃO/-termo, sem acento); Destacar marca e esmaece o que não casa,
  // Filtrar mostra só as mensagens que casam. O contador e a navegação contam as mesmas mensagens que ficam marcadas.
  const consultaChat = useMemo(() => analisar(buscaChat), [buscaChat]);
  const termos = useMemo(() => termosBusca(buscaChat), [buscaChat]);
  const [modoBusca, setModoBusca] = useState<"destacar" | "filtrar">("destacar");
  const [acertoAtual, setAcertoAtual] = useState(0);
  const [, setPulo] = useState(0); // força o redesenho quando o acerto não muda de posição (um só)

  // Rola até o áudio selecionado.
  useEffect(() => {
    if (audioSel && conv.data) document.getElementById(`msg-${audioSel}`)?.scrollIntoView({ block: "center" });
  }, [audioSel, conv.data]);

  useEffect(() => () => audio.current?.pause(), []);

  // Ao chegar pelo painel de repetidos de outra conversa (?rep=<id>), já filtra pelos áudios em comum.
  const repOrigem = Number(sp.get("rep")) || null;
  useEffect(() => {
    setFiltroRep(repOrigem);
    setPainelRep(repOrigem != null);
  }, [id, repOrigem]);

  // Ao chegar pela página Vozes (?voz=<id>), já filtra pelos áudios daquela voz.
  const vozOrigem = sp.get("voz") === "diverge" ? "diverge" : Number(sp.get("voz")) || null;
  useEffect(() => {
    setFiltroVoz(vozOrigem);
    setVozesPorLink(vozOrigem != null);
  }, [id, vozOrigem]);

  useEffect(() => {
    setFiltroTipos([]);
    setFiltroMarcador(null);
    setCabAberto(false);
    setFiltroMembro(null);
    setPainelMembros(false);
  }, [id]);

  const tocar = (aid: number) => {
    if (!audio.current) {
      audio.current = new Audio();
      audio.current.onended = () => setTocando(null);
    }
    if (tocando === aid) {
      audio.current.pause();
      setTocando(null);
    } else {
      audio.current.src = urlArquivo(aid);
      audio.current.play().catch(() => setTocando(null));
      setTocando(aid);
    }
  };

  const selecionar = (aid: number | null) =>
    setSp(
      (p) => {
        const n = new URLSearchParams(p);
        if (aid == null) n.delete("audio");
        else n.set("audio", String(aid));
        return n;
      },
      { replace: true },
    );

  const c = conv.data;
  const marc = useMarcacao({ id, destacado: audioSel, podeEditar });
  const tagsDe = marc.tagsDe;
  const repetidos = useMemo(() => (c?.audios ?? []).filter((a) => ehAudio(a) && a.n_ocorrencias > 1).length, [c]);
  // Quantos itens de cada tipo (texto, áudio, imagem…) a conversa tem, na ordem de ORDEM_TIPOS.
  const porTipo = useMemo(() => {
    const n = new Map<string, number>();
    for (const a of c?.audios ?? []) n.set(a.item_tipo ?? "audio", (n.get(a.item_tipo ?? "audio") ?? 0) + 1);
    return [...n.entries()].sort((x, y) => ORDEM_TIPOS.indexOf(x[0]) - ORDEM_TIPOS.indexOf(y[0]));
  }, [c]);
  const soAudios = (c?.audios ?? []).filter(ehAudio);
  const duracaoTotal = soAudios.reduce((s, a) => s + (a.duracao ?? 0), 0);
  const porId = useMemo(() => new Map((c?.audios ?? []).map((a) => [a.id, a])), [c]);
  const imagens = useMemo(
    () => (c?.audios ?? []).flatMap((a) => anexosVisiveis(a).filter((n) => (n.tipo === "imagem" || n.tipo === "figurinha") && n.tem_arquivo)),
    [c],
  );
  const filtroConv = typeof filtroRep === "number" ? c?.compartilhados?.find((g) => g.id === filtroRep) : undefined;
  const v = vozes.data;
  const falante = (aid: number): VozDoAudio | undefined => v?.por_audio[aid];
  // Cor fixa de cada voz nesta conversa (na ordem do resumo: titular, contato, demais).
  const corVoz = useMemo(() => new Map((v?.resumo ?? []).map((x, i) => [x.voz_id, PALETA[i % PALETA.length]])), [v]);
  const filtroVozInfo = typeof filtroVoz === "number" ? v?.resumo.find((x) => x.voz_id === filtroVoz) : undefined;
  const chipVozes = v && v.resumo.length > 0 && (
    <button
      onClick={alternarVozes}
      aria-pressed={painelVoz}
      className={clsx("chip shrink-0 border-accent/50 text-accent hover:brightness-125", painelVoz && "bg-accent/15")}
      title="Quem fala nesta conversa, pela semelhança de voz (pista, não perícia de locutor)"
    >
      <Mic className="size-3" /> {num(v.resumo.length)} {v.resumo.length === 1 ? "voz" : "vozes"}
      {(v.atipicas.length > 0 || v.divergentes > 0) && <TriangleAlert className="size-3 text-warn" />}
    </button>
  );
  // Texto onde a busca procura: transcrição, corpo/legenda e o texto extraído dos anexos (OCR, PDF, fala, descrição).
  const noCortado = useAcertosCortados(c?.audios, buscaChat);
  const casaItem = useCallback(
    (a: AudioItem) =>
      noCortado.has(a.id) ||
      casaConsulta(
        [textoDoItem(a), ...anexosVisiveis(a).flatMap((n) => (n.extracoes ?? []).map((e) => e.texto ?? ""))].filter(Boolean).join("\n"),
        consultaChat,
      ),
    [consultaChat, noCortado],
  );
  const audios = useMemo(() => {
    let todos = c?.audios ?? [];
    if (filtroTipos.length) todos = todos.filter((a) => filtroTipos.includes(a.item_tipo ?? "audio"));
    if (filtroRep === "todos") todos = todos.filter((a) => ehAudio(a) && a.n_ocorrencias > 1);
    else if (filtroConv) {
      const ids = new Set(filtroConv.audio_ids);
      todos = todos.filter((a) => ids.has(a.id));
    }
    if (filtroVoz === "sem") todos = todos.filter((a) => !v?.por_audio[a.id]);
    else if (filtroVoz === "diverge") todos = todos.filter((a) => v?.por_audio[a.id]?.confere === 0);
    else if (filtroVoz != null) todos = todos.filter((a) => v?.por_audio[a.id]?.voz_id === filtroVoz);
    if (filtroMembro != null && c) {
      const autor = autorDoItem(c);
      todos = todos.filter((a) => autor(a) === filtroMembro);
    }
    if (filtroMarcador != null) todos = todos.filter((a) => (filtroMarcador === SEM_MARCADOR ? !tagsDe(a).length : tagsDe(a).includes(filtroMarcador)));
    if (modoBusca === "filtrar" && consultaChat.grupos.length) todos = todos.filter((a) => casaItem(a));
    return todos;
  }, [c, filtroTipos, filtroRep, filtroConv, filtroVoz, v, filtroMembro, filtroMarcador, tagsDe, modoBusca, consultaChat, casaItem]);
  marc.ordem.current = audios;
  const filtrando = filtroRep === "todos" || !!filtroConv || filtroVoz != null || filtroTipos.length > 0 || filtroMembro != null || filtroMarcador != null;
  const filtroMembroInfo = filtroMembro != null ? c?.membros.find((m) => m.chave === filtroMembro) : undefined;
  const comRemetente = useMemo(() => !!c?.audios.some((a) => a.remetente || a.de_titular != null), [c]);
  // Acertos entre as mensagens mostradas (com os outros filtros aplicados), na ordem da conversa.
  const acertos = useMemo(() => (consultaChat.grupos.length ? audios.flatMap((a, i) => (casaItem(a) ? [i] : [])) : []), [audios, consultaChat, casaItem]);
  const ocorrenciasBusca = acertos.length;
  const atual = acertos.length ? Math.min(acertoAtual, acertos.length - 1) : -1;
  useEffect(() => setAcertoAtual(0), [buscaChat, id, modoBusca]);
  const irAcerto = (passo: number) => {
    if (!acertos.length) return;
    const k = (atual + passo + acertos.length) % acertos.length;
    setAcertoAtual(k);
    pularPara.current = audios[acertos[k]].id;
    setPulo((n) => n + 1);
  };
  // Rola até a mensagem do acerto (a janela já a desenhou: o alvo dela é o acerto atual).
  const pularPara = useRef<number | null>(null);
  const idxSel = audioSel != null ? audios.findIndex((a) => a.id === audioSel) : -1;
  const idx = idxSel;
  // Só um trecho da conversa fica desenhado (milhares de mensagens de uma vez travavam a página por segundos).
  const jan = useJanela(audios, atual >= 0 && pularPara.current != null ? acertos[atual] : idx);
  useEffect(() => {
    if (pularPara.current == null) return;
    document.getElementById(`msg-${pularPara.current}`)?.scrollIntoView({ block: "center" });
    pularPara.current = null;
  });
  // A lista de conversas também (casos com milhares de conversas): cada clique redesenhava todas.
  const janLista = useJanela(
    filtradas,
    filtradas.findIndex((x) => String(x.id) === id),
  );

  return (
    <div className="k-md flex h-full" data-detalhe={!!id}>
      {/* Lista de conversas */}
      <div className="k-md-lista flex w-80 shrink-0 flex-col border-r border-border">
        <div className="space-y-2 border-b border-border p-3">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-faint" />
            <input className="input w-full pl-9" placeholder="Buscar conversa, número, rótulo…" value={busca} onChange={(e) => setBusca(e.target.value)} />
          </div>
          {variasFontes && (
            <FontesChips
              fontes={(meta?.fontes ?? []).map((f) => ({ id: f.id, nome: nomeDaFonte(f.id) }))}
              valor={fontesSel}
              onChange={escolherFonte}
              suspensoAcima={2}
            />
          )}
          <div className="flex gap-2">
            <select className="input min-w-0 flex-1 truncate py-1 text-xs" value={conta} onChange={(e) => setConta(e.target.value)}>
              <option value="">Todas as contas</option>
              {contasVisiveis.map((ct) => (
                <option key={ct.id} value={ct.id}>
                  {ct.rotulo || ct.telefone}
                  {variasFontes && fontesSel.length !== 1 && ct.fontes?.length ? ` · ${ct.fontes.map(nomeDaFonte).join(", ")}` : ""}
                </option>
              ))}
            </select>
            <select className="input min-w-0 flex-1 truncate py-1 text-xs" value={tipo} onChange={(e) => setTipo(e.target.value)}>
              <option value="">Todos os tipos</option>
              {Object.keys(TIPO_CONVERSA).map((k) => (
                <option key={k} value={k}>
                  {rotuloTipoConversa(k, "whatsapp")}
                </option>
              ))}
            </select>
          </div>
          <div className="flex items-center justify-between gap-2 text-xs text-faint">
            <span data-testid="conversas-contagem">
              {num(filtradas.length)} conversas
              {achados && !!Object.keys(achados).length && ` · ${num(Object.keys(achados).length)} com o termo nas mensagens`}
            </span>
            <select
              className="rounded border-0 bg-transparent py-0 pr-1 text-xs text-faint hover:text-text"
              value={ordemLista}
              onChange={(e) => setOrdemLista(e.target.value as OrdemConversas)}
              aria-label="Ordem da lista de conversas"
              title="Ordem da lista (vale em todos os seus aparelhos)"
            >
              <option value="itens">Mais itens primeiro</option>
              <option value="recentes">Mais recentes primeiro</option>
              <option value="nome">Pelo nome</option>
            </select>
          </div>
          {acervos.length > 0 && (
            <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-faint" data-testid="conversas-acervos">
              <span>Também no caso:</span>
              {acervos.map((a, i) => (
                <span key={a.chave}>
                  {i > 0 && <span className="mr-2">·</span>}
                  <Link to={a.url} className="hover:text-accent" title={`Ver ${a.rotulo.toLowerCase()} em ${a.pagina} (não são conversas)`}>
                    {a.rotulo} <span className="font-mono tabular-nums">{num(a.n)}</span>
                  </Link>
                </span>
              ))}
            </div>
          )}
        </div>
        <div ref={janLista.rolagem} className="min-h-0 flex-1 overflow-y-auto [overflow-anchor:none]">
          {colecoesVisiveis.length > 0 && (
            <button
              type="button"
              className="flex w-full items-center gap-2 border-b border-border/50 px-4 py-1.5 text-left text-xs font-medium text-muted transition hover:bg-surface-3 hover:text-text"
              onClick={() => setPrefColecoes(colecoesAbertas ? "recolhidas" : "abertas")}
              aria-expanded={mostrarColecoes}
              title="Coleções do aparelho: todos os vídeos, fotos e documentos de cada fonte, sem mudar de conversa"
            >
              <ChevronRight className={clsx("size-3.5 shrink-0 transition", mostrarColecoes && "rotate-90")} />
              Coleções do aparelho
              <span className="ml-auto font-mono tabular-nums text-faint">{num(colecoesVisiveis.length)}</span>
            </button>
          )}
          {(mostrarColecoes ? colecoesVisiveis : []).map((x) => (
            <button
              key={x.id}
              onClick={() => abrir(x.id)}
              className={clsx(
                "flex w-full items-center gap-3 border-b border-border/50 px-4 py-2.5 text-left transition",
                x.id === id ? "bg-accent-soft" : "hover:bg-surface-3",
              )}
              title="Coleção do aparelho: anexos de todas as conversas e arquivos do aparelho, sem mudar de conversa"
            >
              <div className="grid size-10 shrink-0 place-items-center rounded-full bg-accent/15 text-lg">{x.icone}</div>
              <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                <div className="flex items-center gap-2">
                  <span className="min-w-0 truncate text-sm font-semibold">{x.nome}</span>
                  {variasFontes && x.fonte != null && <SeloFonte nome={nomeDaFonte(x.fonte)} cor={corFonte(x.fonte)} />}
                  <span className="ml-auto font-mono text-xs text-muted tabular-nums">{num(x.n)}</span>
                </div>
                <div className="truncate text-xs text-faint">
                  Coleção do aparelho{x.aparelho && ` · ${x.aparelho}`} · até {data(x.fim)}
                </div>
              </div>
            </button>
          ))}
          {!!porConteudo.data?.ignorados.length && !!buscaAtraso && (
            <div className="border-b border-border/50 px-4 py-1.5 text-xs text-warn" data-testid="busca-ignorados">
              Ignorado na busca pelo conteúdo: {porConteudo.data.ignorados.map((t) => `“${t}”`).join(", ")} (a busca não usa palavras de uma letra, nem NÃO ou
              -termo sem outro termo ao lado).
            </div>
          )}
          {mostrarColecoes && colecoesVisiveis.length > 0 && <div className="h-1.5 border-b border-border bg-surface-2/40" />}
          {lista.isLoading && <Carregando />}
          {janLista.haAntes && <div ref={janLista.topo} className="h-px" />}
          {janLista.visiveis.map((x) => (
            <button
              key={x.id}
              onClick={() => {
                const a = achados?.[String(x.id)];
                if (a) setBuscaChat(busca.trim());
                abrir(x.id, a?.id);
              }}
              className={clsx(
                "flex w-full items-center gap-3 border-b border-border/50 px-4 py-2.5 text-left transition",
                String(x.id) === id ? "bg-accent-soft" : "hover:bg-surface-3",
              )}
            >
              <Avatar chaves={[x.jid, x.numero]} nome={nomeConversa(x)} grupo={x.tipo === "grupo"} />
              <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                <div className="flex items-center gap-2">
                  <span className="min-w-0 flex-1 truncate text-sm font-medium" title={origemDoNome(x) ?? undefined}>
                    {nomeConversa(x)}
                  </span>
                  {achados?.[String(x.id)] && (
                    <span
                      className="rounded bg-accent-soft px-1.5 font-mono text-[0.6875rem] text-accent tabular-nums"
                      title={`${achados[String(x.id)].n} mensagens com a busca`}
                      data-testid="badge-acertos"
                    >
                      {num(achados[String(x.id)].n)}
                    </span>
                  )}
                  <span className="font-mono text-xs text-muted tabular-nums">{num(x.n)}</span>
                </div>
                <div className="flex items-center gap-1.5 text-xs text-faint">
                  {x.tipo === "grupo" && <Users className="size-3" />}
                  <span className="truncate">
                    {rotuloTipoConversa(x.tipo, x.app)} · {nomeConta(x)} · até {data(x.fim)}
                  </span>
                </div>
                {achados?.[String(x.id)] && (
                  <div className="truncate text-xs text-muted" data-testid="trecho-acerto">
                    {achados[String(x.id)].previa}
                  </div>
                )}
              </div>
            </button>
          ))}
          {janLista.haDepois && <div ref={janLista.fundo} className="h-px" />}
        </div>
      </div>

      {/* Conversa (ou coleção) */}
      {ehColecao ? (
        <ColecaoView chave={id!} />
      ) : (
        <div className="k-md-detalhe flex min-w-0 flex-1 flex-col">
          {!id ? (
            <Vazio titulo="Selecione uma conversa">As mensagens aparecem em ordem cronológica, agrupadas por dia e sessão.</Vazio>
          ) : conv.isLoading || !c ? (
            <Carregando tela />
          ) : (
            <>
              <div className="k-conv-cab border-b border-border px-6 py-4">
                <VoltarCelular rotulo="Conversas" onClick={() => nav(`/conversas${fonte ? `?fonte=${fonte}` : ""}`)} />
                <div className={clsx("flex flex-wrap gap-3", cabAberto ? "items-start" : "items-center")}>
                  <Avatar
                    chaves={[c.jid, c.numero]}
                    nome={nomeConversa(c)}
                    grupo={c.tipo === "grupo"}
                    className={cabAberto ? "size-12 text-base" : "size-9 text-sm"}
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <h1 className={clsx("truncate font-semibold", cabAberto ? "text-lg" : "text-base")} title={origemDoNome(c) ?? undefined}>
                        {nomeConversa(c)}
                      </h1>
                      {podeEditar && (
                        <button className="btn btn-ghost p-1" onClick={() => setRotular(true)} title="Identificar">
                          <Pencil className="size-3.5" />
                        </button>
                      )}
                      <button
                        className="btn btn-ghost shrink-0 px-1.5 py-0.5 text-xs text-muted"
                        onClick={() => setCabAberto((a) => !a)}
                        aria-expanded={cabAberto}
                        title={cabAberto ? "Recolher o cabeçalho" : "Mostrar detalhes, filtros por tipo, vozes, repetidos e memória da IA"}
                      >
                        {cabAberto ? <ChevronUp className="size-3.5" /> : <ChevronDown className="size-3.5" />}
                        {cabAberto ? "recolher" : "detalhes"}
                      </button>
                    </div>
                    {!cabAberto && (
                      <div className="mt-0.5 flex min-w-0 items-center gap-1.5 text-xs text-muted">
                        <span className="truncate">
                          {rotuloTipoConversa(c.tipo, c.app)} · conta {nomeConta(c)} · {num(c.audios.length)}{" "}
                          {porTipo.length > 1 ? (c.audios.length === 1 ? "item" : "itens") : c.audios.length === 1 ? "áudio" : "áudios"} ·{" "}
                          {data(c.audios[0]?.ts_local)} – {data(c.audios[c.audios.length - 1]?.ts_local)}
                        </span>
                        {chipVozes}
                        {c.fora_do_caso && (
                          <Link
                            to="/fontes"
                            className="chip shrink-0 border-warn/50 bg-warn/10 text-warn hover:brightness-125"
                            title="Esta conversa só existe numa fonte que o analista deixou fora do caso: ela não entra nas contagens, no painel nem nos relatórios. Para considerá-la, traga a fonte de volta em Fontes."
                          >
                            <EyeOff className="size-3" /> fonte fora do caso
                          </Link>
                        )}
                      </div>
                    )}
                    {cabAberto && (
                      <div className="mt-1 flex flex-wrap items-center gap-1.5 text-xs">
                        <span className="chip">{rotuloTipoConversa(c.tipo, c.app)}</span>
                        {c.telefone && (c.rotulo || c.nome_fonte) && <span className="chip">{c.telefone}</span>}
                        {!c.rotulo && c.nome_fonte && (
                          <span
                            className="chip text-faint"
                            title={[
                              origemDoNome(c),
                              ...(c.nome_alternativas ?? []).map((n) => `Também: “${n.nome}” (${ORIGEM_NOME[n.origem] ?? n.origem})`),
                            ].join("\n")}
                          >
                            nome: {ORIGEM_NOME[c.nome_origem ?? ""] ?? "fonte"}
                            {!!c.nome_alternativas?.length && ` · +${c.nome_alternativas.length}`}
                          </span>
                        )}
                        {c.uf && <span className="chip">{c.uf}</span>}
                        <span className="chip">conta {nomeConta(c)}</span>
                        {porTipo.length <= 1 ? (
                          <span className="chip">
                            {num(soAudios.length)} áudios{duracaoTotal > 0 && ` · ${horas(duracaoTotal)}`}
                          </span>
                        ) : (
                          porTipo.map(([t, n]) => (
                            <button
                              key={t}
                              onClick={() => setFiltroTipos((f) => (f.includes(t) ? f.filter((x) => x !== t) : [...f, t]))}
                              className={clsx("chip hover:brightness-125", filtroTipos.includes(t) && "border-accent bg-accent/15 text-accent")}
                              title={`Mostrar só ${nomeTipo(t, 2)} (clique de novo para tirar o filtro; dá para combinar tipos)`}
                            >
                              {num(n)} {nomeTipo(t, n)}
                              {t === "audio" && duracaoTotal > 0 && ` · ${horas(duracaoTotal)}`}
                            </button>
                          ))
                        )}
                        <span className="chip">
                          {data(c.audios[0]?.ts_local)} – {data(c.audios[c.audios.length - 1]?.ts_local)}
                        </span>
                        {repetidos > 0 && (
                          <button
                            onClick={() => setPainelRep((v) => !v)}
                            className={clsx("chip border-accent-2/50 text-accent-2 hover:brightness-125", painelRep && "bg-accent-2/15")}
                            title="Áudios desta conversa cujo arquivo idêntico (SHA-256) também está em outra conversa"
                          >
                            <Link2 className="size-3" /> {num(repetidos)} repetidos em {num(c.compartilhados?.length ?? 0)}{" "}
                            {c.compartilhados?.length === 1 ? "conversa" : "conversas"}
                          </button>
                        )}
                        {chipVozes}
                        {c.membros.length > 0 && (
                          <button
                            onClick={() => setPainelMembros((x) => !x)}
                            className={clsx("chip border-accent/50 text-accent hover:brightness-125", painelMembros && "bg-accent/15")}
                            title="Participantes do grupo segundo o relatório da extração: administradores, titular, ex-membros e quantas mensagens cada um mandou"
                          >
                            <Users className="size-3" /> {num(c.membros.filter((m) => !m.ex).length)}{" "}
                            {c.membros.filter((m) => !m.ex).length === 1 ? "membro" : "membros"}
                          </button>
                        )}
                        {c.dialogo?.length > 1 && (
                          <button
                            onClick={alternarJuntos}
                            className={clsx("chip border-accent/50 text-accent hover:brightness-125", juntos && "bg-accent/15")}
                            title={
                              "A mesma conversa também foi extraída de outro aparelho: " +
                              c.dialogo
                                .filter((d) => d.id !== c.id)
                                .map((d) => `conta ${d.conta_telefone ?? d.conta_numero} (${d.itens} itens)`)
                                .join(", ") +
                              ". Juntos, cada mensagem aparece uma vez, do ponto de vista desta conta."
                            }
                          >
                            <ArrowLeftRight className="size-3" /> {juntos ? "mostrando os dois lados juntos" : "ver os dois lados juntos"}
                          </button>
                        )}
                        {c.dialogo
                          ?.filter((d) => d.id !== c.id)
                          .map((d) => (
                            <Link key={d.id} to={`/conversas/${d.id}`} className="chip border-accent/50 text-accent hover:brightness-125">
                              <Smartphone className="size-3" /> no aparelho de {d.conta_nome ?? d.conta_telefone ?? d.conta_numero}
                            </Link>
                          ))}
                        {(c.duplicatas_ocultas > 0 || verDup) && (
                          <button
                            onClick={() => setVerDup((v) => !v)}
                            className={clsx("chip hover:brightness-125", verDup && "border-accent-2/50 bg-accent-2/15 text-accent-2")}
                            title="Mensagens que outra fonte também registrou (nova extração do mesmo aparelho, por exemplo). Ocultas, cada mensagem aparece uma vez."
                          >
                            <Copy className="size-3" />{" "}
                            {verDup ? "ocultar repetidas de outra fonte" : `${num(c.duplicatas_ocultas)} repetidas de outra fonte ocultas`}
                          </button>
                        )}
                        {c.fora_do_caso && (
                          <Link
                            to="/fontes"
                            className="chip border-warn/50 bg-warn/10 text-warn hover:brightness-125"
                            title="Esta conversa só existe numa fonte que o analista deixou fora do caso: ela não entra nas contagens, no painel nem nos relatórios. Para considerá-la, traga a fonte de volta em Fontes."
                          >
                            <EyeOff className="size-3" /> fonte fora do caso
                          </Link>
                        )}
                        {c.mesmo_numero_em?.map((m) => (
                          <Link key={m.id} to={`/conversas/${m.id}`} className="chip border-accent-2/50 text-accent-2 hover:brightness-125">
                            <Link2 className="size-3" /> mesma pessoa na conta {m.conta_numero}
                          </Link>
                        ))}
                      </div>
                    )}
                    {cabAberto && c.notas && <div className="mt-2 text-xs text-muted">{c.notas}</div>}
                  </div>
                  <div className="flex items-center gap-2">
                    <div className="relative">
                      <Search className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-faint" />
                      <input
                        className="input w-56 py-1.5 pl-8 text-xs"
                        placeholder={modoBusca === "filtrar" ? "Filtrar a conversa…" : "Destacar na conversa…"}
                        title="Aspas para frase, OU, NÃO ou -palavra para excluir. Enter vai ao próximo acerto, Shift+Enter ao anterior."
                        value={buscaChat}
                        onChange={(e) => setBuscaChat(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") {
                            e.preventDefault();
                            irAcerto(e.shiftKey ? -1 : 1);
                          } else if (e.key === "Escape") setBuscaChat("");
                        }}
                      />
                    </div>
                    {termos.length > 0 && (
                      <>
                        <span className="whitespace-nowrap text-[0.6875rem] text-muted" data-testid="contador-busca">
                          {ocorrenciasBusca ? `${atual + 1} de ${num(ocorrenciasBusca)}` : "nada encontrado"}
                        </span>
                        <button className="btn btn-ghost px-1 py-0.5" onClick={() => irAcerto(-1)} disabled={!ocorrenciasBusca} aria-label="Acerto anterior">
                          <ChevronUp className="size-3.5" />
                        </button>
                        <button className="btn btn-ghost px-1 py-0.5" onClick={() => irAcerto(1)} disabled={!ocorrenciasBusca} aria-label="Próximo acerto">
                          <ChevronDown className="size-3.5" />
                        </button>
                      </>
                    )}
                    <button
                      className={clsx("chip hover:brightness-125", modoBusca === "filtrar" && "border-accent-2/50 bg-accent-2/15 text-accent-2")}
                      onClick={() => setModoBusca((m) => (m === "filtrar" ? "destacar" : "filtrar"))}
                      aria-pressed={modoBusca === "filtrar"}
                      title="Filtrar: mostra só as mensagens que casam. Destacar: mostra a conversa toda e marca as que casam."
                    >
                      <Filter className="size-3" /> Filtrar
                    </button>
                    <FiltroMarcador valor={filtroMarcador} onChange={setFiltroMarcador} audios={c.audios} tagsDe={marc.tagsDe} />
                    {podeEditar && <BarraMarcar alvo={marc.alvo} selecionadas={marc.sel.size} onLimpar={marc.limpar} />}
                    {podeEditar && (
                      <Link
                        className="btn"
                        to={`/processamento?conversa=${c.id}`}
                        title="Transcrição, texto das mídias, descrição, classificação e dossiê desta conversa"
                      >
                        <Cog className="size-4" /> Processar
                      </Link>
                    )}
                    <a
                      className="btn"
                      href={urlLeitor(c.id, audioSel)}
                      target="_blank"
                      rel="noopener"
                      title="Abrir no leitor (visual de aplicativo de mensagens, com as observações da análise)"
                    >
                      <BookOpen className="size-4" /> Leitor
                    </a>
                    {podeEditar && (
                      <button
                        className="btn"
                        onClick={() => setExportar(true)}
                        title="Pacote do leitor para entregar (abre no navegador, sem o kinsight), escolhendo o que vai"
                      >
                        <PackageOpen className="size-4" /> Exportar
                      </button>
                    )}
                    <a className="btn" href={urlExportConversa(c.id)}>
                      <FileText className="size-4" /> TXT
                    </a>
                  </div>
                </div>
                <AdminConversa
                  c={{ id: c.id, conta_id: c.conta_id, n: c.audios.length, nome: nomeConversa(c), conta: nomeConta(c) }}
                  onApagada={() => nav("/conversas")}
                />
                {painelRep && (
                  <Repetidos
                    conversa={c.id}
                    grupos={c.compartilhados ?? []}
                    filtro={filtroRep}
                    repetidos={repetidos}
                    onFiltro={(f) => setFiltroRep((atual) => (atual === f ? null : f))}
                  />
                )}
                {!comRemetente && v && v.com_voz > 0 && <AvisosLadoPorVoz v={v} />}
                {painelMembros && c.membros.length > 0 && (
                  <Membros c={c} filtro={filtroMembro} onFiltro={(f) => setFiltroMembro((atual) => (atual === f ? null : f))} />
                )}
                {filtrando && (
                  <div className="mt-3 flex items-center gap-2 rounded-lg border border-accent-2/40 bg-accent-2/10 px-3 py-1.5 text-xs">
                    <Filter className="size-3.5 shrink-0 text-accent-2" />
                    <span className="flex-1">
                      Mostrando {num(audios.length)} de {num(c.audios.length)} {porTipo.length > 1 ? "itens" : "áudios"}:{" "}
                      {filtroTipos.length > 0 && (
                        <>
                          só <b>{filtroTipos.map((t) => nomeTipo(t, 2)).join(", ")}</b>
                          {(filtroRep != null || filtroVoz != null) && "; "}
                        </>
                      )}
                      {filtroConv ? (
                        <>
                          repetidos em <b>{nomeConversa(filtroConv)}</b> (conta {nomeConta(filtroConv)})
                        </>
                      ) : filtroRep === "todos" ? (
                        "só os repetidos em outras conversas"
                      ) : null}
                      {filtroRep != null && filtroVoz != null && " e "}
                      {filtroVoz === "sem" ? (
                        "sem falante pela voz"
                      ) : filtroVoz === "diverge" ? (
                        "com voz diferente da do remetente"
                      ) : filtroVoz != null ? (
                        <>
                          falados por <b>{filtroVozInfo ? nomeVoz(filtroVozInfo) : `voz #${filtroVoz}`}</b> (pela voz)
                        </>
                      ) : null}
                      {filtroMembro != null && (
                        <>
                          {(filtroRep != null || filtroVoz != null) && " e "}
                          enviados por <b>{filtroMembroInfo ? nomeMembro(filtroMembroInfo) : filtroMembro.split("@")[0]}</b>
                        </>
                      )}
                    </span>
                    <button
                      className="btn btn-ghost px-1.5 py-0.5 text-xs"
                      onClick={() => {
                        setFiltroRep(null);
                        setFiltroVoz(null);
                        setFiltroTipos([]);
                        setFiltroMembro(null);
                      }}
                    >
                      <X className="size-3.5" /> limpar
                    </button>
                  </div>
                )}
                {cabAberto && <MemoriaIa conversa={c.id} />}
                {cabAberto && (
                  <div className="mt-3 flex items-center gap-2 rounded-lg bg-surface-2/60 px-3 py-1.5 text-[0.6875rem] text-muted">
                    <Info className="size-3.5 shrink-0" />
                    {c.jid.startsWith("backup_google:")
                      ? "Backup do WhatsApp no Google Drive: sem contato nem texto. A direção vem da pasta Enviados do WhatsApp; nas notas de voz, só a semelhança de voz sugere o lado (pista, não perícia de locutor). A data costuma ser só o dia, tirado do nome do arquivo."
                      : c.tipo === "arquivos"
                        ? `${c.app === "whatsapp" ? "Mídias encontradas no backup do WhatsApp" : "Arquivos encontrados no aparelho"}, sem vínculo com mensagem: não há remetente nem diálogo, e a ordem é só a das datas. O horário é o do sistema de arquivos (modificação ou criação), que muda com cópia ou download — não é o de envio ou recebimento.`
                        : comRemetente
                          ? "Remetente e horário segundo o relatório (UFDR). O falante provável pela semelhança de voz é pista, não perícia de locutor."
                          : "Remetente não consta no WhatsApp (sem base de mensagens); o falante provável pela semelhança de voz é pista, não perícia de locutor. Horários = gravação da mídia no backup."}
                  </div>
                )}
              </div>
              <div ref={setCorpo} className="k-conv-corpo relative flex min-h-0 flex-1" data-estreita={estreita}>
                {painelVoz && v && v.resumo.length > 0 && (
                  <Falantes
                    key={c.id}
                    v={v}
                    cores={corVoz}
                    filtro={filtroVoz}
                    onFiltro={(f) => setFiltroVoz((atual) => (atual === f ? null : f))}
                    onIdentificar={setIdentVoz}
                    onFechar={alternarVozes}
                    porVoz={!comRemetente}
                  />
                )}
                <div ref={jan.rolagem} className="min-h-0 min-w-0 flex-1 overflow-y-auto px-6 py-4 [overflow-anchor:none]">
                  {jan.haAntes && <div ref={jan.topo} className="h-px" />}
                  {jan.visiveis.map((a, j) => {
                    const i = jan.ini + j;
                    const ant = audios[i - 1];
                    const novoDia = !ant || ant.ts_local?.slice(0, 10) !== a.ts_local?.slice(0, 10);
                    const novaSessao = !ant || ant.sessao !== a.sessao;
                    const casa = termos.length > 0 && casaItem(a);
                    const audio = ehAudio(a);
                    // Nome do falante no topo do balão só quando muda (ou em novo dia/sessão), como em grupo do WhatsApp.
                    const fa = audio ? falante(a.id) : undefined;
                    const mostraFalante = !!fa && (novoDia || novaSessao || falante(ant.id)?.voz_id !== fa.voz_id);
                    // Remetente segundo a fonte (UFDR), também só quando muda (ligações e avisos interrompem a sequência).
                    const rem = remetente(a, c);
                    const mostraRem = !!rem && (novoDia || novaSessao || !ant || ehLinha(ant) || remetente(ant, c)?.chave !== rem.chave);
                    // Fonte sem remetente (nuvem): o lado vem da voz (locutor = titular da conta); sem voz, balão neutro.
                    const porVoz = !comRemetente;
                    const semAutoria = porVoz && !fa;
                    const titular = porVoz ? fa?.lado === "locutor" : a.de_titular === 1;
                    const citado = a.resposta_id != null ? porId.get(a.resposta_id) : undefined;
                    return (
                      <div key={a.id}>
                        {novoDia && (
                          <div className="sticky top-0 z-10 my-3 flex justify-center">
                            <span className="chip bg-surface text-text shadow-sm">{a.ts_local ? diaExtenso(a.ts_local) : "sem data"}</span>
                          </div>
                        )}
                        {novaSessao && !novoDia && (
                          <div className="my-3 flex items-center gap-2 text-[0.625rem] uppercase tracking-widest text-faint">
                            <div className="h-px flex-1 bg-border" /> sessão {a.sessao} <div className="h-px flex-1 bg-border" />
                          </div>
                        )}
                        {ehLinha(a) ? (
                          <div className={clsx(termos.length > 0 && !casa && "opacity-40")}>
                            <LinhaCentral
                              a={a}
                              selecionado={a.id === audioSel}
                              marcada={marc.sel.has(a.id)}
                              onClick={(e) => !marc.clique(e, a.id) && selecionar(a.id)}
                              termos={termos}
                            />
                          </div>
                        ) : (
                          <div
                            id={`msg-${a.id}`}
                            onClick={(e) => !marc.clique(e, a.id) && selecionar(a.id)}
                            className={clsx(
                              "group mb-1.5 flex w-fit min-w-[14rem] max-w-3xl cursor-pointer gap-3 rounded-2xl border px-3 py-2 transition",
                              marc.sel.has(a.id) && "ring-2 ring-accent",
                              titular ? "ml-auto rounded-tr-md" : "rounded-tl-md",
                              semAutoria && "border-dashed",
                              a.id === audioSel
                                ? "border-accent bg-accent-soft"
                                : titular
                                  ? "border-accent/25 bg-accent/[0.06] hover:border-accent/50"
                                  : "border-border bg-surface hover:border-border-strong",
                              termos.length > 0 && !casa && "opacity-40",
                            )}
                          >
                            {audio && (
                              <button
                                onClick={(e) => {
                                  e.stopPropagation();
                                  tocar(a.id);
                                }}
                                disabled={!a.tem_arquivo}
                                title={a.tem_arquivo ? undefined : "Arquivo de áudio não localizado"}
                                className="mt-0.5 grid size-8 shrink-0 place-items-center rounded-full bg-surface-3 text-accent transition hover:bg-accent hover:text-accent-ink disabled:opacity-40"
                              >
                                {tocando === a.id ? <Pause className="size-3.5" /> : <Play className="ml-0.5 size-3.5" />}
                              </button>
                            )}
                            <div className="min-w-0 flex-1">
                              {mostraRem && (
                                <div
                                  className={clsx(
                                    "mb-0.5 flex w-fit items-center gap-1.5 text-xs font-semibold",
                                    rem.titular ? "text-accent" : "text-accent-2",
                                  )}
                                  title={rem.titulo}
                                >
                                  {c.tipo === "grupo" && !rem.titular && <Avatar chaves={[a.remetente]} nome={rem.nome} className="size-5 text-[0.5625rem]" />}
                                  {rem.nome}
                                </div>
                              )}
                              {mostraFalante && <NomeFalante f={fa} cor={corVoz.get(fa.voz_id)} avatar={porVoz && !titular} />}
                              {semAutoria && (novoDia || novaSessao || !ant || ehLinha(ant) || !!falante(ant.id)) && (
                                <div
                                  className="mb-0.5 text-[0.625rem] italic text-faint"
                                  title="A fonte (backup da nuvem) não registra quem enviou esta mensagem, e ela não tem áudio para comparar a voz. A mensagem está íntegra; só o lado do balão não é conhecido."
                                >
                                  remetente não identificado
                                </div>
                              )}
                              {a.resposta_id != null ? (
                                <Citacao citado={citado} onIr={() => selecionar(a.resposta_id!)} />
                              ) : a.resposta_sem_alvo ? (
                                <Citacao citado={undefined} semAlvo onIr={() => {}} />
                              ) : null}
                              <Anexos a={a} onAmpliar={setAmpliar} />
                              {audio ? (
                                <div className="text-sm leading-relaxed">
                                  {a.transcricao ? <Destaque texto={a.transcricao} termos={termos} /> : <i className="text-faint">sem transcrição</i>}
                                  {a.transcricao && a.transcricao_manual && (
                                    <div className="mt-0.5">
                                      <SeloTranscricao manual />
                                    </div>
                                  )}
                                </div>
                              ) : a.texto ? (
                                <div className="whitespace-pre-wrap break-words text-sm leading-relaxed">
                                  <Destaque texto={a.texto} termos={termos} />
                                </div>
                              ) : !anexosVisiveis(a).length ? (
                                <i className="text-sm text-faint">
                                  {a.item_tipo === "texto" ? "mensagem sem texto" : `${nomeTipo(a.item_tipo ?? "outro", 1)} sem arquivo`}
                                </i>
                              ) : null}
                              <TextosAnexos a={a} termos={termos} />
                              {a.llm_resumo && <div className="mt-1 text-xs text-accent-2">{a.llm_resumo}</div>}
                              <div className={clsx("mt-1 flex flex-wrap items-center gap-1.5 text-[0.6875rem] text-faint", titular && "justify-end")}>
                                <span className="font-mono">{hora(a.ts_local)}</span>
                                {audio && a.duracao != null && <span>· {dur(a.duracao)}</span>}
                                {a.status_msg && !audio && <span title="Situação informada pelo relatório">· {STATUS_MSG[a.status_msg] ?? a.status_msg}</span>}
                                <Selos a={a} />
                                {audio && fa?.confere === 0 && (
                                  <span
                                    className="chip py-0 text-warn"
                                    title="A voz deste áudio original não é a voz da maioria dos áudios originais deste remetente: outra pessoa usando o aparelho, encaminhamento sem marca ou erro do agrupamento. Ouça antes de concluir."
                                  >
                                    <TriangleAlert className="size-3" /> voz diferente do remetente
                                  </span>
                                )}
                                {audio && v?.terceiros[a.id] === "copia" && (
                                  <span
                                    className="chip py-0 text-faint"
                                    title="Cópia de um áudio que já tinha sido enviado antes por outra pessoa (mesmo SHA-256): voz de terceiro, fora da conferência voz × remetente"
                                  >
                                    voz de terceiro
                                  </span>
                                )}
                                <IaBadge n={a.llm_relevancia} triagem={a.llm_triagem} />
                                <RelBadge n={a.relevancia} />
                                {a.verificado && <CircleCheck className="size-3.5 text-ok" />}
                                {audio && <StatusBadge s={a.status_transcricao} />}
                                {audio && a.n_ocorrencias > 1 && (
                                  <span
                                    className="chip py-0 text-accent-2"
                                    title={`Arquivo idêntico em ${a.n_ocorrencias} locais (contando este). Clique no áudio para ver onde.`}
                                  >
                                    <Link2 className="size-3" /> {a.n_ocorrencias}
                                  </span>
                                )}
                                <ChipsMarcadores nomes={marc.tagsDe(a)} onTirar={podeEditar ? (n) => marc.aplicar([a.id], [n], true) : undefined} />
                              </div>
                            </div>
                          </div>
                        )}
                      </div>
                    );
                  })}
                  {jan.haDepois && (
                    <div ref={jan.fundo}>
                      <Carregando texto="Carregando mais mensagens…" />
                    </div>
                  )}
                </div>
              </div>
            </>
          )}
        </div>
      )}
      {audioSel != null && c && porId.get(audioSel) && !ehAudio(porId.get(audioSel)!) && (
        <ItemDrawer
          key={audioSel}
          id={audioSel}
          remetente={(a) => remetente(a, c)?.nome ?? null}
          onClose={() => selecionar(null)}
          onPrev={idx > 0 ? () => selecionar(audios[idx - 1].id) : undefined}
          onNext={idx >= 0 && idx < audios.length - 1 ? () => selecionar(audios[idx + 1].id) : undefined}
        />
      )}
      {ampliar && <Ampliada lista={imagens} atual={ampliar} onTrocar={setAmpliar} onClose={() => setAmpliar(null)} />}
      {audioSel != null && c && (!porId.get(audioSel) || ehAudio(porId.get(audioSel)!)) && (
        <AudioDrawer
          id={audioSel}
          termos={termos}
          onClose={() => selecionar(null)}
          onSelect={(aid) => selecionar(aid)}
          onPrev={idx > 0 ? () => selecionar(audios[idx - 1].id) : undefined}
          onNext={idx >= 0 && idx < audios.length - 1 ? () => selecionar(audios[idx + 1].id) : undefined}
        />
      )}
      {rotular && c && <Rotular c={c} onClose={() => setRotular(false)} />}
      {exportar && c && <ExportarLeitor semente={{ conversas: [c.id] }} onClose={() => setExportar(false)} />}
      {identVoz != null && (
        <IdentificarVoz vozId={identVoz} amostra={v?.resumo.find((x) => x.voz_id === identVoz)?.amostra ?? null} onClose={() => setIdentVoz(null)} />
      )}
    </div>
  );
}
