import { useEffect, useLayoutEffect, useRef, useState } from "react";

/** Quantos itens a janela ganha de cada vez (e quantos mostra ao abrir). */
const LOTE = 150;

/**
 * Janela de itens desenhados numa lista longa (conversa, coleção): desenhar milhares de mensagens de uma vez
 * trava a página por segundos. Abre com um lote (no começo ou em volta do item ``alvo``) e cresce quando a
 * rolagem chega perto da borda; a posição na tela não pula quando entram itens acima.
 *
 * ``lista`` precisa manter a mesma referência enquanto não mudar (useMemo): referência nova = janela nova.
 * Os elementos ``topo`` e ``fundo`` vão antes e depois dos itens, dentro de ``rolagem``.
 */
export function useJanela<T>(lista: T[], alvo: number) {
  const [jan, setJan] = useState({ lista, ini: 0, fim: 0 });
  let { ini, fim } = jan;
  if (jan.lista !== lista) {
    // Lista nova (outra conversa, outro filtro): começa no item escolhido, se houver, ou no começo.
    [ini, fim] = alvo >= 0 ? [Math.max(0, alvo - LOTE / 2), alvo + LOTE / 2] : [0, LOTE];
    setJan({ lista, ini, fim });
  } else if (alvo >= 0 && (alvo < ini || alvo >= fim)) {
    // Item escolhido fora da janela (busca, anterior/próximo): estende se está perto, senão recomeça em volta dele.
    const perto = alvo >= ini - LOTE && alvo < fim + LOTE;
    [ini, fim] = perto ? [Math.min(ini, alvo), Math.max(fim, alvo + 1)] : [Math.max(0, alvo - LOTE / 2), alvo + LOTE / 2];
    setJan({ lista, ini, fim });
  }
  fim = Math.min(fim, lista.length);

  const rolagem = useRef<HTMLDivElement>(null);
  const topo = useRef<HTMLDivElement>(null);
  const fundo = useRef<HTMLDivElement>(null);
  const antes = useRef<{ altura: number; pos: number } | null>(null);

  useEffect(() => {
    const raiz = rolagem.current;
    if (!raiz) return;
    const obs = new IntersectionObserver(
      (es) => {
        for (const e of es) {
          if (!e.isIntersecting) continue;
          if (e.target === fundo.current) setJan((j) => (j.lista === lista ? { ...j, fim: j.fim + LOTE } : j));
          else if (e.target === topo.current) {
            antes.current = { altura: raiz.scrollHeight, pos: raiz.scrollTop };
            setJan((j) => (j.lista === lista ? { ...j, ini: Math.max(0, j.ini - LOTE) } : j));
          }
        }
      },
      { root: raiz, rootMargin: "1200px 0px" },
    );
    if (topo.current) obs.observe(topo.current);
    if (fundo.current) obs.observe(fundo.current);
    return () => obs.disconnect();
  }, [lista, ini, fim]);

  // Itens entraram acima: compensa a altura nova para o que estava na tela continuar no lugar.
  useLayoutEffect(() => {
    const raiz = rolagem.current;
    if (raiz && antes.current) raiz.scrollTop = antes.current.pos + (raiz.scrollHeight - antes.current.altura);
    antes.current = null;
  }, [ini]);

  return { ini, fim, visiveis: lista.slice(ini, fim), rolagem, topo, fundo, haAntes: ini > 0, haDepois: fim < lista.length };
}
