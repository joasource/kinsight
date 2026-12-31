// O que as páginas de acervo (Notas, Calendário) fazem igual: o estado na URL, o que as teclas de marcador alcançam e a
// seleção por toque longo. Abrir um item EMPILHA no histórico (o Voltar do navegador volta para a lista); a busca digitada
// e os acertos automáticos substituem.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useAuth } from "@/lib/auth";
import { useEstadoQueReinicia } from "@/lib/reinicia";
import { useTeclasMarcadores } from "@/pages/conversas/marcar";

export function useEstadoNaUrl() {
  const [params, setParams] = useSearchParams();
  const ir = useCallback(
    (novo: Record<string, string | null>, substituir = false) =>
      setParams(
        (p) => {
          const n = new URLSearchParams(p);
          for (const [k, v] of Object.entries(novo)) {
            if (v) n.set(k, v);
            else n.delete(k);
          }
          return n;
        },
        { replace: substituir },
      ),
    [setParams],
  );
  return { params, ir };
}

/** A caixa de busca com atraso: o que se digita vai para ``q`` da URL depois de 300 ms. */
export function useBuscaNaUrl(q: string, ir: (novo: Record<string, string | null>, substituir?: boolean) => void) {
  const [texto, setTexto] = useState(q);
  const enviado = useRef<string | null>(null);
  // "q" que mudou por fora (link, Voltar, limpar os filtros) vai para a caixa; senão o atraso devolvia a busca antiga à
  // URL. O que a própria caixa enviou não mexe nela: quem continua digitando não perde letras.
  useEffect(() => {
    if (enviado.current !== q) setTexto(q);
    enviado.current = null;
  }, [q]);
  useEffect(() => {
    const t = setTimeout(() => {
      if (texto === q) return;
      enviado.current = texto;
      ir({ q: texto || null }, true);
    }, 300);
    return () => clearTimeout(t);
  }, [texto, q, ir]);
  return [texto, setTexto] as const;
}

/** Seleção (toque longo, Ctrl/Cmd+clique) e o alvo das teclas de marcador: os selecionados ou, sem seleção, o item aberto. */
export function useAlvoDeMarcador(item: number | null, reinicia: unknown[], vazio: string) {
  const { podeEditar } = useAuth();
  const [sel, setSel] = useEstadoQueReinicia(JSON.stringify(reinicia), () => new Set<number>());
  const alvo = useMemo(() => (sel.size ? [...sel] : item != null ? [item] : []), [sel, item]);
  useTeclasMarcadores(alvo, podeEditar, vazio);
  const alternar = useCallback(
    (id: number) =>
      setSel((s) => {
        const n = new Set(s);
        if (n.has(id)) n.delete(id);
        else n.add(id);
        return n;
      }),
    [setSel],
  );
  return { podeEditar, sel, setSel, alvo, alternar };
}
