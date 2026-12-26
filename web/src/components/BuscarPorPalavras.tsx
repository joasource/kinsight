import { ApiError } from "@/api/client";
import type { Filtros } from "@/lib/filtros";

/** Saída para quando a busca por significado não responde (Ollama desligado, 503; caso sem índice, 409): com a
 *  Híbrida como modo inicial, o erro não pode deixar a pessoa sem busca nenhuma. */
export default function BuscarPorPalavras({ erro, filtros, set }: { erro: unknown; filtros: Filtros; set: (p: Partial<Filtros>) => void }) {
  const falhou = erro instanceof ApiError && (erro.status === 503 || erro.status === 409);
  if (!falhou || !filtros.modo || filtros.modo === "exata") return null;
  return (
    <div className="mt-3 flex justify-center">
      <button type="button" className="btn" onClick={() => set({ modo: "exata" })}>
        Buscar só por palavras
      </button>
    </div>
  );
}
