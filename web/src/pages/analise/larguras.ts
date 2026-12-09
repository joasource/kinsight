// Larguras das colunas da tabela da Análise que o analista ajustou arrastando o cabeçalho, em px, gravadas como
// "id=N" (preferência analise.tabela.larguras). Coluna sem ajuste segue a largura do código (fixa ou minmax).

export const LARGURA_MIN = 40;
export const LARGURA_MAX = 2000;

export type Larguras = Record<string, number>;

export const limitar = (px: number) => Math.round(Math.min(LARGURA_MAX, Math.max(LARGURA_MIN, px)));

export function lerLarguras(lista: readonly string[]): Larguras {
  const mapa: Larguras = {};
  for (const par of lista) {
    const [id, n] = par.split("=");
    if (id && Number(n) > 0) mapa[id] = limitar(Number(n));
  }
  return mapa;
}

export const gravarLarguras = (mapa: Larguras): string[] =>
  Object.keys(mapa)
    .sort()
    .map((id) => `${id}=${mapa[id]}`);

type Coluna = { id: string; largura: string };

/** Menor largura da coluna: o px ajustado, o 1º valor do minmax ou a largura fixa. */
const minimo = (c: Coluna, mapa: Larguras) => (mapa[c.id] ? `${mapa[c.id]}px` : (/^minmax\(([^,]+),/.exec(c.largura)?.[1] ?? c.largura));

/** A grade (igual no cabeçalho e nas linhas) e a largura mínima do conteúdo, a partir da qual rola para o lado. */
export function montarGrade(fixas: string[], colunas: Coluna[], mapa: Larguras) {
  return {
    grade: [...fixas, ...colunas.map((c) => (mapa[c.id] ? `${mapa[c.id]}px` : c.largura))].join(" "),
    larguraMinima: `max(68rem, calc(${[...fixas, ...colunas.map((c) => minimo(c, mapa))].join(" + ")}))`,
  };
}
