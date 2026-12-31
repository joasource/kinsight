import clsx from "clsx";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  ChevronDown,
  ChevronUp,
  ChevronsDown,
  ChevronsUp,
  CornerUpLeft,
  ExternalLink,
  File,
  FileText,
  Forward,
  Link2,
  MessageSquare,
  Mic,
  Pause,
  Play,
  ShieldAlert,
  StickyNote,
  Trash2,
  X,
} from "lucide-react";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { api, urlAnexo, urlArquivo, urlImagemAnexo, urlLeitor } from "@/api/client";
import type { Anexo, ItemRef, ParaRotular, VizinhosRef } from "@/api/types";
import { Teclas } from "@/components/Atalhos";
import { Ampliada, CapaPdf, descricaoLigacao } from "@/components/ItemConversa";
import Player from "@/components/Player";
import { Carregando, Erro, useToast } from "@/components/ui";
import VideoAnexo from "@/components/VideoAnexo";
import { ehItemDeAcervo } from "@/lib/acervos";
import { useAtalhos, useTecla } from "@/lib/atalhos";
import { dataHora, diaExtenso, dur, hora, nomeConversa, tamanho } from "@/lib/format";

/** Rótulos da amostra: o mesmo critério do prompt, em uma linha. */
export const ROTULOS = [
  { n: 0, titulo: "Sem relação", ajuda: "assunto pessoal, trivial, ruído" },
  { n: 1, titulo: "Contexto", ajuda: "ajuda a entender relações e rotina" },
  { n: 2, titulo: "Relevante", ajuda: "fato, pessoa, valor ou bem ligado ao objeto" },
  { n: 3, titulo: "Muito relevante", ajuda: "indício direto do que se investiga" },
];
const SEGUNDOS_PADRAO = 17;
const PASSO_CONTEXTO = 15;
const LIMITE_CONTEXTO = 100;
const LIMITE_TEXTO_VIZINHO = 420;

export const TIPO: Record<string, string> = {
  audio: "áudio",
  texto: "mensagem",
  imagem: "imagem",
  video: "vídeo",
  documento: "documento",
  ligacao: "ligação",
  sistema: "aviso do sistema",
  figurinha: "figurinha",
  outro: "item",
};

type AnexoItem = NonNullable<ItemRef["anexos"]>[number];

/** Adapta o anexo resumido da calibração para o tipo esperado por CapaPdf / Ampliada. */
function paraAnexo(a: AnexoItem): Anexo {
  return {
    id: a.id,
    tipo: a.tipo,
    mime: a.mime ?? null,
    nome: a.nome ?? null,
    tamanho: a.tamanho ?? null,
    url: a.url ?? null,
    hash_ok: null,
    tem_arquivo: a.tem_arquivo ?? true,
  };
}

const ehImagem = (a: AnexoItem) => a.tipo === "imagem" || a.tipo === "figurinha" || (a.mime ?? "").toLowerCase().startsWith("image");
const ehVideo = (a: AnexoItem) => !ehImagem(a) && (a.tipo === "video" || (a.mime ?? "").toLowerCase().startsWith("video"));

/** Botão leve de áudio para vizinhos (compartilha um único HTMLAudioElement em Rotulagem). */
function AudioCompacto({ it, tocando, onToggle }: { it: ItemRef; tocando: boolean; onToggle: () => void }) {
  return (
    <button
      type="button"
      onClick={(e) => {
        e.currentTarget.blur();
        onToggle();
      }}
      className={clsx(
        "flex items-center gap-2 rounded-lg border px-2.5 py-1.5 text-xs transition",
        tocando ? "border-accent bg-accent-soft text-accent" : "border-border bg-surface-2 hover:border-border-strong",
      )}
      title={tocando ? "Pausar áudio" : "Ouvir áudio"}
    >
      {tocando ? <Pause className="size-3.5 shrink-0" /> : <Play className="size-3.5 shrink-0" />}
      <Mic className="size-3.5 shrink-0 opacity-70" />
      <span>{tocando ? "Tocando…" : "Ouvir áudio"}</span>
      {it.duracao != null && <span className="font-mono text-[0.6875rem] opacity-75">{dur(it.duracao)}</span>}
    </button>
  );
}

function MidiasItem({
  it,
  alvo,
  tocando,
  onToggleAudio,
  onAmpliar,
}: {
  it: ItemRef;
  alvo: boolean;
  tocando: boolean;
  onToggleAudio: () => void;
  onAmpliar: (a: Anexo) => void;
}) {
  const anexos = it.anexos ?? [];
  const imagens = anexos.filter(ehImagem);
  const videos = anexos.filter(ehVideo);
  const links = anexos.filter((a) => a.tipo === "link");
  const audiosExtra = anexos.filter((a) => a.tipo === "audio" && it.tipo !== "audio");
  const outros = anexos.filter((a) => !ehImagem(a) && !ehVideo(a) && a.tipo !== "link" && a.tipo !== "audio");

  return (
    <div className="space-y-2">
      {it.tipo === "audio" && it.tem_arquivo && (alvo ? <Player id={it.id} /> : <AudioCompacto it={it} tocando={tocando} onToggle={onToggleAudio} />)}
      {audiosExtra.map((a) =>
        a.tem_arquivo !== false ? (
          <audio key={a.id} src={urlAnexo(a.id)} controls preload="none" onPlay={(e) => e.currentTarget.blur()} className="h-9 max-w-sm" />
        ) : (
          <div key={a.id} className="flex items-center gap-2 rounded-lg border border-dashed border-border px-2.5 py-1.5 text-xs text-faint">
            <File className="size-3.5 shrink-0" />
            <span className="truncate">{a.nome || "áudio"}</span>
            <span className="shrink-0">· não localizado</span>
          </div>
        ),
      )}
      {imagens.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {imagens.map((a) =>
            a.tem_arquivo === false ? (
              <div key={a.id} className="flex items-center gap-2 rounded-lg border border-dashed border-border px-2.5 py-1.5 text-xs text-faint">
                <File className="size-3.5 shrink-0" />
                <span className="truncate">{a.nome || (a.tipo === "figurinha" ? "figurinha" : "imagem")}</span>
                <span className="shrink-0">· não localizada</span>
              </div>
            ) : (
              <button
                key={a.id}
                type="button"
                onClick={(e) => {
                  e.currentTarget.blur();
                  onAmpliar(paraAnexo(a));
                }}
                title={`${a.nome ?? "imagem"} (clique para ampliar)`}
                className="block overflow-hidden rounded-lg border border-border bg-surface-2 transition hover:border-accent/60"
              >
                <img
                  src={urlImagemAnexo(a)}
                  alt={a.nome ?? "imagem"}
                  loading="lazy"
                  className={clsx(
                    "object-contain",
                    a.tipo === "figurinha" ? (alvo ? "size-36" : "size-24") : alvo ? "max-h-[28rem] max-w-full" : "max-h-52 max-w-xs",
                  )}
                />
              </button>
            ),
          )}
        </div>
      )}
      {videos.map((a) =>
        a.tem_arquivo === false ? (
          <div key={a.id} className="flex items-center gap-2 rounded-lg border border-dashed border-border px-2.5 py-1.5 text-xs text-faint">
            <File className="size-3.5 shrink-0" />
            <span className="truncate">{a.nome || "vídeo"}</span>
            <span className="shrink-0">· não localizado</span>
          </div>
        ) : (
          <VideoAnexo
            key={a.id}
            id={a.id}
            preload={alvo ? "metadata" : "none"}
            className={alvo ? "max-h-[28rem] w-full" : "max-h-60 max-w-sm"}
            // as teclas 0–3 rotulam: o vídeo não pode segurar o foco do teclado
            onPlay={(e) => e.currentTarget.blur()}
          />
        ),
      )}
      {outros.map((a) =>
        a.tem_arquivo === false ? (
          <div key={a.id} className="flex items-center gap-2 rounded-lg border border-dashed border-border px-2.5 py-1.5 text-xs text-faint">
            <File className="size-3.5 shrink-0" />
            <span className="truncate">{a.nome || TIPO[a.tipo] || "arquivo"}</span>
            <span className="shrink-0">· não localizado</span>
          </div>
        ) : (
          <a
            key={a.id}
            href={urlAnexo(a.id)}
            target="_blank"
            rel="noopener noreferrer"
            className="flex max-w-sm items-center gap-2.5 rounded-lg border border-border bg-surface-2 px-3 py-2 text-xs hover:border-border-strong"
            title="Abrir o arquivo (nova aba)"
          >
            <CapaPdf
              n={paraAnexo(a)}
              className="h-20 w-16 shrink-0 rounded border border-border"
              reserva={<FileText className="size-6 shrink-0 text-accent-2" />}
            />
            <span className="min-w-0 flex-1">
              <span className="block truncate font-medium text-text">{a.nome || `anexo ${a.id}`}</span>
              <span className="text-faint">
                {a.mime && a.mime.includes("/") ? a.mime.split("/")[1].toUpperCase() : "arquivo"}
                {a.tamanho != null ? ` · ${tamanho(a.tamanho)}` : ""}
              </span>
            </span>
            <ExternalLink className="size-3.5 shrink-0 text-faint" />
          </a>
        ),
      )}
      {links.map((a) => {
        const href = a.url && /^https?:\/\//i.test(a.url) ? a.url : null;
        const rotulo = a.url || a.nome || "link";
        return (
          <div key={a.id} className="flex min-w-0 items-center gap-1.5 text-xs">
            <Link2 className="size-3.5 shrink-0 text-accent-2" />
            {href ? (
              <a href={href} target="_blank" rel="noopener noreferrer nofollow" className="truncate text-accent-2 hover:underline" title={href}>
                {rotulo}
              </a>
            ) : (
              <span className="truncate text-muted">{rotulo}</span>
            )}
          </div>
        );
      })}
    </div>
  );
}

function CitacaoBloco({ it }: { it: ItemRef }) {
  if (!it.citado) return null;
  const c = it.citado;
  return (
    <div className="mb-2 flex items-start gap-1.5 rounded-lg border-l-2 border-accent-2 bg-surface-2/80 px-2.5 py-1.5 text-xs text-muted">
      <CornerUpLeft className="mt-0.5 size-3 shrink-0" />
      <div className="min-w-0">
        {c.de && <span className="font-medium text-text">{c.de} · </span>}
        {c.tipo && c.tipo !== "texto" && <span className="font-medium">[{TIPO[c.tipo] ?? c.tipo}] </span>}
        <span className="line-clamp-2">{c.texto || <i>sem texto</i>}</span>
      </div>
    </div>
  );
}

function TextosItem({ it, alvo }: { it: ItemRef; alvo: boolean }) {
  const [expandido, setExpandido] = useState(alvo);
  useEffect(() => {
    setExpandido(alvo);
  }, [alvo, it.id]);

  const temPartesExtra = it.partes.length > 1 || (it.partes.length === 1 && !!it.partes[0].rotulo);
  const textoPrincipal = it.partes.length > 0 ? it.partes[0] : null;
  const partesRestantes = it.partes.length > 1 ? it.partes.slice(1) : [];
  const textoLongo = !alvo && !temPartesExtra && it.texto.length > LIMITE_TEXTO_VIZINHO;
  const temRecolhivel =
    !alvo && (partesRestantes.length > 0 || !!it.descricao || (it.partes.length === 1 && !!it.partes[0].rotulo && !it.partes[0].rotulo?.includes("legenda")));

  if (alvo) {
    return (
      <div className="space-y-3">
        {temPartesExtra ? (
          it.partes.map((p, i) => (
            <div key={i}>
              {p.rotulo && <div className="label mb-1">{p.rotulo}</div>}
              <p className="whitespace-pre-wrap text-base leading-relaxed sm:text-lg">{p.texto}</p>
            </div>
          ))
        ) : it.texto ? (
          <p className="whitespace-pre-wrap text-base leading-relaxed sm:text-lg">{it.texto}</p>
        ) : (
          <i className="text-sm text-faint">sem texto</i>
        )}
        {it.descricao && (
          <div className="rounded-lg bg-surface-2 px-3 py-2 text-sm text-muted">
            <div className="label mb-1">Descrição automática da imagem (outro modelo)</div>
            <p className="whitespace-pre-wrap leading-relaxed">{it.descricao}</p>
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="space-y-2">
      {textoPrincipal ? (
        <div>
          {textoPrincipal.rotulo && !temRecolhivel && <div className="label mb-0.5 text-[0.625rem]">{textoPrincipal.rotulo}</div>}
          <p className={clsx("whitespace-pre-wrap text-sm leading-relaxed", textoLongo && !expandido && "line-clamp-5")}>{textoPrincipal.texto}</p>
        </div>
      ) : it.texto ? (
        <p className={clsx("whitespace-pre-wrap text-sm leading-relaxed", textoLongo && !expandido && "line-clamp-5")}>{it.texto}</p>
      ) : (
        (it.anexos?.length ?? 0) === 0 && <i className="text-xs text-faint">sem texto</i>
      )}
      {expandido &&
        partesRestantes.map((p, i) => (
          <div key={i} className="rounded-md bg-surface-2/80 px-2.5 py-1.5 text-xs text-muted">
            {p.rotulo && <div className="label mb-0.5 text-[0.625rem]">{p.rotulo}</div>}
            <p className="whitespace-pre-wrap leading-relaxed">{p.texto}</p>
          </div>
        ))}
      {expandido && it.descricao && (
        <div className="rounded-md bg-surface-2/80 px-2.5 py-1.5 text-xs text-muted">
          <div className="label mb-0.5 text-[0.625rem]">Descrição automática da imagem</div>
          <p className="whitespace-pre-wrap leading-relaxed">{it.descricao}</p>
        </div>
      )}
      {(temRecolhivel || textoLongo) && (
        <button
          type="button"
          onClick={(e) => {
            e.currentTarget.blur();
            setExpandido((v) => !v);
          }}
          className="inline-flex items-center gap-1 text-[0.6875rem] font-medium text-accent hover:underline"
        >
          {expandido ? <ChevronUp className="size-3" /> : <ChevronDown className="size-3" />}
          {expandido ? "Recolher" : temRecolhivel ? "Ver texto extraído" : "Ver tudo"}
        </button>
      )}
    </div>
  );
}

function Balao({
  it,
  alvo,
  tocandoAudioId,
  onToggleAudio,
  onAmpliar,
  elRef,
}: {
  it: ItemRef;
  alvo: boolean;
  tocandoAudioId: number | null;
  onToggleAudio: (id: number) => void;
  onAmpliar: (a: Anexo) => void;
  elRef?: React.Ref<HTMLDivElement>;
}) {
  const linha = it.tipo === "ligacao" || it.tipo === "sistema";
  if (linha) {
    return (
      <div ref={elRef} id={`cal-msg-${it.id}`} className="my-2 flex justify-center">
        <div
          className={clsx(
            "flex max-w-2xl flex-wrap items-center justify-center gap-2 rounded-full border px-3.5 py-1.5 text-center text-xs",
            alvo ? "border-accent bg-accent-soft text-text ring-2 ring-accent/35" : "border-border/80 bg-surface-2/70 text-muted",
          )}
        >
          {alvo && <span className="chip border-accent/40 bg-accent/15 py-0 text-[0.625rem] font-semibold text-accent">Item a rotular · #{it.id}</span>}
          {it.tipo === "sistema" && <ShieldAlert className="size-3.5 shrink-0 text-faint" />}
          <span className="min-w-0">{it.tipo === "ligacao" ? descricaoLigacao(it.ligacao) : it.texto || <i>aviso do aplicativo</i>}</span>
          <span className="font-mono text-[0.6875rem] text-faint">{hora(it.ts)}</span>
          {it.apagada && (
            <span className="chip gap-1 border-warn/50 py-0 text-[0.625rem] text-warn">
              <Trash2 className="size-3" /> apagada
            </span>
          )}
        </div>
      </div>
    );
  }

  const enviada = it.de_titular === true;
  return (
    <div ref={elRef} id={`cal-msg-${it.id}`} className={clsx("flex", enviada ? "justify-end" : "justify-start")}>
      <article
        className={clsx(
          "min-w-0 rounded-2xl border px-4 py-3 transition",
          alvo ? "w-full max-w-[92%] border-accent bg-surface ring-2 ring-accent/35 shadow-sm" : "max-w-[85%] sm:max-w-[78%]",
          !alvo && (enviada ? "border-accent/25 bg-accent/[0.06]" : "border-border bg-surface"),
        )}
      >
        <div className="mb-1.5 flex flex-wrap items-center gap-1.5 text-[0.6875rem] text-muted">
          {alvo && <span className="chip border-accent/40 bg-accent/15 py-0 font-semibold text-accent">Item a rotular</span>}
          {it.de && <span className={clsx("font-semibold", enviada ? "text-accent" : "text-text")}>{it.de}</span>}
          {it.tipo !== "texto" && <span className="chip py-0 text-[0.625rem]">{TIPO[it.tipo] ?? it.tipo}</span>}
          {it.duracao ? <span className="font-mono text-faint">{dur(it.duracao)}</span> : null}
          {it.encaminhada && (
            <span className="chip gap-1 py-0 text-[0.625rem] text-muted">
              <Forward className="size-3" /> encaminhada
            </span>
          )}
          {it.apagada && (
            <span className="chip gap-1 border-warn/50 py-0 text-[0.625rem] text-warn">
              <Trash2 className="size-3" /> apagada
            </span>
          )}
          {it.duvidosa && <span className="text-warn">· transcrição duvidosa</span>}
        </div>

        <CitacaoBloco it={it} />

        <div className="space-y-2.5">
          <MidiasItem it={it} alvo={alvo} tocando={tocandoAudioId === it.id} onToggleAudio={() => onToggleAudio(it.id)} onAmpliar={onAmpliar} />
          <TextosItem it={it} alvo={alvo} />
        </div>

        <div className="mt-1.5 flex items-center justify-end gap-2 font-mono text-[0.625rem] text-faint">
          <span>#{it.id}</span>
          <span>{hora(it.ts)}</span>
        </div>
      </article>
    </div>
  );
}

/** Rotulagem às cegas: um item por vez, teclas 0 a 3; a nota da IA nunca aparece aqui. */
export default function Rotulagem({ amostraId, podeEditar, onSair }: { amostraId: number; podeEditar: boolean; onSair: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [ordem, setOrdem] = useState<number | null>(null); // null: próximo pendente
  const [versao, setVersao] = useState(0); // muda a cada rótulo: o próximo item vem sempre do servidor, nunca do cache
  const [nota, setNota] = useState("");
  const [comNota, setComNota] = useState(false);
  const [mais, setMais] = useState<VizinhosRef | null>(null);
  const [ampliar, setAmpliar] = useState<Anexo | null>(null);
  const [tocandoId, setTocandoId] = useState<number | null>(null);
  const tempos = useRef<number[]>([]);
  const inicio = useRef(Date.now());
  const notaRef = useRef<HTMLTextAreaElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const alvoRef = useRef<HTMLDivElement>(null);
  const audioRef = useRef<HTMLAudioElement>(null);
  const ajusteScroll = useRef<number | null>(null);
  const rolouItem = useRef<number | null>(null);
  const itemNaTela = useRef<number | null>(null); // o contexto que chega atrasado não pode cair sobre outro item

  const { data, isLoading, error } = useQuery({
    queryKey: ["calibracao-item", amostraId, ordem, versao],
    queryFn: () => api.get<ParaRotular | null>(`/calibracao/amostras/${amostraId}/item`, ordem == null ? {} : { ordem }),
  });

  useEffect(() => {
    itemNaTela.current = data?.item.id ?? null;
    setNota(data?.rotulo.nota ?? "");
    setComNota(!!data?.rotulo.nota);
    setMais(null);
    setAmpliar(null);
    setTocandoId(null);
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current.removeAttribute("src");
    }
    inicio.current = Date.now();
  }, [data?.item.id, data?.rotulo.nota]);

  // Rola até o item alvo quando ele muda.
  useEffect(() => {
    if (!data || rolouItem.current === data.item.id) return;
    rolouItem.current = data.item.id;
    requestAnimationFrame(() => {
      alvoRef.current?.scrollIntoView({ block: "center" });
    });
  }, [data]);

  const antes = useMemo(() => mais?.antes ?? data?.antes ?? [], [mais?.antes, data?.antes]);
  const depois = useMemo(() => mais?.depois ?? data?.depois ?? [], [mais?.depois, data?.depois]);
  const temMaisAntes = mais?.tem_mais_antes ?? data?.tem_mais_antes ?? false;
  const temMaisDepois = mais?.tem_mais_depois ?? data?.tem_mais_depois ?? false;

  // Preserva a posição de leitura quando mensagens anteriores são inseridas no topo.
  useLayoutEffect(() => {
    const el = scrollRef.current;
    if (ajusteScroll.current != null && el) {
      el.scrollTop += el.scrollHeight - ajusteScroll.current;
      ajusteScroll.current = null;
    }
  }, [antes.length]);

  const fluxo = useMemo(() => (data ? [...antes, data.item, ...depois] : []), [antes, data, depois]);
  const imagensTrecho = useMemo(() => fluxo.flatMap((it) => (it.anexos ?? []).filter((a) => ehImagem(a) && a.tem_arquivo !== false).map(paraAnexo)), [fluxo]);

  const salvar = useMutation({
    mutationFn: (b: { relevancia: number | null; incerto: boolean }) =>
      api.put(`/calibracao/amostras/${amostraId}/itens/${data!.item.id}`, { ...b, nota: nota.trim() || null }),
    onSuccess: () => {
      tempos.current = [...tempos.current.slice(-19), (Date.now() - inicio.current) / 1000];
      qc.invalidateQueries({ queryKey: ["calibracao-amostras"] });
      qc.invalidateQueries({ queryKey: ["calibracao-relatorio", amostraId] });
      setOrdem(null);
      setVersao((v) => v + 1);
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });

  const carregarMais = useMutation({
    mutationFn: async (lado: "antes" | "depois") => {
      const novoAntes = lado === "antes" ? Math.min(LIMITE_CONTEXTO, antes.length + PASSO_CONTEXTO) : antes.length;
      const novoDepois = lado === "depois" ? Math.min(LIMITE_CONTEXTO, depois.length + PASSO_CONTEXTO) : depois.length;
      if (lado === "antes" && scrollRef.current) {
        ajusteScroll.current = scrollRef.current.scrollHeight;
      }
      const id = data!.item.id;
      return { id, vizinhos: await api.get<VizinhosRef>(`/calibracao/itens/${id}/vizinhos`, { antes: novoAntes, depois: novoDepois }) };
    },
    onSuccess: ({ id, vizinhos }) => {
      if (id === itemNaTela.current) setMais(vizinhos);
    },
    onError: (e) => {
      ajusteScroll.current = null;
      toast(e instanceof Error ? e.message : "Erro ao carregar contexto", "erro");
    },
  });

  const toggleAudio = useCallback(
    (id: number) => {
      const el = audioRef.current;
      if (!el) return;
      if (tocandoId === id && !el.paused) {
        el.pause();
        setTocandoId(null);
        return;
      }
      el.src = urlArquivo(id);
      setTocandoId(id);
      el.play().catch(() => {
        setTocandoId(null);
        toast("Não foi possível reproduzir o áudio.", "erro");
      });
    },
    [tocandoId, toast],
  );

  const rotular = useCallback(
    (relevancia: number | null, incerto = false) => {
      if (!data || !podeEditar || salvar.isPending) return;
      salvar.mutate({ relevancia, incerto });
    },
    [data, podeEditar, salvar],
  );

  // Tela cheia: enquanto aberta, só estes atalhos valem; com a imagem ampliada, "imagem" assume o topo da pilha.
  useAtalhos(
    "calibracao",
    {
      ...Object.fromEntries([0, 1, 2, 3].map((n) => [`calibracao.${n}`, () => rotular(n)])),
      "calibracao.incerto": () => rotular(null, true),
      "calibracao.nota": () => {
        setComNota(true);
        setTimeout(() => notaRef.current?.focus(), 0);
      },
      "calibracao.anterior": data && data.ordem > 1 && (() => setOrdem(data.ordem - 1)),
      "calibracao.proximo": data && data.ordem < data.total && (() => setOrdem(data.ordem + 1)),
      "calibracao.sair": onSair,
    },
    !ampliar,
  );
  const comTecla = useTecla();

  const media = tempos.current.length >= 3 ? tempos.current.reduce((a, b) => a + b, 0) / tempos.current.length : SEGUNDOS_PADRAO;
  const restantes = data ? data.total - data.rotulados : 0;
  const atual = data?.rotulo;
  const podeLeitor = data ? data.conversa.app !== "email" && !ehItemDeAcervo(data.conversa.app) : false;

  return (
    <div className="fixed inset-0 z-40 flex flex-col bg-bg">
      <audio ref={audioRef} className="hidden" onEnded={() => setTocandoId(null)} onPause={() => setTocandoId(null)} />

      <div className="flex flex-wrap items-center gap-3 border-b border-border px-6 py-3">
        <div className="font-semibold">Calibração · amostra #{amostraId}</div>
        {data && (
          <>
            <div className="h-1.5 w-48 overflow-hidden rounded-full bg-surface-3">
              <div className="h-full bg-accent transition-all" style={{ width: `${(data.rotulados / data.total) * 100}%` }} />
            </div>
            <div className="text-sm tabular-nums text-muted">
              {data.rotulados} / {data.total} rotulados
              {restantes > 0 && <> · ~{Math.max(1, Math.round((restantes * media) / 60))} min restantes</>}
            </div>
            <div className="text-xs text-faint">item {data.ordem} da ordem sorteada</div>
          </>
        )}
        <button className="btn btn-ghost ml-auto" onClick={onSair} title={`${comTecla("Sair", "calibracao.sair")}: cada rótulo já está salvo`}>
          <X className="size-4" /> Sair
        </button>
      </div>

      <div ref={scrollRef} className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto max-w-4xl space-y-4 px-4 py-5 sm:px-6">
          {isLoading ? (
            <Carregando />
          ) : error ? (
            <Erro erro={error} />
          ) : !data ? (
            <div className="card p-8 text-center">
              <div className="text-lg font-semibold">Amostra concluída</div>
              <p className="mt-1 text-sm text-muted">Todos os itens foram rotulados. O relatório já mostra a concordância com a IA.</p>
              <button className="btn btn-primary mt-4" onClick={onSair}>
                Ver o relatório
              </button>
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center gap-2 rounded-xl border border-border bg-surface px-4 py-2.5 text-sm">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                    <span className="font-semibold text-text">{nomeConversa(data.conversa)}</span>
                    <span className="text-xs text-muted">{dataHora(data.item.ts)}</span>
                    {data.item.de && (
                      <span className="text-xs text-muted">
                        · enviado por <span className="text-text">{data.item.de}</span>
                      </span>
                    )}
                    {data.item.encaminhada && <span className="text-xs text-warn">· encaminhado</span>}
                    {data.item.apagada && <span className="text-xs text-warn">· apagada</span>}
                    {data.item.duracao ? <span className="text-xs text-muted">· {dur(data.item.duracao)}</span> : null}
                    {data.item.duvidosa && <span className="text-xs text-warn">· transcrição duvidosa</span>}
                    <span className="chip py-0 text-[0.6875rem]">{TIPO[data.item.tipo] ?? data.item.tipo}</span>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  <a
                    href={`/conversas/${data.conversa.id}?audio=${data.item.id}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="btn btn-ghost h-8 px-2.5 text-xs"
                    title="Abrir este trecho na página Conversas (nova aba). Atenção: lá a análise da IA aparece."
                  >
                    <MessageSquare className="size-3.5" /> Conversa <ExternalLink className="size-3 opacity-60" />
                  </a>
                  {podeLeitor && (
                    <a
                      href={urlLeitor(data.conversa.id, data.item.id, true)}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="btn btn-ghost h-8 px-2.5 text-xs text-accent"
                      title="Abrir este trecho no Leitor em modo às cegas (nova aba, sem a nota da IA e sem mudar suas preferências)."
                    >
                      <BookOpen className="size-3.5" /> Leitor <ExternalLink className="size-3 opacity-60" />
                    </a>
                  )}
                </div>
              </div>

              {temMaisAntes && antes.length < LIMITE_CONTEXTO && (
                <div className="flex justify-center">
                  <button className="btn btn-ghost text-xs" onClick={() => carregarMais.mutate("antes")} disabled={carregarMais.isPending}>
                    <ChevronsUp className="size-3.5" /> Carregar mensagens anteriores (+{PASSO_CONTEXTO})
                  </button>
                </div>
              )}

              <div className="space-y-2.5">
                {fluxo.map((it, idx) => {
                  const dia = it.ts ? it.ts.slice(0, 10) : null;
                  const diaAnt = idx > 0 && fluxo[idx - 1].ts ? fluxo[idx - 1].ts!.slice(0, 10) : null;
                  const novoDia = dia && dia !== diaAnt;
                  const ehAlvo = it.id === data.item.id;
                  return (
                    <div key={it.id} className="space-y-2.5">
                      {novoDia && (
                        <div className="my-2 flex justify-center">
                          <span className="rounded-full border border-border/70 bg-surface-2 px-3 py-0.5 text-[0.6875rem] font-medium text-muted">
                            {diaExtenso(it.ts!)}
                          </span>
                        </div>
                      )}
                      <Balao
                        it={it}
                        alvo={ehAlvo}
                        tocandoAudioId={tocandoId}
                        onToggleAudio={toggleAudio}
                        onAmpliar={setAmpliar}
                        elRef={ehAlvo ? alvoRef : undefined}
                      />
                    </div>
                  );
                })}
              </div>

              {temMaisDepois && depois.length < LIMITE_CONTEXTO && (
                <div className="flex justify-center">
                  <button className="btn btn-ghost text-xs" onClick={() => carregarMais.mutate("depois")} disabled={carregarMais.isPending}>
                    <ChevronsDown className="size-3.5" /> Carregar mensagens seguintes (+{PASSO_CONTEXTO})
                  </button>
                </div>
              )}

              {comNota && (
                <textarea
                  ref={notaRef}
                  className="input min-h-20 w-full"
                  placeholder="Nota sobre este item (opcional): por que essa nota, dúvida, termo desconhecido… Esc sai da nota."
                  value={nota}
                  onChange={(e) => setNota(e.target.value)}
                  onKeyDown={(e) => e.key === "Escape" && e.currentTarget.blur()}
                  maxLength={2000}
                />
              )}
            </>
          )}
        </div>
      </div>

      {data && (
        <div className="border-t border-border bg-surface px-6 py-4">
          <div className="mx-auto max-w-4xl">
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              {ROTULOS.map((r) => (
                <button
                  key={r.n}
                  disabled={!podeEditar || salvar.isPending}
                  onClick={() => rotular(r.n)}
                  className={clsx("btn flex-col items-start gap-0.5 py-2 text-left", atual?.relevancia === r.n && "ring-2 ring-accent")}
                  style={{ borderColor: `color-mix(in srgb, var(--rel-${r.n}) 45%, transparent)` }}
                >
                  <span className="flex items-center gap-2 font-medium">
                    <Teclas id={`calibracao.${r.n}`} />
                    <span style={{ color: `var(--rel-${r.n})` }}>{r.titulo}</span>
                  </span>
                  <span className="text-[0.6875rem] font-normal text-muted">{r.ajuda}</span>
                </button>
              ))}
            </div>
            <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-muted">
              <button
                className={clsx("btn btn-ghost text-xs", atual?.incerto && "ring-2 ring-warn")}
                disabled={!podeEditar}
                onClick={() => rotular(null, true)}
              >
                <Forward className="size-3.5" /> <Teclas id="calibracao.incerto" /> Não sei / pular
              </button>
              <button
                className="btn btn-ghost text-xs"
                onClick={() => {
                  setComNota(true);
                  setTimeout(() => notaRef.current?.focus(), 0);
                }}
              >
                <StickyNote className="size-3.5" /> <Teclas id="calibracao.nota" /> Nota
              </button>
              <button className="btn btn-ghost text-xs" disabled={data.ordem <= 1} onClick={() => setOrdem(data.ordem - 1)}>
                <ArrowLeft className="size-3.5" /> anterior
              </button>
              <button className="btn btn-ghost text-xs" disabled={data.ordem >= data.total} onClick={() => setOrdem(data.ordem + 1)}>
                próximo <ArrowRight className="size-3.5" />
              </button>
              {salvar.isPending && <span className="text-accent">Salvando…</span>}
              {!podeEditar && <span className="text-warn">Você tem só leitura neste caso: não pode rotular.</span>}
              <span className="ml-auto">Avalie o item pelo que ele diz, à luz do briefing. A nota da IA só aparece no relatório.</span>
            </div>
          </div>
        </div>
      )}

      {ampliar && <Ampliada lista={imagensTrecho} atual={ampliar} onTrocar={setAmpliar} onClose={() => setAmpliar(null)} />}
    </div>
  );
}
