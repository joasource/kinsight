// Página Análise (pages/Analise.tsx): mesa de trabalho inspirada no IPED, montada com o dockview. Cada aba é um
// painel que o analista arrasta para outro grupo, divide, solta numa janela flutuante, minimiza ou maximiza. O arranjo
// fica por aparelho em analise.layout; a disposição padrão (horizontal: visualizador embaixo à direita; vertical:
// visualizador numa coluna inteira à direita, como no modo triagem do IPED) é a de partida e a de "Restaurar".

export const DISPOSICOES = ["horizontal", "vertical"] as const;
export type Disposicao = (typeof DISPOSICOES)[number];

/** Painéis da mesa, por grupo da disposição padrão (o primeiro de cada grupo começa à vista). */
export const GRUPOS_PADRAO = {
  esqA: ["tipos", "fontes", "ia"],
  esqB: ["minha", "filtros"],
  vis: ["tabela", "galeria", "linha", "rotina"],
  rel: [
    "rel.contexto",
    "rel.momento",
    "rel.ocorrencias",
    "rel.duplicatas",
    "rel.anexos",
    "rel.respostas",
    "rel.fontes",
    "rel.identificadores",
    "rel.parecidos",
  ],
  ver: ["ver.previa", "ver.texto", "ver.metadados", "ver.ia"],
} as const;
export const PAINEIS: readonly string[] = Object.values(GRUPOS_PADRAO).flat();

/** Minutos para cada lado no relacionamento "No mesmo momento". */
export const MINUTOS_MOMENTO = [5, 15, 30, 60] as const;

/** Distância até o item de partida: "−40 s", "+3 min", "+1 h 05". */
export function distancia(segundos: number): string {
  if (segundos === 0) return "0";
  const s = Math.abs(segundos);
  const sinal = segundos < 0 ? "−" : "+";
  if (s < 60) return `${sinal}${s} s`;
  const min = Math.round(s / 60);
  if (min < 60) return `${sinal}${min} min`;
  return `${sinal}${Math.floor(min / 60)} h ${String(min % 60).padStart(2, "0")}`;
}

/** Painéis que faltam num arranjo guardado, cada um com um vizinho da disposição padrão que está nele (para entrar
 * no mesmo grupo), ou sem vizinho se o grupo inteiro falta. */
export function paineisNovos(presentes: readonly string[], grupos: Record<string, readonly string[]> = GRUPOS_PADRAO): { id: string; vizinho?: string }[] {
  return Object.values(grupos).flatMap((g: readonly string[]) =>
    g.filter((id) => !presentes.includes(id)).map((id) => ({ id, vizinho: g.find((x) => presentes.includes(x)) })),
  );
}

/** Proporções da disposição padrão: largura da esquerda, altura do grupo de cima da esquerda e, no centro, altura
 * das visões e largura dos relacionamentos (horizontal) ou do visualizador (vertical), em fração do espaço. */
export const PROPORCOES = { esq: 0.17, esqA: 0.55, vis: 0.55, rel: 0.4, visV: 0.68, verV: 0.38 };

// O servidor guarda listas de textos curtos: o arranjo vai em pedaços, sem o que a página refaz sozinha.
const PEDACO = 1800;
const PARTES_MAX = 20;

type Arranjo = { panels: Record<string, Record<string, unknown>> } & Record<string, unknown>;

/** Arranjo do dockview (toJSON) → lista para analise.layout; vazia se não couber. */
export function guardarArranjo(arranjo: object): string[] {
  const a = arranjo as Arranjo;
  const panels = Object.fromEntries(Object.keys(a.panels ?? {}).map((id) => [id, { id }]));
  const txt = JSON.stringify({ ...a, panels });
  const partes: string[] = [];
  for (let i = 0; i < txt.length; i += PEDACO) partes.push(txt.slice(i, i + PEDACO));
  return partes.length <= PARTES_MAX ? partes : [];
}

/** analise.layout → arranjo para o fromJSON do dockview, ou null se sobrar painel (de outra versão) ou faltarem
 * todos. Painel que falta (novo nesta versão) a página põe depois com ``encaixarNovos``. */
export function lerArranjo(partes: readonly string[], titulo: (id: string) => string, paineis: readonly string[] = PAINEIS): object | null {
  if (!partes.length) return null;
  try {
    const a = JSON.parse(partes.join("")) as Arranjo;
    const ids = Object.keys(a?.panels ?? {});
    if (!ids.length || !ids.every((id) => paineis.includes(id)) || !a.grid) return null;
    const panels = Object.fromEntries(ids.map((id) => [id, { id, contentComponent: "painel", tabComponent: "aba", title: titulo(id) }]));
    return { ...a, panels };
  } catch {
    return null;
  }
}

// ─── Galeria ────────────────────────────────────────────────────────────────

/** Mínimo e máximo de colunas da galeria. */
export const COLUNAS_GALERIA = [2, 20] as const;

export const limitarColunas = (n: number) => Math.min(COLUNAS_GALERIA[1], Math.max(COLUNAS_GALERIA[0], Math.round(n)));

/** Índice depois de uma seta na grade (de ``colunas`` por linha, ``n`` células); fica onde está na borda. */
export function vizinho(idx: number, seta: "esquerda" | "direita" | "acima" | "abaixo", colunas: number, n: number): number {
  if (n === 0) return -1;
  if (idx < 0) return 0;
  const passo = { esquerda: -1, direita: 1, acima: -colunas, abaixo: colunas }[seta];
  const alvo = idx + passo;
  if (alvo < 0) return idx;
  // Na última linha, ↓ vai para a última célula (como no IPED e nos gerenciadores de arquivos).
  if (alvo >= n) return seta === "abaixo" && Math.floor(idx / colunas) < Math.floor((n - 1) / colunas) ? n - 1 : idx;
  return alvo;
}

/** Linha do tempo: tamanho de cada barra (automática: pelo período do resultado) e o que as cores separam. */
export const GRANULARIDADES_LT = ["auto", "hora", "dia", "semana", "mes"] as const;
export type GranularidadeLt = (typeof GRANULARIDADES_LT)[number];
export const SERIES_LT = ["tipo", "fonte"] as const;
export type SerieLt = (typeof SERIES_LT)[number];

// ── Tabela e galeria por janelas esparsas: a lista tem o tamanho do resultado inteiro e as páginas são pedidas pela
// área à vista (ou pela posição do item procurado), não em sequência desde o começo. ──

/** Páginas (de ``tamanho`` linhas) que cobrem as linhas de ``a`` a ``b`` (inclusive, já limitadas ao resultado). */
export function paginasEntre(a: number, b: number, tamanho: number, total: number): number[] {
  const fim = Math.min(b, total - 1);
  const ini = Math.max(0, a);
  if (fim < ini) return [];
  const r: number[] = [];
  for (let p = Math.floor(ini / tamanho); p <= Math.floor(fim / tamanho); p++) r.push(p);
  return r;
}

/** Junta as páginas pedidas agora às de antes e, passando de ``max``, solta as mais longe das pedidas agora (elas
 * voltam a ser esqueleto e são buscadas de novo se a área voltar à vista). Mesma lista se nada mudou. */
export function juntarPaginas(antes: number[], agora: number[], max: number): number[] {
  if (agora.every((p) => antes.includes(p))) return antes;
  const todas = [...new Set([...agora, ...antes])];
  if (todas.length <= max) return todas;
  const centro = (Math.min(...agora) + Math.max(...agora)) / 2;
  const resto = todas.filter((p) => !agora.includes(p)).sort((x, y) => Math.abs(x - centro) - Math.abs(y - centro));
  return [...agora, ...resto.slice(0, Math.max(0, max - agora.length))];
}

/** As linhas com o item recolocado na posição ``i`` que ele tinha: a tela cheia não fecha nem pula quando o item aberto
 * sai do filtro, e o seguinte continua sendo o que veio para o lugar dele. */
export function recolocar<T>(linhas: readonly T[], i: number, item: T): T[] {
  const r = linhas.slice();
  r.splice(Math.min(i, r.length), 0, item);
  return r;
}

/** Trecho carregado sem buracos em volta da linha ``i``: [início, fim) (vazio se ela não está carregada). */
export function blocoCarregado(linhas: readonly unknown[], i: number): [number, number] {
  if (i < 0 || i >= linhas.length || linhas[i] === undefined) return [i, i];
  let ini = i;
  let fim = i + 1;
  while (ini > 0 && linhas[ini - 1] !== undefined) ini--;
  while (fim < linhas.length && linhas[fim] !== undefined) fim++;
  return [ini, fim];
}
