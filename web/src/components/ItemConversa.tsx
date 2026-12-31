import clsx from "clsx";
import { useQuery } from "@tanstack/react-query";
import {
  ChevronLeft,
  ChevronRight,
  Clock,
  CornerUpLeft,
  Download,
  ExternalLink,
  File,
  FileText,
  Forward,
  Image as ImageIcon,
  Link2,
  Phone,
  PhoneIncoming,
  PhoneMissed,
  PhoneOutgoing,
  Copy,
  ShieldAlert,
  Smartphone,
  Trash2,
  TriangleAlert,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { BlocoAtividade } from "@/components/BlocoAtividade";
import { BlocoBackupGoogle, BlocoDrive } from "@/components/BlocoDrive";
import { BlocoFotos } from "@/components/BlocoFotos";
import { BlocoGmail } from "@/components/BlocoGmail";
import { api, urlAnexo, urlImagemAnexo, urlCapa } from "@/api/client";
import type { Anexo, AudioDetalhe, AudioItem, DadosLigacao } from "@/api/types";
import { ExtracoesAnexo, TextoExtraido } from "@/components/TextoMidia";
import { Carregando, Destaque } from "@/components/ui";
import LlmPainel from "@/components/LlmPainel";
import { ProcessarItem } from "@/components/Processar";
import { RostosDoItem } from "@/components/Rostos";
import VideoAnexo from "@/components/VideoAnexo";
import { useAtalhos, useTecla } from "@/lib/atalhos";
import { APP, dataHora, hora, tamanho } from "@/lib/format";
import { fonteDeConta, nomeFonte, useFontes } from "@/lib/fontes";
import { APARELHO } from "@/lib/preferencias";
import { ehItemDeAcervo } from "@/lib/acervos";
import { LinkAcervo } from "@/components/LinkAcervo";

export const ehAudio = (a: AudioItem) => (a.item_tipo ?? "audio") === "audio";
/** Itens mostrados como linha central (não são balão de mensagem). */
export const ehLinha = (a: AudioItem) => a.item_tipo === "ligacao" || a.item_tipo === "sistema";
/** Texto pesquisável do item: transcrição (áudio) e corpo/legenda (mensagem). */
export const textoDoItem = (a: AudioItem) => [a.transcricao, a.texto].filter(Boolean).join(" ");
export const apagada = (a: AudioItem) => !!a.deleted || a.estado_origem === "Deleted" || a.estado_origem === "Trash" || a.estado_origem === "Lixeira";

/** Nome do tipo no singular, minúsculo (para contagens: "1 imagem", "3 imagens"). */
const SINGULAR: Record<string, [string, string]> = {
  audio: ["áudio", "áudios"],
  texto: ["texto", "textos"],
  imagem: ["imagem", "imagens"],
  video: ["vídeo", "vídeos"],
  documento: ["documento", "documentos"],
  figurinha: ["figurinha", "figurinhas"],
  ligacao: ["ligação", "ligações"],
  sistema: ["aviso do aplicativo", "avisos do aplicativo"],
  outro: ["outro", "outros"],
};
export const nomeTipo = (tipo: string, n: number) => (SINGULAR[tipo] ?? [tipo, tipo])[n === 1 ? 0 : 1];
export const maiuscula = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
export const ORDEM_TIPOS = ["audio", "texto", "imagem", "video", "documento", "figurinha", "ligacao", "sistema", "outro"];

// ─── Ligação ─────────────────────────────────────────────────────────────────

const SITUACAO: Record<string, string> = {
  Incoming: "recebida",
  Outgoing: "efetuada",
  Established: "atendida",
  Missed: "perdida",
  Rejected: "rejeitada",
  NotEstablishedUnknownReason: "não completada",
  Cancelled: "cancelada",
};

export function descricaoLigacao(l: DadosLigacao | null | undefined): string {
  if (!l) return "Ligação";
  const dir = l.direcao === "Incoming" ? "recebida" : l.direcao === "Outgoing" ? "efetuada" : null;
  const sit = l.situacao && l.situacao !== l.direcao ? (SITUACAO[l.situacao] ?? l.situacao) : null;
  const partes = ["Ligação", dir, sit && sit !== dir ? `(${sit})` : null, l.duracao && l.duracao !== "00:00:00" ? `· ${l.duracao}` : null];
  return partes.filter(Boolean).join(" ");
}

function IconeLigacao({ l }: { l: DadosLigacao | null | undefined }) {
  if (l?.situacao === "Missed" || l?.situacao === "Rejected") return <PhoneMissed className="size-3.5 text-danger" />;
  if (l?.direcao === "Incoming") return <PhoneIncoming className="size-3.5 text-accent-2" />;
  if (l?.direcao === "Outgoing") return <PhoneOutgoing className="size-3.5 text-accent" />;
  return <Phone className="size-3.5" />;
}

/** Ligação ou aviso do aplicativo: linha compacta no meio da conversa. */
export function LinhaCentral({
  a,
  selecionado,
  marcada,
  onClick,
  termos,
}: {
  a: AudioItem;
  selecionado: boolean;
  marcada?: boolean;
  onClick: (e: React.MouseEvent) => void;
  termos: string[];
}) {
  const lig = a.item_tipo === "ligacao";
  return (
    <div id={`msg-${a.id}`} className="my-1.5 flex justify-center">
      <button
        onClick={onClick}
        className={clsx(
          "flex max-w-2xl items-center gap-2 rounded-full border px-3 py-1 text-left text-[0.6875rem] transition",
          selecionado ? "border-accent bg-accent-soft" : "border-border/70 bg-surface-2/60 text-muted hover:border-border-strong",
          marcada && "ring-2 ring-accent",
        )}
      >
        {lig ? <IconeLigacao l={a.ligacao} /> : <ShieldAlert className="size-3.5 shrink-0 text-faint" />}
        <span className="min-w-0">
          {lig ? (
            <>
              {descricaoLigacao(a.ligacao)}
              {a.ligacao?.fonte && <span className="text-faint"> · {APP[a.ligacao.fonte.toLowerCase()] ?? a.ligacao.fonte}</span>}
            </>
          ) : a.texto ? (
            <span className="line-clamp-2">
              <Destaque texto={a.texto} termos={termos} />
            </span>
          ) : (
            <i>aviso do aplicativo</i>
          )}
        </span>
        <span className="shrink-0 font-mono text-faint">{hora(a.ts_local)}</span>
        <Selos a={a} />
      </button>
    </div>
  );
}

// ─── Selos ───────────────────────────────────────────────────────────────────

export function Selos({ a }: { a: AudioItem }) {
  const anexos = (a.anexos ?? []).filter((n) => n.tipo !== "link" && n.tipo !== "outro" && (ehAudio(a) ? n.tipo !== "audio" : true));
  const divergente = a.hash_ok === 0 || anexos.some((n) => n.hash_ok === 0);
  const ausente = !ehAudio(a) && anexos.some((n) => !n.tem_arquivo);
  const { porId, varias } = useFontes();
  const tambem = a.tambem_fontes ?? [];
  return (
    <>
      {varias && (
        <span className="chip max-w-40 gap-1 truncate py-0 text-muted" title={`Fonte: ${nomeFonte(porId.get(a.fonte_id), a.fonte_id)}`}>
          <Smartphone className="size-3 shrink-0" /> {nomeFonte(porId.get(a.fonte_id), a.fonte_id)}
        </span>
      )}
      {!!a.duplicata_de && (
        <span
          className="chip gap-1 py-0 text-accent-2"
          title={`A mesma mensagem já está no caso por outra fonte (item #${a.duplicata_de}; ${
            a.duplicata_criterio === "msg_uid"
              ? "mesmo identificador da mensagem"
              : a.duplicata_criterio === "sha256_backup"
                ? "mesmo arquivo no backup do Google Drive"
                : a.duplicata_criterio === "sha256_horario"
                  ? "mesmo arquivo em horário próximo"
                  : a.duplicata_criterio === "conteudo_horario"
                    ? "mesmo conteúdo no mesmo segundo"
                    : a.duplicata_criterio === "conteudo_ordem"
                      ? "mesmo conteúdo sem horário, na mesma ordem"
                      : a.duplicata_criterio === "entrega_google"
                        ? "o mesmo em outra entrega desta conta do Google"
                        : "decisão do analista"
          }). Conta uma vez.`}
        >
          <Copy className="size-3" /> repetida
        </span>
      )}
      {tambem.length > 0 && (
        <span className="chip gap-1 py-0 text-accent-2" title="A mesma mensagem também foi registrada por outra(s) fonte(s)">
          <Copy className="size-3" /> também em {tambem.map((f) => nomeFonte(porId.get(f), f)).join(", ")}
        </span>
      )}
      {a.encaminhada && (
        <span className="chip gap-1 py-0 text-muted" title="Marcada pelo aplicativo como encaminhada">
          <Forward className="size-3" /> encaminhada
        </span>
      )}
      {apagada(a) && (
        <span
          className="chip gap-1 border-warn/50 py-0 text-warn"
          title={`Item apagado no aparelho e recuperado pela extração (estado: ${a.estado_origem ?? "apagado"})`}
        >
          <Trash2 className="size-3" /> apagada
        </span>
      )}
      {divergente && (
        <span className="chip gap-1 border-danger/50 py-0 text-danger" title="O arquivo extraído não confere com o hash informado no relatório">
          <TriangleAlert className="size-3" /> hash diverge
        </span>
      )}
      {ausente && (
        <span className="chip gap-1 py-0 text-faint" title="O relatório cita o arquivo, mas ele não foi localizado na extração">
          <File className="size-3" /> arquivo ausente
        </span>
      )}
    </>
  );
}

// ─── Citação (resposta) ──────────────────────────────────────────────────────

/** Mensagem citada numa resposta; ``semAlvo``: o relatório diz que é resposta, mas não qual mensagem. */
export function Citacao({ citado, onIr, semAlvo }: { citado: AudioItem | undefined; onIr: () => void; semAlvo?: boolean }) {
  const resumo = citado
    ? citado.texto || citado.transcricao || (citado.item_tipo === "ligacao" ? descricaoLigacao(citado.ligacao) : "") || "sem texto"
    : semAlvo
      ? "responde a uma mensagem (não identificada no relatório)"
      : "mensagem que não está nesta conversa";
  return (
    <button
      onClick={(e) => {
        e.stopPropagation();
        if (citado) onIr();
      }}
      disabled={!citado}
      className="mb-1 flex w-full items-start gap-1.5 rounded-lg border-l-2 border-accent-2 bg-surface-2/70 px-2 py-1 text-left text-xs text-muted enabled:hover:bg-surface-3"
      title={citado ? "Resposta a esta mensagem (clique para ir até ela)" : undefined}
    >
      <CornerUpLeft className="mt-0.5 size-3 shrink-0" />
      <span className="line-clamp-2">
        {citado?.item_tipo && citado.item_tipo !== "texto" && <b className="font-medium">{maiuscula(nomeTipo(citado.item_tipo, 1))}: </b>}
        {resumo}
      </span>
    </button>
  );
}

// ─── Anexos ──────────────────────────────────────────────────────────────────

/** Anexos visíveis no balão: tudo menos o próprio áudio de um item de áudio. */
export const anexosVisiveis = (a: AudioItem) => (a.anexos ?? []).filter((n) => !(ehAudio(a) && n.tipo === "audio"));

function LinkAnexo({ n }: { n: Anexo }) {
  const url = n.url && /^https?:\/\//i.test(n.url) ? n.url : null;
  const texto = n.url || n.nome || "link";
  return (
    <div className="flex min-w-0 items-center gap-1.5 text-xs">
      <Link2 className="size-3.5 shrink-0 text-accent-2" />
      {url ? (
        <a
          href={url}
          target="_blank"
          rel="noopener noreferrer nofollow"
          onClick={(e) => e.stopPropagation()}
          className="truncate text-accent-2 hover:underline"
          title={`${url}\nAbre fora do kinsight (site externo).`}
        >
          {texto}
        </a>
      ) : (
        <span className="truncate text-muted" title={texto}>
          {texto}
        </span>
      )}
    </div>
  );
}

/** Vídeo; quando a extração só trouxe a miniatura (arquivo é imagem), mostra a miniatura com aviso. */
function Video({ n, onAmpliar }: { n: Anexo; onAmpliar: (n: Anexo) => void }) {
  const [soPrevia, setSoPrevia] = useState(false);
  if (soPrevia) {
    return (
      <button
        onClick={(e) => {
          e.stopPropagation();
          onAmpliar(n);
        }}
        className="flex items-end gap-2 rounded-lg border border-dashed border-border bg-surface-2 p-1.5 text-left text-[0.6875rem] text-faint"
        title="A extração trouxe só a miniatura deste vídeo, não o vídeo"
      >
        <img src={urlImagemAnexo(n)} alt="" className="h-20 rounded object-contain" />
        <span className="pb-1">
          vídeo não extraído
          <br />
          só a miniatura
        </span>
      </button>
    );
  }
  return <VideoAnexo id={n.id} videoId={`video-anexo-${n.id}`} onError={() => setSoPrevia(true)} className="max-h-72 max-w-sm" />;
}

/** PDF (pelo tipo ou pela extensão): ganha a miniatura da primeira página. */
export const ehPdf = (n: Anexo) => n.tem_arquivo && ((n.mime ?? "").toLowerCase().startsWith("application/pdf") || /\.pdf$/i.test(n.nome ?? ""));

/** Miniatura da 1ª página do PDF; sem ela (o servidor não conseguiu gerar), fica ``reserva``. */
export function CapaPdf({ n, className, reserva = null }: { n: Anexo; className?: string; reserva?: React.ReactNode }) {
  const [falhou, setFalhou] = useState(false);
  if (falhou || !ehPdf(n)) return <>{reserva}</>;
  return <img src={urlCapa(n.id)} alt="" loading="lazy" onError={() => setFalhou(true)} className={clsx("bg-white object-cover object-top", className)} />;
}

function Arquivo({ n, onAmpliar }: { n: Anexo; onAmpliar: (n: Anexo) => void }) {
  if (!n.tem_arquivo) {
    return (
      <div className="flex items-center gap-2 rounded-lg border border-dashed border-border px-2.5 py-1.5 text-xs text-faint">
        <File className="size-4 shrink-0" />
        <span className="truncate">{n.nome || nomeTipo(n.tipo, 1)}</span>
        <span className="shrink-0">· não localizado</span>
      </div>
    );
  }
  if (n.tipo === "imagem" || n.tipo === "figurinha") {
    return (
      <button
        onClick={(e) => {
          e.stopPropagation();
          onAmpliar(n);
        }}
        className="block overflow-hidden rounded-lg border border-border bg-surface-2"
        title={`${n.nome ?? "imagem"} (clique para ampliar)`}
      >
        <img
          src={urlImagemAnexo(n)}
          alt={n.nome ?? "imagem"}
          loading="lazy"
          className={clsx("object-contain", n.tipo === "figurinha" ? "size-28" : "max-h-64 max-w-xs")}
        />
      </button>
    );
  }
  if (n.tipo === "video") return <Video n={n} onAmpliar={onAmpliar} />;
  if (n.tipo === "audio") {
    return <audio src={urlAnexo(n.id)} controls preload="none" onClick={(e) => e.stopPropagation()} className="h-9 max-w-sm" />;
  }
  return (
    <a
      href={urlAnexo(n.id)}
      target="_blank"
      rel="noopener noreferrer"
      onClick={(e) => e.stopPropagation()}
      className="flex max-w-sm items-center gap-2.5 rounded-lg border border-border bg-surface-2 px-3 py-2 text-xs hover:border-border-strong"
      title="Abrir o arquivo (nova aba)"
    >
      <CapaPdf n={n} className="h-20 w-16 shrink-0 rounded border border-border" reserva={<FileText className="size-6 shrink-0 text-accent-2" />} />
      <span className="min-w-0 flex-1">
        <span className="block truncate font-medium text-text">{n.nome || "documento"}</span>
        <span className="text-faint">
          {n.mime && n.mime.includes("/") ? n.mime.split("/")[1].toUpperCase() : "arquivo"} · {tamanho(n.tamanho)}
        </span>
      </span>
      <ExternalLink className="size-3.5 shrink-0 text-faint" />
    </a>
  );
}

export function Anexos({ a, onAmpliar }: { a: AudioItem; onAmpliar: (n: Anexo) => void }) {
  const lista = anexosVisiveis(a);
  if (!lista.length) return null;
  const links = lista.filter((n) => n.tipo === "link");
  // Anexo "outro" sem arquivo nem nome útil (ex.: prévia de link): não há o que mostrar.
  const arquivos = lista.filter((n) => n.tipo !== "link" && !(n.tipo === "outro" && !n.tem_arquivo));
  return (
    <div className="mb-1 space-y-1.5">
      {arquivos.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {arquivos.map((n) => (
            <Arquivo key={n.id} n={n} onAmpliar={onAmpliar} />
          ))}
        </div>
      )}

      {links.map((n) => (
        <LinkAnexo key={n.id} n={n} />
      ))}
    </div>
  );
}

/** Texto extraído dos anexos (OCR, PDF, fala do vídeo, descrição), abaixo da legenda. */
export function TextosAnexos({ a, termos = [] }: { a: AudioItem; termos?: string[] }) {
  const lista = anexosVisiveis(a).filter((n) => n.extracoes?.length);
  if (!lista.length) return null;
  return (
    <div className="mt-1 space-y-1">
      {lista.map((n) => (
        <TextoExtraido key={n.id} n={n} termos={termos} />
      ))}
    </div>
  );
}

/** Imagem ampliada, com navegação entre as imagens da conversa. */
export function Ampliada({ lista, atual, onTrocar, onClose }: { lista: Anexo[]; atual: Anexo; onTrocar: (n: Anexo) => void; onClose: () => void }) {
  // A miniatura de um vídeo não está na lista de imagens: mostra só ela.
  const fotos = lista.some((n) => n.id === atual.id) ? lista : [atual];
  const i = fotos.findIndex((n) => n.id === atual.id);
  const [res, setRes] = useState<[number, number] | null>(null);
  useEffect(() => setRes(null), [atual.id]);
  // Tela cheia: enquanto aberta, Esc e as setas são dela (a gaveta de trás não fecha junto).
  useAtalhos("imagem", {
    "imagem.fechar": onClose,
    "imagem.anterior": i > 0 && (() => onTrocar(fotos[i - 1])),
    "imagem.proximo": i >= 0 && i < fotos.length - 1 && (() => onTrocar(fotos[i + 1])),
  });
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/85 p-6">
      <button className="btn btn-ghost absolute right-4 top-4 p-1.5 text-white" onClick={onClose} aria-label="Fechar">
        <X className="size-5" />
      </button>
      {i > 0 && (
        <button
          className="btn btn-ghost absolute left-4 p-2 text-white"
          onClick={(e) => {
            e.stopPropagation();
            onTrocar(fotos[i - 1]);
          }}
          aria-label="Anterior"
        >
          <ChevronLeft className="size-6" />
        </button>
      )}
      <figure className="flex max-h-full flex-col items-center gap-2" onClick={(e) => e.stopPropagation()}>
        <img
          key={atual.id}
          src={urlImagemAnexo(atual)}
          alt={atual.nome ?? "imagem"}
          onLoad={(e) => setRes([e.currentTarget.naturalWidth, e.currentTarget.naturalHeight])}
          // Imagens pequenas (miniaturas) são ampliadas para ficarem legíveis; a resolução real vai na legenda.
          className={clsx("max-h-[85vh] max-w-[90vw] object-contain", res && res[1] < 300 && "h-[50vh] [image-rendering:pixelated]")}
        />
        <figcaption className="flex items-center gap-3 text-xs text-white/70">
          <span>{atual.nome}</span>
          {res && (
            <span
              className={clsx(res[1] < 300 && "text-warn")}
              title={res[1] < 300 ? "Imagem de baixa resolução (provável miniatura), mostrada ampliada" : undefined}
            >
              {res[0]}×{res[1]} px{res[1] < 300 && " · miniatura ampliada"}
            </span>
          )}
          <span>
            {i + 1} de {fotos.length}
          </span>
          <a href={urlAnexo(atual.id)} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 hover:text-white">
            <Download className="size-3.5" /> abrir original
          </a>
        </figcaption>
      </figure>
      {i < fotos.length - 1 && (
        <button
          className="btn btn-ghost absolute right-4 p-2 text-white"
          onClick={(e) => {
            e.stopPropagation();
            onTrocar(fotos[i + 1]);
          }}
          aria-label="Próxima"
        >
          <ChevronRight className="size-6" />
        </button>
      )}
    </div>
  );
}

// ─── Painel de detalhes (itens que não são áudio) ────────────────────────────

const ESTADO: Record<string, string> = {
  Intact: "íntegro",
  Deleted: "apagado (recuperado)",
  Trash: "na lixeira",
  Unknown: "desconhecido",
};

function Campo({ rotulo, children }: { rotulo: string; children: React.ReactNode }) {
  if (children == null || children === "") return null;
  return (
    <div className="grid grid-cols-[8.5rem_1fr] gap-2 py-1 text-xs">
      <span className="text-faint">{rotulo}</span>
      <span className="min-w-0 break-words">{children}</span>
    </div>
  );
}

interface Origem {
  arquivo?: string;
  tabela?: string;
  offset?: string;
}

/** Leva à Análise com o item destacado e o relacionamento "No mesmo momento" aberto (a Análise é só do PC). */
export function LinkMomento({ a, className }: { a: AudioItem; className?: string }) {
  if (APARELHO === "celular" || !a.ts_local) return null;
  return (
    <Link
      to={`/analise?audio=${a.id}&rel=momento`}
      className={clsx("btn btn-ghost px-2 text-xs text-accent", className)}
      title="Tudo o que aconteceu neste horário em todas as conversas e aparelhos do caso"
    >
      <Clock className="size-3.5" /> O que aconteceu em volta
    </Link>
  );
}

export function ItemDrawer({
  id,
  remetente,
  comLinkConversa,
  embutido,
  onClose,
  onPrev,
  onNext,
}: {
  id: number;
  remetente: (a: AudioItem) => string | null;
  /** Mostra o botão de abrir o item dentro da conversa (fora da página de Conversas). */
  comLinkConversa?: boolean;
  /** Dentro de uma região da página Análise: ocupa a região toda, sem a borda e a largura fixa da gaveta. */
  embutido?: boolean;
  onClose: () => void;
  onPrev?: () => void;
  onNext?: () => void;
}) {
  const { data: a, isLoading } = useQuery({
    queryKey: ["audio", id],
    queryFn: () => api.get<AudioDetalhe>(`/audios/${id}`),
  });
  const [ampliar, setAmpliar] = useState<Anexo | null>(null);
  const { porId } = useFontes();
  const conta = fonteDeConta(a && porId.get(a.fonte_id));
  const origens = (a?.detalhes?.origem as Origem[] | undefined) ?? [];
  const imagens = (a?.anexos ?? []).filter((n) => (n.tipo === "imagem" || n.tipo === "figurinha") && n.tem_arquivo);
  // Mesmos atalhos da gaveta de áudio (lib/atalhos.ts); com a imagem ampliada, as teclas são dela.
  useAtalhos("gaveta", { "gaveta.fechar": onClose, "gaveta.proximo": onNext && (() => onNext()), "gaveta.anterior": onPrev && (() => onPrev()) }, !ampliar);
  const comTecla = useTecla();
  return (
    <aside
      className={embutido ? "flex h-full min-w-0 flex-1 flex-col bg-surface" : "k-gaveta flex w-[26rem] shrink-0 flex-col border-l border-border bg-surface"}
    >
      <div className="flex items-center gap-1 border-b border-border px-4 py-2.5">
        <span className="flex-1 font-semibold">{maiuscula(a?.item_tipo ? nomeTipo(a.item_tipo, 1) : "item")}</span>
        <button className="btn btn-ghost p-1" onClick={onPrev} disabled={!onPrev} title={comTecla("Anterior", "gaveta.anterior")}>
          <ChevronLeft className="size-4" />
        </button>
        <button className="btn btn-ghost p-1" onClick={onNext} disabled={!onNext} title={comTecla("Próximo", "gaveta.proximo")}>
          <ChevronRight className="size-4" />
        </button>
        <button className="btn btn-ghost p-1" onClick={onClose} aria-label="Fechar" title={comTecla("Fechar", "gaveta.fechar")}>
          <X className="size-4" />
        </button>
      </div>
      {isLoading || !a ? (
        <Carregando />
      ) : (
        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
          {a.item_tipo === "ligacao" ? (
            <div className="flex items-center gap-2 text-sm">
              <IconeLigacao l={a.ligacao} /> {descricaoLigacao(a.ligacao)}
            </div>
          ) : (
            <>
              <Anexos a={a} onAmpliar={setAmpliar} />
              {a.texto && <div className="whitespace-pre-wrap text-sm leading-relaxed">{a.texto}</div>}
            </>
          )}
          <div className="flex flex-wrap gap-1.5">
            <Selos a={a} />
          </div>
          <RostosDoItem anexos={a.anexos ?? []} />
          <ProcessarItem a={a} />
          {a.llm && (
            <div className="-mx-4">
              <LlmPainel llm={a.llm} id={a.id} />
            </div>
          )}
          {comLinkConversa && !ehItemDeAcervo(a.app) && (
            <Link to={`/conversas/${a.conversa_id}?audio=${a.id}`} className="btn btn-ghost -mt-2 px-2 text-xs text-accent">
              <ExternalLink className="size-3.5" /> {a.app === "email" ? "Abrir no leitor de e-mails" : "Abrir na conversa"}
            </Link>
          )}
          <LinkAcervo app={a.app} id={a.id} className="btn btn-ghost -mt-2 px-2 text-xs text-accent" />
          {!embutido && <LinkMomento a={a} className="-mt-2" />}
          <div className="divide-y divide-border/50 rounded-lg border border-border px-3 py-1">
            <Campo rotulo="Data e hora (local)">{dataHora(a.ts_local, true)}</Campo>
            <Campo rotulo="Data e hora (UTC)">{a.ts_utc}</Campo>
            <Campo rotulo="Remetente">{remetente(a)}</Campo>
            {a.remetente && <Campo rotulo="Identificador">{<span className="font-mono">{a.remetente}</span>}</Campo>}
            <Campo rotulo="Aplicativo">{a.app ? (APP[a.app] ?? a.app) : null}</Campo>
            <Campo rotulo="Situação">{a.status_msg}</Campo>
            <Campo rotulo={conta ? "Estado na origem" : "Estado no aparelho"}>{a.estado_origem ? (ESTADO[a.estado_origem] ?? a.estado_origem) : null}</Campo>
            <Campo rotulo="ID da mensagem">{a.msg_uid && <span className="font-mono">{a.msg_uid}</span>}</Campo>
            <Campo rotulo="Decodificador">{a.decodificador}</Campo>
            {a.ligacao?.partes?.length ? (
              <Campo rotulo="Partes">
                {a.ligacao.partes.map((p) => (
                  <div key={p.id}>
                    <span className="font-mono">{p.id}</span>
                    {p.nome && <span className="text-muted"> · {p.nome}</span>}
                  </div>
                ))}
              </Campo>
            ) : null}
          </div>
          <BlocoGmail a={a} />
          <BlocoFotos a={a} />
          <BlocoAtividade a={a} />
          <BlocoDrive a={a} />
          <BlocoBackupGoogle a={a} />
          {(a.anexos ?? []).some((n) => n.tipo !== "link") && (
            <div>
              <div className="mb-1 text-[0.6875rem] font-medium uppercase tracking-wider text-faint">Arquivos</div>
              <div className="space-y-2">
                {(a.anexos ?? [])
                  .filter((n) => n.tipo !== "link")
                  .map((n) => (
                    <div key={n.id} className="rounded-lg border border-border px-3 py-2 text-xs">
                      <div className="flex items-center gap-1.5">
                        <ImageIcon className="size-3.5 text-faint" />
                        <span className="truncate font-medium">{n.nome || "sem nome"}</span>
                      </div>
                      <div className="mt-1 text-faint">
                        {n.mime ?? "tipo desconhecido"} · {tamanho(n.tamanho)} ·{" "}
                        {!n.tem_arquivo ? "não localizado" : n.hash_ok === 1 ? "hash confere" : n.hash_ok === 0 ? "hash DIVERGE" : "sem hash no relatório"}
                      </div>
                      {(n.tipo === "imagem" || n.tipo === "documento" || n.tipo === "video") && (n.tem_arquivo || !!n.extracoes?.length) && (
                        <ExtracoesAnexo n={n} audioId={a.id} />
                      )}
                    </div>
                  ))}
              </div>
            </div>
          )}
          {origens.length > 0 && (
            <div>
              <div className="mb-1 text-[0.6875rem] font-medium uppercase tracking-wider text-faint">{conta ? "Arquivo de origem" : "Origem no aparelho"}</div>
              {origens.map((o, i) => (
                <div key={i} className="font-mono text-[0.6875rem] text-muted">
                  {o.arquivo}
                  {o.tabela && ` · tabela ${o.tabela}`}
                  {o.offset && ` · offset ${o.offset}`}
                </div>
              ))}
            </div>
          )}
          <div className="text-[0.6875rem] text-faint">Item #{a.id}. Dados segundo o relatório da extração.</div>
        </div>
      )}
      {ampliar && <Ampliada lista={imagens} atual={ampliar} onTrocar={setAmpliar} onClose={() => setAmpliar(null)} />}
    </aside>
  );
}
