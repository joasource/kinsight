// "No mesmo momento" no pacote: o que aconteceu em volta de um item, em todas as conversas e fontes do pacote. A conta é a de
// `kinsight.momento.em_volta` (servidor), refeita aqui porque a janela é escolhida na hora (minutos, horário aproximado) e não dá
// para gravar uma resposta por item. Os dois lados passam pelo mesmo caso de teste (`momento.fixture.json`; tests/test_portatil_cruzamento.py).
// Os dados são o que o exportador grava em `/portatil/momento` (export/portatil/cruzamento.py): colunas em ordem de horário e id.

export interface DadosMomento {
  ep: number[]; // instante (epoch, segundos)
  id: number[];
  conv: (number | null)[];
  fonte: number[];
  f: number[]; // bits: 1 horário da própria mensagem, 2 ligação, 4 apagado, 8 cópia cuja principal também está no pacote
}

export const BIT_HORARIO = 1;
export const BIT_LIGACAO = 2;
export const BIT_APAGADO = 4;
export const BIT_COPIA = 8;

export const PADRAO_MIN = 15;
export const MAXIMO_MIN = 24 * 60;
export const LIMITE = 500;

export interface ResumoMomento {
  itens: number;
  fontes: number;
  conversas: number;
  ligacoes: number;
  apagados: number;
}

export interface Momento {
  /** Instante do item de partida; nulo quando ele não tem horário (ou não está nos dados): sem intervalo. */
  centroTs: number | null;
  centroAproximado: boolean;
  de: number | null;
  ate: number | null;
  /** Índices em `DadosMomento`, em ordem de horário e id. */
  linhas: number[];
  /** Segundos em relação ao centro, na ordem de `linhas`. */
  deltas: number[];
  aproximados: ReadonlySet<number>;
  total: number;
  cortado: boolean;
  resumo: ResumoMomento;
}

const VAZIO: ResumoMomento = { itens: 0, fontes: 0, conversas: 0, ligacoes: 0, apagados: 0 };

/** Primeiro índice com `ep >= alvo` (os dados estão em ordem de horário). */
function primeiroDesde(ep: number[], alvo: number): number {
  let a = 0;
  let b = ep.length;
  while (a < b) {
    const m = (a + b) >> 1;
    if (ep[m] < alvo) a = m + 1;
    else b = m;
  }
  return a;
}

export function emVolta(
  d: DadosMomento,
  indiceDoCentro: number | null,
  antesMin = PADRAO_MIN,
  depoisMin = PADRAO_MIN,
  aproximados = false,
  limite = LIMITE,
): Momento {
  const antes = Math.max(0, Math.min(antesMin, MAXIMO_MIN));
  const depois = Math.max(0, Math.min(depoisMin, MAXIMO_MIN));
  const m: Momento = {
    centroTs: null,
    centroAproximado: false,
    de: null,
    ate: null,
    linhas: [],
    deltas: [],
    aproximados: new Set(),
    total: 0,
    cortado: false,
    resumo: VAZIO,
  };
  if (indiceDoCentro == null) return m;
  const centro = d.ep[indiceDoCentro];
  m.centroTs = centro;
  m.centroAproximado = !(d.f[indiceDoCentro] & BIT_HORARIO);
  m.de = centro - antes * 60;
  m.ate = centro + depois * 60;
  const achados: number[] = [];
  for (let k = primeiroDesde(d.ep, m.de); k < d.ep.length && d.ep[k] <= m.ate; k++) {
    if (k !== indiceDoCentro && (d.f[k] & BIT_COPIA || (!aproximados && !(d.f[k] & BIT_HORARIO)))) continue;
    achados.push(k);
  }
  // O item de partida entra sempre (mesmo cópia ou de horário aproximado), para a lista ter onde se situar.
  if (!achados.includes(indiceDoCentro)) achados.push(indiceDoCentro);
  m.total = achados.length;
  const perto = (k: number) => Math.abs(d.ep[k] - centro);
  let escolhidos = [...achados].sort((a, b) => perto(a) - perto(b) || d.id[a] - d.id[b]).slice(0, Math.max(limite, 1));
  if (!escolhidos.includes(indiceDoCentro)) escolhidos[escolhidos.length - 1] = indiceDoCentro;
  escolhidos = escolhidos.sort((a, b) => d.ep[a] - d.ep[b] || d.id[a] - d.id[b]);
  m.linhas = escolhidos;
  m.deltas = escolhidos.map((k) => d.ep[k] - centro);
  m.aproximados = new Set(escolhidos.filter((k) => !(d.f[k] & BIT_HORARIO)).map((k) => d.id[k]));
  m.cortado = m.total > escolhidos.length;
  m.resumo = {
    itens: escolhidos.length,
    fontes: new Set(escolhidos.map((k) => d.fonte[k])).size,
    conversas: new Set(escolhidos.map((k) => d.conv[k]).filter((c) => c != null)).size,
    ligacoes: escolhidos.filter((k) => d.f[k] & BIT_LIGACAO).length,
    apagados: escolhidos.filter((k) => d.f[k] & BIT_APAGADO).length,
  };
  return m;
}

/** O índice do item nos dados do momento (ou null: sem horário ou fora do pacote). */
export function indiceDoItem(d: DadosMomento, id: number): number | null {
  const k = d.id.indexOf(id);
  return k < 0 ? null : k;
}

/** "2024-03-12 14:02:33" + segundos → o mesmo formato (a conta é feita nos campos, sem fuso: o horário local do pacote já vem pronto). */
export function somarSegundos(local: string, segundos: number): string | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2}):(\d{2})/.exec(local);
  if (!m) return null;
  const t = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +m[6]) + segundos * 1000);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${t.getUTCFullYear()}-${p(t.getUTCMonth() + 1)}-${p(t.getUTCDate())} ${p(t.getUTCHours())}:${p(t.getUTCMinutes())}:${p(t.getUTCSeconds())}`;
}
