import { useState } from "react";
import { urlTextoAnexo } from "@/api/client";
import { useToast } from "@/components/ui";

// Acima disto o texto não é desenhado na página (autos de processo com dezenas de MB travam o navegador): abre à parte.
const MAXIMO_NA_TELA = 1_000_000;

/** Aviso de texto cortado, com o caminho para o texto inteiro. */
export function TextoCortado({ anexoId, tipo, total, aoCarregar }: { anexoId: number; tipo: string; total: number; aoCarregar?: (texto: string) => void }) {
  const [carregando, setCarregando] = useState(false);
  const toast = useToast();
  const url = urlTextoAnexo(anexoId, tipo);
  const carregar = async () => {
    setCarregando(true);
    try {
      const r = await fetch(url);
      if (!r.ok) throw new Error(`erro ${r.status}`);
      aoCarregar?.(await r.text());
    } catch (e) {
      toast(`Não foi possível carregar o texto (${(e as Error).message}).`);
      setCarregando(false);
    }
  };
  return (
    <div className="mt-1 flex flex-wrap items-center gap-x-2 text-[0.6875rem] text-faint" onClick={(ev) => ev.stopPropagation()}>
      <span>Só o começo: o texto inteiro tem {total.toLocaleString("pt-BR")} caracteres.</span>
      {aoCarregar && total <= MAXIMO_NA_TELA ? (
        <button className="underline hover:text-text" disabled={carregando} onClick={carregar}>
          {carregando ? "Carregando…" : "Mostrar texto completo"}
        </button>
      ) : (
        <a className="underline hover:text-text" href={url} target="_blank" rel="noopener">
          Abrir texto completo
        </a>
      )}
    </div>
  );
}
