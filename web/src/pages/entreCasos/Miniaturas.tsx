import clsx from "clsx";
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { ExternalLink, File, FileText, Image, Video } from "lucide-react";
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
  const midia = "mx-auto max-h-[70dvh] max-w-full rounded-lg bg-surface-3 object-contain";
  return createPortal(
    <Modal titulo={titulo} onClose={onClose} largura="max-w-4xl">
      {a.tipo === "figurinha" ? (
        // o próprio arquivo, que o navegador anima
        <img src={urlAnexo(a.id, caso)} alt={nomeDe(a)} className={clsx(midia, "min-h-40")} />
      ) : ehVideo(a) ? (
        <video src={urlVideo(a.id, caso)} controls playsInline preload="metadata" className={midia} />
      ) : ehImagem(a) ? (
        <img src={urlImagemAnexo(a, caso)} alt={nomeDe(a)} className={midia} />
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
          <Miniatura id={a.id} caso={caso} tipo={a.tipo} className="size-24" />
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
