import { useVirtualizer } from "@tanstack/react-virtual";
import { type ReactNode, useRef } from "react";

/** Lista virtualizada de linhas de altura variável (dezenas de milhares de ligações ou centenas de milhares de itens não cabem montados de uma vez). */
export default function ListaVirtual<T>({
  itens,
  chave,
  linha,
  altura = 56,
  className = "card max-h-[70vh] min-h-[16rem] overflow-y-auto",
}: {
  itens: ArrayLike<T>;
  chave: (x: T) => string | number;
  linha: (x: T) => ReactNode;
  altura?: number;
  className?: string;
}) {
  const caixa = useRef<HTMLDivElement>(null);
  const virt = useVirtualizer({ count: itens.length, getScrollElement: () => caixa.current, estimateSize: () => altura, overscan: 12 });
  return (
    <div ref={caixa} className={className} data-testid="lista-virtual">
      <div style={{ height: virt.getTotalSize(), position: "relative" }}>
        {virt.getVirtualItems().map((v) => (
          <div
            key={chave(itens[v.index])}
            data-index={v.index}
            ref={virt.measureElement}
            className="absolute inset-x-0 border-b border-border"
            style={{ transform: `translateY(${v.start}px)` }}
          >
            {linha(itens[v.index])}
          </div>
        ))}
      </div>
    </div>
  );
}
