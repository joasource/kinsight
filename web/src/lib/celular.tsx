import { ChevronLeft } from "lucide-react";
import { useState, useSyncExternalStore } from "react";

// Celular (até 900 px, regras em index.css). Telas de lista + detalhe ("k-md"): no celular aparece uma coisa de
// cada vez — a lista, ou o detalhe com o botão de voltar. No computador as duas continuam lado a lado e nada
// disto aparece.

/** Para telas que escolhem o primeiro item sozinhas: no celular, só vai ao detalhe quando a pessoa toca num item. */
export function useDetalheCelular() {
  const [detalhe, setDetalhe] = useState(false);
  return { detalhe, abrir: () => setDetalhe(true), voltar: () => setDetalhe(false) };
}

/** Botão "‹ Lista" que só existe no celular. */
export function VoltarCelular({ rotulo, onClick }: { rotulo: string; onClick: () => void }) {
  return (
    <button className="k-voltar hidden items-center gap-0.5 text-sm font-medium text-accent" onClick={onClick}>
      <ChevronLeft className="size-5" /> {rotulo}
    </button>
  );
}

const MEDIA_PC = "(min-width: 901px)";
/** Largura de computador (a mesma de index.css). Sem ``matchMedia`` (testes em jsdom) vale o PC. */
export function usePC(): boolean {
  return useSyncExternalStore(
    (f) => {
      const m = window.matchMedia?.(MEDIA_PC);
      m?.addEventListener("change", f);
      return () => m?.removeEventListener("change", f);
    },
    () => window.matchMedia?.(MEDIA_PC).matches ?? true,
  );
}
