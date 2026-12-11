import { ChevronRight } from "lucide-react";
import type { RaizArquivos } from "@/api/types";

/** Trilha de navegação: a raiz e cada pasta do caminho; clicar leva à pasta. */
export default function Trilha({ raiz, caminho, onIr }: { raiz: RaizArquivos | undefined; caminho: string; onIr: (caminho: string) => void }) {
  const partes = caminho ? caminho.split("/") : [];
  return (
    <nav aria-label="Caminho" className="flex min-w-0 flex-wrap items-center gap-0.5 text-sm" data-testid="arquivos-trilha">
      <button className="rounded px-1.5 py-0.5 font-medium hover:bg-surface-3" onClick={() => onIr("")}>
        {raiz?.rotulo ?? "Arquivos"}
      </button>
      {partes.map((p, i) => (
        <span key={i} className="flex items-center gap-0.5">
          <ChevronRight className="size-3.5 text-faint" />
          <button className="rounded px-1.5 py-0.5 hover:bg-surface-3" onClick={() => onIr(partes.slice(0, i + 1).join("/"))}>
            {p}
          </button>
        </span>
      ))}
    </nav>
  );
}
