// Histórico da caixa de busca (preferência "busca.historico", do usuário): as últimas buscas de cada caso, a mais
// nova no fim da lista gravada. Como o do IPED, sem repetir e com Limpar.

export const POR_CASO = 50;
const TOTAL = 200; // o servidor guarda listas de até 200 valores
const MAX_TERMO = 200;

const doCaso = (x: string, caso: string) => x.startsWith(`${caso}|`);

/** Buscas do caso, da mais nova para a mais antiga. */
export function historicoDo(lista: readonly string[], caso: string): string[] {
  return lista
    .filter((x) => doCaso(x, caso))
    .map((x) => x.slice(caso.length + 1))
    .reverse();
}

/** Lista nova com ``termo`` como a busca mais recente do caso; ``null`` se não há o que guardar. */
export function comBusca(lista: readonly string[], caso: string, termo: string): string[] | null {
  const t = termo.replace(/\s+/g, " ").trim().slice(0, MAX_TERMO);
  if (t.length < 2) return null;
  const item = `${caso}|${t}`;
  if (lista[lista.length - 1] === item) return null;
  let nova = [...lista.filter((x) => x !== item), item];
  const doEste = nova.filter((x) => doCaso(x, caso));
  if (doEste.length > POR_CASO) {
    const sai = new Set(doEste.slice(0, doEste.length - POR_CASO));
    nova = nova.filter((x) => !sai.has(x));
  }
  return nova.slice(-TOTAL);
}

export const semHistorico = (lista: readonly string[], caso: string) => lista.filter((x) => !doCaso(x, caso));
