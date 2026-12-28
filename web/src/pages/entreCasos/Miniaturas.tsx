import clsx from "clsx";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ExternalLink, File, FileText, Image, Video, ZoomIn, ZoomOut } from "lucide-react";
import { urlAnexo, urlImagemAnexo, urlMiniatura, urlVideo } from "@/api/client";
import type { AnexoDaProva } from "@/api/types";
import { Modal } from "@/components/ui";

/** Quantas miniaturas de uma prova aparecem antes do "+N". */
const MAXIMO = 4;

const nomeDe = (a: AnexoDaProva) => a.nome ?? a.tipo;
const ehVideo = (a: AnexoDaProva) => a.tipo === "video" || /\.(mp4|mov|m4v|3gp|webm|mkv|avi)$/i.test(a.nome ?? "");
const ehImagem = (a: AnexoDaProva) => a.tipo === "imagem" || /\.(jpe?g|png|gif|webp|bmp|tiff?|heic|heif)$/i.test(a.nome ?? "");

/** A miniatura de um anexo, no caso dele. Se falhar fica o ícone: cair para o original gravaria auditoria sem ninguém pedir. */
export function Miniatura({ id, caso, tipo, className }: { id: number; caso: string; tipo?: string; className: string }) {
  const src = urlMiniatura(id, caso);
  const [falhou, setFalhou] = useState<string | null>(null);
  const caixa = clsx("flex-none rounded bg-surface-3", className);
  if (falhou === src) {
    const Icone = tipo === "video" ? Video : tipo === "documento" ? FileText : tipo === "imagem" || tipo === "figurinha" ? Image : File;
    return (
      <span className={clsx(caixa, "flex items-center justify-center text-muted")} data-sem-miniatura>
        <Icone className="size-5" aria-hidden />
      </span>
    );
  }
  return <img src={src} alt="" loading="lazy" draggable={false} onError={() => setFalhou(src)} className={clsx(caixa, "object-contain")} />;
}

const PASSO = 25;
const MINIMO = 25;
const MAXIMO_ZOOM = 400;
type Zoom = "largura" | "inteira" | number;

/** A imagem ampliada. Começa na largura da janela, sem passar do tamanho natural: comprovante comprido se lê rolando.
 *  O zoom só muda o tamanho do mesmo <img>, para não pedir (nem registrar na auditoria) o original de novo. */
function ImagemComZoom({ src, alt }: { src: string; alt: string }) {
  const img = useRef<HTMLImageElement>(null);
  const [zoom, setZoom] = useState<Zoom>("largura");
  const [natural, setNatural] = useState(0);
  const [medido, setMedido] = useState<number | null>(null);
  const medir = useCallback(() => {
    const i = img.current;
    if (!i?.naturalWidth) return;
    setNatural(i.naturalWidth);
    if (i.clientWidth) setMedido(Math.round((i.clientWidth / i.naturalWidth) * 100));
  }, []);
  useLayoutEffect(medir, [medir, zoom]);
  useEffect(() => {
    if (typeof ResizeObserver === "undefined" || !img.current) return;
    const o = new ResizeObserver(medir);
    o.observe(img.current);
    return () => o.disconnect();
  }, [medir]);

  const pct = typeof zoom === "number" ? zoom : medido;
  // sobe e desce para o múltiplo seguinte: a partir do ajuste (ex.: 37%) volta à escala redonda
  const aumentar = useCallback(() => setZoom(Math.min(MAXIMO_ZOOM, Math.max(MINIMO, (Math.floor((pct ?? 100) / PASSO) + 1) * PASSO))), [pct]);
  const diminuir = useCallback(() => setZoom(Math.min(MAXIMO_ZOOM, Math.max(MINIMO, (Math.ceil((pct ?? 100) / PASSO) - 1) * PASSO))), [pct]);
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => {
      // com Ctrl ou ⌘ é o zoom do navegador
      if (e.ctrlKey || e.metaKey || e.altKey || !["+", "=", "-"].includes(e.key)) return;
      e.preventDefault();
      e.stopPropagation();
      if (e.key === "-") diminuir();
      else aumentar();
    };
    document.addEventListener("keydown", tecla, true);
    return () => document.removeEventListener("keydown", tecla, true);
  }, [aumentar, diminuir]);

  const escala = typeof zoom === "number" && natural > 0;
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-center gap-1.5 text-xs" role="toolbar" aria-label="Zoom da imagem">
        <button type="button" className="btn p-1.5" aria-label="Diminuir" title="Diminuir (-)" disabled={pct != null && pct <= MINIMO} onClick={diminuir}>
          <ZoomOut className="size-4" />
        </button>
        <span className="w-12 text-center tabular-nums" role="status">
          {pct != null ? `${pct}%` : "—"}
        </span>
        <button type="button" className="btn p-1.5" aria-label="Aumentar" title="Aumentar (+)" disabled={pct != null && pct >= MAXIMO_ZOOM} onClick={aumentar}>
          <ZoomIn className="size-4" />
        </button>
        {(["inteira", "largura"] as const).map((m) => (
          <button
            type="button"
            key={m}
            className={clsx("btn text-xs", zoom === m && "border-accent text-accent")}
            aria-pressed={zoom === m}
            title={m === "inteira" ? "A imagem toda na janela" : "Na largura da janela, sem passar do tamanho original"}
            onClick={() => setZoom(m)}
          >
            {m === "inteira" ? "Inteira" : "Largura"}
          </button>
        ))}
      </div>
      <div className="max-h-[calc(100dvh-13rem)] overflow-auto rounded-lg bg-surface-3" tabIndex={0} role="group" aria-label="Imagem ampliada">
        {/* mx-auto e não flex centralizado, que deixaria o começo da imagem grande fora do alcance da rolagem */}
        <img
          ref={img}
          src={src}
          alt={alt}
          onLoad={medir}
          className={clsx("mx-auto block", zoom === "inteira" && "max-h-[calc(100dvh-13rem)] max-w-full", zoom === "largura" && "max-w-full")}
          style={escala ? { width: (natural * zoom) / 100, maxWidth: "none" } : undefined}
        />
      </div>
    </div>
  );
}

/** A janela com o arquivo: só aqui o original é pedido. Vai para o corpo da página porque pode abrir de dentro de outra janela. */
function Ampliada({ a, caso, titulo, onClose }: { a: AnexoDaProva; caso: string; titulo: string; onClose: () => void }) {
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopPropagation();
      onClose();
    };
    document.addEventListener("keydown", tecla, true);
    return () => document.removeEventListener("keydown", tecla, true);
  }, [onClose]);
  const midia = "mx-auto max-w-full rounded-lg bg-surface-3 object-contain";
  const foto = a.tipo !== "figurinha" && !ehVideo(a) && ehImagem(a);
  return createPortal(
    <Modal titulo={titulo} onClose={onClose} largura={foto ? "max-w-[96vw]" : "max-w-4xl"}>
      {a.tipo === "figurinha" ? (
        // o próprio arquivo, que o navegador anima
        <img src={urlAnexo(a.id, caso)} alt={nomeDe(a)} className={clsx(midia, "max-h-[70dvh] min-h-40")} />
      ) : ehVideo(a) ? (
        <video src={urlVideo(a.id, caso)} controls playsInline preload="metadata" className={clsx(midia, "max-h-[80dvh]")} />
      ) : foto ? (
        <ImagemComZoom src={urlImagemAnexo(a, caso)} alt={nomeDe(a)} />
      ) : (
        <div className="flex flex-col items-center gap-3">
          <Miniatura id={a.id} caso={caso} tipo={a.tipo} className="size-64" />
          <a className="btn text-xs" href={urlAnexo(a.id, caso)} target="_blank" rel="noopener noreferrer">
            <ExternalLink className="size-3.5" /> Abrir o arquivo
          </a>
        </div>
      )}
    </Modal>,
    document.body,
  );
}

/** As miniaturas de uma prova; o clique amplia. */
export function Miniaturas({ anexos, item, caso, nomeDoCaso }: { anexos: AnexoDaProva[]; item: number | null; caso: string; nomeDoCaso: string }) {
  const [aberto, setAberto] = useState<AnexoDaProva | null>(null);
  const [todas, setTodas] = useState(false);
  if (!anexos.length) return null;
  const vistas = todas ? anexos : anexos.slice(0, MAXIMO);
  return (
    <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
      {vistas.map((a) => (
        <button
          type="button"
          key={a.id}
          className="rounded border border-border hover:border-accent"
          aria-label={`Ampliar ${nomeDe(a)}`}
          title={nomeDe(a)}
          onClick={() => setAberto(a)}
        >
          <Miniatura id={a.id} caso={caso} tipo={a.tipo} className="size-36 max-[901px]:size-24" />
        </button>
      ))}
      {anexos.length > vistas.length && (
        <button type="button" className="btn text-xs" aria-label={`Ver mais ${anexos.length - vistas.length} anexos`} onClick={() => setTodas(true)}>
          +{anexos.length - vistas.length}
        </button>
      )}
      {aberto && (
        <Ampliada
          a={aberto}
          caso={caso}
          titulo={[nomeDe(aberto), item != null && `#${item}`, nomeDoCaso].filter(Boolean).join(" · ")}
          onClose={() => setAberto(null)}
        />
      )}
    </div>
  );
}
