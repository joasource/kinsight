import clsx from "clsx";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Download, Loader2, Play } from "lucide-react";
import { api, urlAnexo, urlMiniatura, urlVideo } from "@/api/client";
import type { EstadoVideo } from "@/api/types";

/** Vídeo de um anexo. O que o navegador não toca (HEVC do iPhone, MPEG-4 antigo, 10 bits, HDR) toca pela cópia
 *  H.264, feita uma vez quando alguém abre o vídeo (ou antes, pela Central); o original fica para baixar. */
export default function VideoAnexo({
  id,
  className,
  videoId,
  preload = "metadata",
  autoPlay = false,
  onError,
  onPlay,
}: {
  id: number;
  className?: string;
  /** id do elemento <video> (os quadros da IA levam o vídeo ao instante por ele). */
  videoId?: string;
  preload?: "none" | "metadata";
  /** Começa a tocar ao abrir (mídia aberta em tela cheia). */
  autoPlay?: boolean;
  onError?: () => void;
  onPlay?: (e: React.SyntheticEvent<HTMLVideoElement>) => void;
}) {
  const qc = useQueryClient();
  const chave = ["video-anexo", id];
  const { data: st } = useQuery({
    queryKey: chave,
    queryFn: () => api.get<EstadoVideo>(`/anexos/${id}/video`),
    staleTime: Infinity,
    // Enquanto a cópia é feita, confere a cada 2 s.
    refetchInterval: (q) => (q.state.data?.situacao === "preparando" ? 2000 : false),
  });
  const preparar = useMutation({
    mutationFn: () => api.post<EstadoVideo>(`/anexos/${id}/video/preparar`),
    onSuccess: (d) => qc.setQueryData(chave, d),
  });

  const caixa = clsx("rounded-lg border border-border bg-black", className);
  if (!st) return <div className={clsx(caixa, "aspect-video w-72")} />;

  if (st.situacao === "original" || st.situacao === "pronto" || st.situacao === "sem_arquivo") {
    return (
      <video
        id={videoId}
        src={st.situacao === "pronto" ? urlVideo(id) : urlAnexo(id)}
        controls
        preload={preload}
        playsInline
        // A cópia acabou de ficar pronta a pedido: já começa a tocar.
        autoPlay={autoPlay || preparar.isSuccess}
        onError={onError}
        onPlay={onPlay}
        onClick={(e) => e.stopPropagation()}
        className={caixa}
        title={st.situacao === "pronto" ? `Cópia H.264 para o navegador (original: ${st.codec ?? "?"}${st.detalhe ? ` · ${st.detalhe}` : ""})` : undefined}
      />
    );
  }

  // Precisa da cópia: a miniatura no lugar, com o botão (ou o andamento).
  const preparando = st.situacao === "preparando" || preparar.isPending;
  const falhou = st.situacao === "falhou" && !preparando;
  return (
    <div className={clsx(caixa, "relative flex min-h-40 w-72 items-center justify-center overflow-hidden")} onClick={(e) => e.stopPropagation()}>
      <img
        src={urlMiniatura(id)}
        alt=""
        className="absolute inset-0 size-full object-contain opacity-25"
        onError={(e) => (e.currentTarget.style.display = "none")}
      />
      <div className="relative m-2 flex flex-col items-center gap-2 rounded-lg bg-black/60 p-3 text-center text-xs text-white">
        {preparando ? (
          <>
            <Loader2 className="size-6 animate-spin" />
            <span>
              Preparando o vídeo para o navegador…
              <br />
              <span className="text-white/70">pode levar alguns segundos</span>
            </span>
          </>
        ) : (
          <>
            {falhou && (
              <span className="flex items-center gap-1 text-warn" title={st.detalhe ?? undefined}>
                <AlertTriangle className="size-3.5" /> Não deu para preparar o vídeo
              </span>
            )}
            <button
              className="btn btn-primary"
              onClick={() => preparar.mutate()}
              title={`O navegador não toca este vídeo (${st.detalhe ?? st.codec ?? "formato"}); o kinsight faz uma cópia H.264 para assistir. O original não muda.`}
            >
              <Play className="size-3.5" /> {falhou ? "Tentar de novo" : "Assistir"}
            </button>
            <span className="text-white/70">{st.detalhe ?? st.codec} · o navegador não toca o original</span>
          </>
        )}
        <a href={urlAnexo(id)} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-white/70 hover:text-white">
          <Download className="size-3" /> baixar o original
        </a>
      </div>
    </div>
  );
}
