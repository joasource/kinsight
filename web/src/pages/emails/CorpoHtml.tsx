import { useEffect, useRef, useState } from "react";
import type { OriginalEmail } from "@/api/types";
import { num } from "@/lib/format";

/**
 * O corpo HTML do e-mail, já higienizado pelo servidor (sem script, sem imagem remota, `cid:` como `data:`).
 * O quadro tem `sandbox="allow-same-origin"` e nenhum `allow-scripts`: script continua impossível (sandbox, CSP
 * `default-src 'none'` do documento e lista de permissões), e a origem só serve para a página medir a altura do e-mail
 * (rolagem única, como no Gmail) e repassar as teclas de dentro do quadro (marcadores, ↑/↓, Esc).
 */
export default function CorpoHtml({ o }: { o: OriginalEmail }) {
  const quadro = useRef<HTMLIFrameElement>(null);
  const observador = useRef<ResizeObserver | null>(null);
  const [altura, setAltura] = useState(120);

  useEffect(() => () => observador.current?.disconnect(), []);

  const aoCarregar = () => {
    const doc = quadro.current?.contentDocument;
    if (!doc) return;
    const medir = () => setAltura(Math.max(60, Math.ceil(doc.documentElement.scrollHeight)));
    medir();
    observador.current?.disconnect();
    if (typeof ResizeObserver !== "undefined") {
      observador.current = new ResizeObserver(medir);
      observador.current.observe(doc.body);
    }
    doc.addEventListener("keydown", (e) => {
      const repasse = new KeyboardEvent("keydown", {
        key: e.key,
        code: e.code,
        shiftKey: e.shiftKey,
        ctrlKey: e.ctrlKey,
        altKey: e.altKey,
        metaKey: e.metaKey,
        repeat: e.repeat,
        bubbles: true,
        cancelable: true,
      });
      window.dispatchEvent(repasse);
      if (repasse.defaultPrevented) e.preventDefault();
    });
  };

  return (
    <div className="space-y-1.5">
      {(o.imagens_bloqueadas > 0 || o.imagens_embutidas > 0) && (
        <div className="text-xs text-muted">
          {o.imagens_bloqueadas > 0 && <>Imagens remotas bloqueadas: {num(o.imagens_bloqueadas)}</>}
          {o.imagens_bloqueadas > 0 && o.imagens_embutidas > 0 && " · "}
          {o.imagens_embutidas > 0 && <>imagens do próprio e-mail: {num(o.imagens_embutidas)}</>}. Links não abrem; o endereço aparece ao pousar o mouse.
        </div>
      )}
      <iframe
        ref={quadro}
        title="E-mail em HTML"
        sandbox="allow-same-origin"
        referrerPolicy="no-referrer"
        srcDoc={o.html ?? ""}
        onLoad={aoCarregar}
        style={{ height: altura }}
        className="block w-full rounded-lg border border-border bg-white"
      />
    </div>
  );
}
