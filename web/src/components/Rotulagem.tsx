import clsx from "clsx";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, ChevronsUp, Forward, Paperclip, StickyNote, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, urlAnexo, urlImagemAnexo } from "@/api/client";
import VideoAnexo from "@/components/VideoAnexo";
import type { ItemRef, ParaRotular, VizinhosRef } from "@/api/types";
import Player from "@/components/Player";
import { Teclas } from "@/components/Atalhos";
import { Carregando, Erro, useToast } from "@/components/ui";
import { useAtalhos, useTecla } from "@/lib/atalhos";
import { dataHora, dur, nomeConversa } from "@/lib/format";

/** Rótulos da amostra: o mesmo critério do prompt, em uma linha. */
export const ROTULOS = [
  { n: 0, titulo: "Sem relação", ajuda: "assunto pessoal, trivial, ruído" },
  { n: 1, titulo: "Contexto", ajuda: "ajuda a entender relações e rotina" },
  { n: 2, titulo: "Relevante", ajuda: "fato, pessoa, valor ou bem ligado ao objeto" },
  { n: 3, titulo: "Muito relevante", ajuda: "indício direto do que se investiga" },
];
const SEGUNDOS_PADRAO = 17;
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

function Vizinho({ it }: { it: ItemRef }) {
  return (
    <div className="flex gap-2 text-xs leading-relaxed text-muted">
      <span className="shrink-0 font-mono text-faint">{dataHora(it.ts)}</span>
      <span className="min-w-0">
        {it.de && <span className="font-medium text-muted">{it.de}: </span>}
        {it.tipo !== "texto" && <span className="text-faint">[{TIPO[it.tipo] ?? it.tipo}] </span>}
        {it.texto ? <span className="line-clamp-3">{it.texto}</span> : <i className="text-faint">sem texto</i>}
      </span>
    </div>
  );
}

function Conteudo({ it }: { it: ItemRef }) {
  // Pelo tipo do anexo (o MIME costuma vir vazio ou "Image" nas extrações); o MIME só completa.
  const mime = (a: { mime: string | null }) => (a.mime ?? "").toLowerCase();
  const imagens = (it.anexos ?? []).filter((a) => a.tipo === "imagem" || a.tipo === "figurinha" || mime(a).startsWith("image"));
  const videos = (it.anexos ?? []).filter((a) => !imagens.includes(a) && (a.tipo === "video" || mime(a).startsWith("video")));
  const outros = (it.anexos ?? []).filter((a) => !imagens.includes(a) && !videos.includes(a) && a.tipo !== "audio");
  return (
    <div className="space-y-3">
      {it.tipo === "audio" && it.tem_arquivo && <Player id={it.id} />}
      {imagens.map((a) => (
        <a key={a.id} href={urlAnexo(a.id)} target="_blank" rel="noreferrer" title="Abrir a imagem em tamanho real (nova aba)" className="block w-fit">
          <img src={urlImagemAnexo(a)} alt={a.nome ?? "imagem"} className="max-h-[28rem] rounded-lg border border-border object-contain" />
        </a>
      ))}
      {videos.map((a) => (
        <VideoAnexo
          key={a.id}
          id={a.id}
          className="max-h-[28rem] w-full"
          // as teclas 0–3 rotulam: o vídeo não pode segurar o foco do teclado
          onPlay={(e) => e.currentTarget.blur()}
        />
      ))}
      {outros.map((a) => (
        <a key={a.id} href={urlAnexo(a.id)} target="_blank" rel="noreferrer" className="flex items-center gap-1.5 text-xs text-accent hover:underline">
          <Paperclip className="size-3.5" /> {a.nome ?? `anexo ${a.id}`}
        </a>
      ))}
      {it.partes.length > 1 || (it.partes.length === 1 && it.partes[0].rotulo) ? (
        it.partes.map((p, i) => (
          <div key={i}>
            {p.rotulo && <div className="label mb-1">{p.rotulo}</div>}
            <p className="whitespace-pre-wrap text-lg leading-relaxed">{p.texto}</p>
          </div>
        ))
      ) : it.texto ? (
        <p className="whitespace-pre-wrap text-lg leading-relaxed">{it.texto}</p>
      ) : (
        <i className="text-faint">sem texto</i>
      )}
      {it.descricao && (
        <div className="rounded-lg bg-surface-2 px-3 py-2 text-sm text-muted">
          <div className="label mb-1">Descrição automática da imagem (outro modelo)</div>
          {it.descricao}
        </div>
      )}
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
  const [mais, setMais] = useState<{ antes: ItemRef[]; depois: ItemRef[] } | null>(null);
  const tempos = useRef<number[]>([]);
  const inicio = useRef(Date.now());
  const notaRef = useRef<HTMLTextAreaElement>(null);

  const { data, isLoading, error } = useQuery({
    queryKey: ["calibracao-item", amostraId, ordem, versao],
    queryFn: () => api.get<ParaRotular | null>(`/calibracao/amostras/${amostraId}/item`, ordem == null ? {} : { ordem }),
  });

  useEffect(() => {
    setNota(data?.rotulo.nota ?? "");
    setComNota(!!data?.rotulo.nota);
    setMais(null);
    inicio.current = Date.now();
  }, [data?.item.id, data?.rotulo.nota]);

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

  const contexto = useMutation({
    mutationFn: () => api.get<VizinhosRef>(`/calibracao/itens/${data!.item.id}/vizinhos`, { antes: 12, depois: 12 }),
    onSuccess: setMais,
  });

  const rotular = useCallback(
    (relevancia: number | null, incerto = false) => {
      if (!data || !podeEditar || salvar.isPending) return;
      salvar.mutate({ relevancia, incerto });
    },
    [data, podeEditar, salvar],
  );

  // Tela cheia: enquanto aberta, só estes atalhos valem (lib/atalhos.ts).
  useAtalhos("calibracao", {
    ...Object.fromEntries([0, 1, 2, 3].map((n) => [`calibracao.${n}`, () => rotular(n)])),
    "calibracao.incerto": () => rotular(null, true),
    "calibracao.nota": () => {
      setComNota(true);
      setTimeout(() => notaRef.current?.focus(), 0);
    },
    "calibracao.anterior": data && data.ordem > 1 && (() => setOrdem(data.ordem - 1)),
    "calibracao.proximo": data && data.ordem < data.total && (() => setOrdem(data.ordem + 1)),
    "calibracao.sair": onSair,
  });
  const comTecla = useTecla();

  const media = tempos.current.length >= 3 ? tempos.current.reduce((a, b) => a + b, 0) / tempos.current.length : SEGUNDOS_PADRAO;
  const restantes = data ? data.total - data.rotulados : 0;
  const atual = data?.rotulo;

  return (
    <div className="fixed inset-0 z-40 flex flex-col bg-bg">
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

      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto max-w-3xl space-y-4 px-6 py-6">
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
              <div className="text-sm text-muted">
                {nomeConversa(data.conversa)} · {dataHora(data.item.ts)}
                {data.item.de && (
                  <>
                    {" "}
                    · enviado por <span className="text-text">{data.item.de}</span>
                  </>
                )}
                {data.item.encaminhada && <span className="text-warn"> · encaminhado</span>}
                {data.item.duracao ? <> · {dur(data.item.duracao)}</> : null}
                {data.item.duvidosa && <span className="text-warn"> · transcrição duvidosa</span>}
                <span className="chip ml-2">{TIPO[data.item.tipo] ?? data.item.tipo}</span>
              </div>

              <div className="space-y-1.5">
                {(mais?.antes ?? data.antes).map((v) => (
                  <Vizinho key={v.id} it={v} />
                ))}
              </div>
              <div className="card border-accent/40 p-5">
                <Conteudo it={data.item} />
              </div>
              <div className="space-y-1.5">
                {(mais?.depois ?? data.depois).map((v) => (
                  <Vizinho key={v.id} it={v} />
                ))}
              </div>
              {!mais && (
                <button className="btn btn-ghost text-xs" onClick={() => contexto.mutate()} disabled={contexto.isPending}>
                  <ChevronsUp className="size-3.5" /> Mais contexto da conversa
                </button>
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
          <div className="mx-auto max-w-3xl">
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
    </div>
  );
}
