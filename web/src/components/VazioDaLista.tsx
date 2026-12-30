// Lista de itens sem resultado (Explorador e Análise). Com filtro de hash, explica o que a lista vazia quer dizer e, se
// há outros filtros, oferece procurar só pelo hash.
import { AVISO_HASH_VAZIO } from "@/components/IrParaItem";
import { Vazio } from "@/components/ui";
import { CHAVES, type Filtros } from "@/lib/filtros";

/** Não escondem item: ficam ao procurar no caso todo. */
const NEUTRAS: (keyof Filtros)[] = ["sha256", "modo"];

export function VazioDaLista({ titulo, filtros, set }: { titulo: string; filtros: Filtros; set: (p: Partial<Filtros>) => void }) {
  if (!filtros.sha256) return <Vazio titulo={titulo}>Ajuste a busca ou os filtros.</Vazio>;
  const outros = CHAVES.filter((k) => !NEUTRAS.includes(k) && filtros[k]);
  return (
    <Vazio titulo={titulo}>
      {AVISO_HASH_VAZIO}
      {outros.length > 0 && (
        <div className="mt-3">
          <button type="button" className="btn" onClick={() => set(Object.fromEntries(outros.map((k) => [k, undefined])))}>
            Procurar no caso todo
          </button>
        </div>
      )}
    </Vazio>
  );
}
