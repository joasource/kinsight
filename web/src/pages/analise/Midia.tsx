import clsx from "clsx";
import { ChevronLeft, ChevronRight, Download, Eye, EyeOff, Info, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { urlAnexo, urlArquivo, urlImagemAnexo } from "@/api/client";
import type { Anexo, AudioItem } from "@/api/types";
import { anexosVisiveis, ehAudio, nomeTipo } from "@/components/ItemConversa";
import Player, { type PlayerHandle } from "@/components/Player";
import VideoAnexo from "@/components/VideoAnexo";
import { Destaque } from "@/components/ui";
import { useAtalhos, useTecla } from "@/lib/atalhos";
import { dataHora, nomeConversa, num } from "@/lib/format";
import { usePreferencia } from "@/lib/preferencias";
import { DocumentoAberto } from "./Documento";
import { InfoMidia } from "./InfoMidia";
import { useRevisaoMidia } from "./RevisaoMidia";
import { remetenteDe } from "./Tabela";

// Mídia aberta da página Análise (duplo clique ou Enter na tabela/galeria): foto, vídeo ou áudio em tela cheia, com
// ← → passando pelas mídias do item e depois pelas dos itens seguintes do resultado, na ordem da tabela. Documento
// (PDF e outros) abre numa aba nova. A proteção (desfoque/cinza) vale aqui também, com "Mostrar este". Informações
// (tecla i) abre ao lado o painel do arquivo e do item, e fica aberto nas próximas mídias. A faixa de baixo revisa o
// item sem sair daqui (RevisaoMidia).

/** Mídia que abre na tela cheia; áudio com ``anexo`` null é o próprio áudio do item (mensagem de voz). */
export type Midia =
  | { tipo: "imagem" | "video"; anexo: Anexo }
  | { tipo: "audio"; anexo: Anexo | null }
  /** Só no modo arquivo (página Arquivos): PDF, DOCX, planilha etc.; ``anexo`` null = o registro está no caso, o arquivo não. */
  | { tipo: "documento"; anexo: Anexo | null };

/** Posição da mídia aberta: o item e qual das mídias dele. */
export type Aberta = { item: number; k: number };

function tipoDoAnexo(n: Anexo): Midia["tipo"] | null {
  const mime = (n.mime ?? "").toLowerCase();
  if (n.tipo === "imagem" || n.tipo === "figurinha" || mime.startsWith("image/")) return "imagem";
  if (n.tipo === "video" || mime.startsWith("video/")) return "video";
  if (n.tipo === "audio" || mime.startsWith("audio/")) return "audio";
  return null;
}

/** Fotos, vídeos e áudios do item que dá para abrir (com arquivo), na ordem dos anexos; o áudio da mensagem de voz vem primeiro. */
export function midiasDoItem(a: AudioItem, arquivo = false): Midia[] {
  if (arquivo) return [arquivoDoItem(a)];
  const r: Midia[] = ehAudio(a) && a.tem_arquivo ? [{ tipo: "audio", anexo: null }] : [];
  for (const n of anexosVisiveis(a)) {
    if (!n.tem_arquivo || n.tipo === "link") continue;
    const tipo = tipoDoAnexo(n);
    if (tipo) r.push({ tipo, anexo: n } as Midia);
  }
  return r;
}

/** Modo arquivo: o item É um arquivo (Drive, backup, aparelho), então a mídia é uma só, o primeiro anexo (os seguintes são
 *  versões, imagens embutidas e miniaturas). Imagem, vídeo e áudio abrem como sempre; o resto abre como documento. */
export function arquivoDoItem(a: AudioItem): Midia {
  const lista = (a.anexos ?? []).filter((n) => n.tipo !== "link");
  const n = lista.find((x) => x.tem_arquivo) ?? lista[0] ?? null;
  const tipo = n && n.tem_arquivo ? tipoDoAnexo(n) : null;
  if (n && tipo) return { tipo, anexo: n } as Midia;
  return { tipo: "documento", anexo: n };
}

/** Documento do item para abrir numa aba nova (quando ele não tem foto, vídeo nem áudio). */
export function documentoDoItem(a: AudioItem): Anexo | null {
  return anexosVisiveis(a).find((n) => n.tem_arquivo && n.tipo !== "link" && !tipoDoAnexo(n)) ?? null;
}

/** Mídia vizinha no resultado: a próxima/anterior do mesmo item, senão a primeira/última do próximo/anterior item que tenha. */
export function vizinha(itens: AudioItem[], atual: Aberta, passo: 1 | -1, arquivo = false): Aberta | null {
  const i = itens.findIndex((x) => x.id === atual.item);
  if (i < 0) return null;
  const k = atual.k + passo;
  if (k >= 0 && k < midiasDoItem(itens[i], arquivo).length) return { item: atual.item, k };
  for (let j = i + passo; j >= 0 && j < itens.length; j += passo) {
    const n = midiasDoItem(itens[j], arquivo).length;
    if (n) return { item: itens[j].id, k: passo > 0 ? 0 : n - 1 };
  }
  return null;
}

export function MidiaAberta({
  itens,
  deslocamento = 0,
  aberta,
  total,
  termos,
  nomeFonte,
  temMais,
  onMais,
  onTrocar,
  onClose,
  acoes,
  arquivo = false,
  foraDoFiltro = false,
  info: abrirInfo,
}: {
  itens: AudioItem[];
  /** Posição no resultado do primeiro de ``itens`` (o trecho carregado em volta do item). */
  deslocamento?: number;
  aberta: Aberta;
  total: number;
  termos: string[];
  nomeFonte: (id: number) => string;
  /** Ainda há itens do resultado por carregar. */
  temMais: boolean;
  onMais: () => void;
  onTrocar: (a: Aberta) => void;
  onClose: () => void;
  /** Botões a mais no cabeçalho (a página Fotos põe o marcador e "Abrir na Análise"). */
  acoes?: React.ReactNode;
  /** Modo arquivo: cada item é um arquivo só e o documento abre aqui (página Arquivos), em vez de numa aba nova. */
  arquivo?: boolean;
  /** O item deixou de atender ao filtro depois de aberto (revisado aqui), e continua na tela. */
  foraDoFiltro?: boolean;
  /** Abre já com o painel de Informações, sem mexer na preferência do aparelho (documento das sugestões de rosto). */
  info?: boolean;
}) {
  const comTecla = useTecla();
  const pos = itens.findIndex((x) => x.id === aberta.item);
  const a = pos >= 0 ? itens[pos] : null;
  const midias = a ? midiasDoItem(a, arquivo) : [];
  const m = midias[Math.min(aberta.k, midias.length - 1)];
  const ant = vizinha(itens, aberta, -1, arquivo);
  const prox = vizinha(itens, aberta, 1, arquivo);
  const [revelado, setRevelado] = useState(false);
  const [res, setRes] = useState<[number, number] | null>(null);
  const [dur, setDur] = useState<number | null>(null);
  const [preferido, preferir] = usePreferencia("analise.midia.info");
  const [local, setLocal] = useState(abrirInfo);
  const info = local ?? preferido;
  const setInfo = (v: boolean) => (local === undefined ? preferir(v) : setLocal(v));
  const chave = `${aberta.item}:${aberta.k}`;
  useEffect(() => {
    setRevelado(false);
    setRes(null);
    setDur(null);
  }, [chave]);
  // Perto do fim do que já veio (ou sem próxima mídia no carregado), pede mais itens ao servidor.
  useEffect(() => {
    if (temMais && (!prox || pos >= itens.length - 40)) onMais();
  }, [temMais, prox, pos, itens.length, onMais]);

  const player = useRef<PlayerHandle>(null);
  const caixa = useRef<HTMLDivElement>(null);
  // Duração e resolução do vídeo/áudio para o painel: "loadedmetadata" não sobe, mas passa pela captura na caixa.
  useEffect(() => {
    const el = caixa.current;
    if (!el) return;
    const ler = (e: Event) => {
      const v = e.target as HTMLMediaElement;
      if (Number.isFinite(v.duration)) setDur(v.duration);
      if (v instanceof HTMLVideoElement && v.videoWidth) setRes([v.videoWidth, v.videoHeight]);
    };
    el.addEventListener("loadedmetadata", ler, true);
    return () => el.removeEventListener("loadedmetadata", ler, true);
  }, []);
  const tocar = () => {
    if (player.current) return player.current.alternar();
    const el = caixa.current?.querySelector<HTMLMediaElement>("video, audio");
    if (el) void (el.paused ? el.play().catch(() => undefined) : el.pause());
  };
  // O foco vem para a tela cheia: na Galeria ele ficava por baixo, e ela tomava as setas. Ao fechar, volta para onde estava.
  const tela = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const antes = document.activeElement as HTMLElement | null;
    tela.current?.focus();
    return () => {
      if (antes?.isConnected) antes.focus();
    };
  }, []);
  const revisao = useRevisaoMidia(a);
  // Tela cheia: enquanto aberta, só as teclas dela valem.
  useAtalhos("imagem", {
    ...revisao.acoes,
    "imagem.fechar": onClose,
    "imagem.anterior": ant && (() => onTrocar(ant)),
    "imagem.proximo": prox && (() => onTrocar(prox)),
    "imagem.tocar": m && (m.tipo === "video" || m.tipo === "audio") && tocar,
    "imagem.info": () => setInfo(!info),
  });

  // O item saiu do resultado (filtro mudou por baixo): fecha.
  useEffect(() => {
    if (!a || !m) onClose();
  }, [a, m, onClose]);
  if (!a || !m) return null;

  const semArquivo = m.tipo === "documento" && !m.anexo?.tem_arquivo;
  const url = m.anexo ? urlAnexo(m.anexo.id) : urlArquivo(a.id);
  const urlDaImagem = m.anexo ? urlImagemAnexo(m.anexo) : url; // o HEIC do iPhone/iCloud o navegador não abre: vem a cópia JPEG
  const nome = m.anexo?.nome || nomeTipo(m.tipo, 1);
  return (
    <div
      ref={tela}
      tabIndex={-1}
      className="fixed inset-0 z-50 flex flex-col bg-black/90 text-white outline-none"
      role="dialog"
      aria-label={`Mídia do item ${a.id}`}
    >
      <div className="flex min-w-0 shrink-0 items-center gap-3 px-4 py-2 text-xs text-white/75">
        <span className="font-semibold text-white">Item #{a.id}</span>
        <span className="tabular-nums">{dataHora(a.ts_local)}</span>
        <span className="min-w-0 truncate">
          {nomeConversa(a)} · {remetenteDe(a)}
        </span>
        <span className="ml-auto shrink-0 tabular-nums" title="Posição do item no resultado">
          {foraDoFiltro ? `saiu do filtro · ${num(total)} no resultado` : `${num(deslocamento + pos + 1)} de ${num(total)} itens`}
          {midias.length > 1 && ` · mídia ${aberta.k + 1} de ${midias.length}`}
        </span>
        {acoes}
        <button
          className={clsx("btn btn-ghost px-2 py-0.5 text-xs text-white", revelado && "text-accent")}
          onClick={() => setRevelado(!revelado)}
          title={revelado ? "Voltar a proteger (desfoque/cinza, se ligados)" : "Mostrar esta mídia sem desfoque/cinza"}
        >
          {revelado ? <EyeOff className="size-3.5" /> : <Eye className="size-3.5" />} {revelado ? "Proteger" : "Mostrar este"}
        </button>
        <button
          className={clsx("btn btn-ghost px-2 py-0.5 text-xs text-white", info && "text-accent")}
          onClick={() => setInfo(!info)}
          title={comTecla(info ? "Fechar o painel de informações" : "Informações do arquivo e do item", "imagem.info")}
          aria-pressed={info}
        >
          <Info className="size-3.5" /> Informações
        </button>
        {!semArquivo && (
          <a
            href={url}
            target="_blank"
            rel="noopener noreferrer"
            className="btn btn-ghost px-2 py-0.5 text-xs text-white"
            title="Abrir o arquivo original numa aba nova"
          >
            <Download className="size-3.5" /> Original
          </a>
        )}
        <button className="btn btn-ghost p-1 text-white" onClick={onClose} title={comTecla("Fechar", "imagem.fechar")} aria-label="Fechar">
          <X className="size-5" />
        </button>
      </div>

      <div className="flex min-h-0 flex-1">
        <div ref={caixa} className={clsx("relative flex min-h-0 min-w-0 flex-1 items-center justify-center px-16 pb-1", revelado && "k-revelar")}>
          <button
            className="btn btn-ghost absolute left-3 p-2 text-white disabled:opacity-20"
            disabled={!ant}
            onClick={() => ant && onTrocar(ant)}
            title={comTecla("Mídia anterior do resultado", "imagem.anterior")}
            aria-label="Anterior"
          >
            <ChevronLeft className="size-7" />
          </button>

          <figure key={chave} className="flex max-h-full min-h-0 max-w-full flex-col items-center gap-2">
            {m.tipo === "imagem" ? (
              <img
                src={urlDaImagem}
                alt={nome}
                onLoad={(e) => setRes([e.currentTarget.naturalWidth, e.currentTarget.naturalHeight])}
                // Imagens pequenas (miniaturas) são ampliadas para ficarem legíveis; a resolução real vai na legenda.
                className={clsx("max-h-[75vh] max-w-full object-contain", res && res[1] < 300 && "h-[50vh] [image-rendering:pixelated]")}
              />
            ) : m.tipo === "video" ? (
              <VideoAnexo id={m.anexo.id} autoPlay className="max-h-[75vh] max-w-full" />
            ) : m.tipo === "documento" ? (
              <DocumentoAberto a={a} anexo={m.anexo} termos={termos} />
            ) : (
              <div className="w-[min(44rem,90vw)] text-text">
                {m.anexo ? <audio src={url} controls autoPlay className="w-full" /> : <Player ref={player} id={a.id} autoPlay />}
                {!m.anexo && a.transcricao && (
                  <div className="mt-3 max-h-[50vh] overflow-y-auto rounded-lg bg-surface p-3 text-sm leading-relaxed">
                    <Destaque texto={a.transcricao} termos={termos} />
                  </div>
                )}
              </div>
            )}
            <figcaption className="flex items-center gap-3 text-xs text-white/70">
              <span className="max-w-[40rem] truncate">{nome}</span>
              {res && (
                <span
                  className={clsx(res[1] < 300 && "text-warn")}
                  title={res[1] < 300 ? "Imagem de baixa resolução (provável miniatura), mostrada ampliada" : undefined}
                >
                  {res[0]}×{res[1]} px{res[1] < 300 && " · miniatura ampliada"}
                </span>
              )}
              {(m.tipo === "video" || m.tipo === "audio") && <span className="text-white/50">{comTecla("tocar/pausar", "imagem.tocar")}</span>}
            </figcaption>
          </figure>

          <button
            className="btn btn-ghost absolute right-3 p-2 text-white disabled:opacity-20"
            disabled={!prox}
            onClick={() => prox && onTrocar(prox)}
            title={comTecla(temMais && !prox ? "Carregando mais itens…" : "Próxima mídia do resultado", "imagem.proximo")}
            aria-label="Próxima"
          >
            <ChevronRight className="size-7" />
          </button>
        </div>
        {info && <InfoMidia a={a} m={m} res={res} dur={dur} termos={termos} nomeFonte={nomeFonte} onClose={() => setInfo(false)} />}
      </div>
      {revisao.barra}
    </div>
  );
}
