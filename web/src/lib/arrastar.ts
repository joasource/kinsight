import type { PointerEvent as ReactPointerEvent } from "react";

// Arrastar pelo toque (celular, tablet): o arrastar do HTML5 (draggable) só existe com mouse. Ao tocar a alça (⋮⋮),
// segue o dedo e acha o item embaixo dele pelo atributo data-arrastar="grupo:id"; perto da borda, rola a lista.
// Com mouse não faz nada: fica o draggable de sempre.

const BORDA = 60;
const PASSO = 14;

function rolavel(el: HTMLElement | null): HTMLElement | null {
  for (let x = el?.parentElement; x; x = x.parentElement) {
    const s = getComputedStyle(x).overflowY;
    if ((s === "auto" || s === "scroll") && x.scrollHeight > x.clientHeight) return x;
  }
  return null;
}

/** Alvo (o id) sob o ponto, no mesmo grupo; null fora de qualquer item. */
export function alvoEm(x: number, y: number, grupo: string): string | null {
  const el = document.elementFromPoint(x, y)?.closest<HTMLElement>("[data-arrastar]");
  const v = el?.dataset.arrastar ?? "";
  return v.startsWith(`${grupo}:`) ? v.slice(grupo.length + 1) : null;
}

export function arrastarPorToque(
  e: ReactPointerEvent,
  grupo: string,
  { aoMover, aoSoltar }: { aoMover: (sobre: string | null) => void; aoSoltar: (sobre: string | null) => void },
) {
  if (e.pointerType === "mouse") return;
  e.preventDefault();
  const caixa = rolavel(e.currentTarget as HTMLElement);
  let sobre: string | null = null;
  let y = e.clientY;
  let moveu = false;
  const rolar = () => {
    if (!moveu) return;
    const dy = y < BORDA ? -PASSO : y > window.innerHeight - BORDA ? PASSO : 0;
    if (dy) (caixa ?? document.scrollingElement)?.scrollBy(0, dy);
  };
  const rolando = setInterval(rolar, 30);
  const mover = (ev: PointerEvent) => {
    ev.preventDefault();
    y = ev.clientY;
    moveu = true;
    sobre = alvoEm(ev.clientX, ev.clientY, grupo);
    aoMover(sobre);
  };
  const fim = (ev: PointerEvent) => {
    window.removeEventListener("pointermove", mover);
    window.removeEventListener("pointerup", fim);
    window.removeEventListener("pointercancel", fim);
    clearInterval(rolando);
    aoSoltar(ev.type === "pointerup" ? sobre : null);
  };
  window.addEventListener("pointermove", mover, { passive: false });
  window.addEventListener("pointerup", fim);
  window.addEventListener("pointercancel", fim);
}
