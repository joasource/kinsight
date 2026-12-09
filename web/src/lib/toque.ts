import { useCallback, useRef } from "react";

const ESPERA_MS = 500;
const TOLERANCIA_PX = 10;

/** Toque longo (celular): chama ``aoSegurar`` se o dedo ficar ~0,5 s parado; rolar a lista ou soltar antes cancela.
 *  Devolve as propriedades para espalhar no elemento. O clique que o navegador gera ao soltar depois do toque longo é
 *  engolido (senão a linha seria selecionada e logo desmarcada) e o menu nativo de segurar não aparece. */
export function useToqueLongo(aoSegurar: () => void) {
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const inicio = useRef<{ x: number; y: number } | null>(null);
  const disparou = useRef(false);
  const cancelar = useCallback(() => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
  }, []);
  return {
    onPointerDown: (e: React.PointerEvent) => {
      if (e.pointerType === "mouse") return;
      disparou.current = false;
      inicio.current = { x: e.clientX, y: e.clientY };
      cancelar();
      timer.current = setTimeout(() => {
        timer.current = null;
        disparou.current = true;
        aoSegurar();
      }, ESPERA_MS);
    },
    onPointerMove: (e: React.PointerEvent) => {
      const i = inicio.current;
      if (timer.current && i && Math.hypot(e.clientX - i.x, e.clientY - i.y) > TOLERANCIA_PX) cancelar();
    },
    onPointerUp: cancelar,
    onPointerCancel: cancelar,
    onPointerLeave: cancelar,
    onContextMenu: (e: React.MouseEvent) => {
      if (disparou.current || timer.current) e.preventDefault();
    },
    onClickCapture: (e: React.MouseEvent) => {
      if (disparou.current) {
        disparou.current = false;
        e.stopPropagation();
      }
    },
  };
}
