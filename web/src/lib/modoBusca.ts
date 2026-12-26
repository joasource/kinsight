// Em que modo a busca começa (Palavras, Significado ou Híbrida). Ausência de `modo` na URL continua significando
// Palavras: links de outras páginas e filtros salvos antes de haver um padrão não podem mudar de resultado. O modo
// escolhido em Personalizar só entra quando a pessoa começa uma busca nova pela caixa.
import { analisar } from "@/lib/busca";
import type { Filtros } from "@/lib/filtros";
import type { ModoBusca } from "@/lib/preferencias";

/** O modo de uma busca nova: a preferência, só na página que a usa e no caso com a busca por significado preparada. */
export const modoPadrao = (usaPreferencia: boolean, temIndice: boolean | undefined, preferencia: ModoBusca): ModoBusca =>
  usaPreferencia && temIndice ? preferencia : "exata";

/** O botão marcado: o modo da URL; busca sem `modo` é por palavras; caixa sem busca mostra com que modo vai começar. */
export const modoMarcado = (filtros: Filtros, padrao: ModoBusca): ModoBusca => (filtros.modo as ModoBusca) || (filtros.q ? "exata" : padrao);

/** O que gravar quando o texto da caixa vira filtro. Editar uma busca existente mantém o modo dela. */
export function aoBuscar(filtros: Filtros, q: string, padrao: ModoBusca): Partial<Filtros> {
  const nova = !filtros.q && !filtros.modo && !!q.trim();
  return nova && padrao !== "exata" ? { q, modo: padrao } : { q };
}

/** O `modo` a gravar ao clicar num botão. Palavras fica explícito quando o padrão é outro: com a caixa ainda vazia,
 *  a escolha se perderia e a busca começaria no padrão. */
export const modoAoClicar = (clicado: ModoBusca, padrao: ModoBusca): ModoBusca | undefined => (clicado === "exata" && padrao === "exata" ? undefined : clicado);

/** A busca já separa alternativas com OU (dentro de aspas não conta). */
export const temOu = (q: string) => analisar(q).grupos.length > 1;
