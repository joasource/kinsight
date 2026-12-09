// Gramática única da busca por texto: a mesma do servidor (`src/kinsight/busca.py`, que a descreve por inteiro). As duas leem a mesma
// tabela de casos, `busca.casos.json` (conferida em `busca.test.ts` e `tests/test_busca.py`); mudou a regra, muda a tabela.

/** Sem acento nem caixa (decompõe, tira as marcas, minúscula). */
export const semAcento = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

export interface Termo {
  /** Uma palavra (por começo) ou as da frase (inteiras, em ordem). */
  palavras: string[];
  frase: boolean;
}
/** Uma alternativa do OU: tudo de `mais` e nada de `menos`. */
export interface Grupo {
  mais: Termo[];
  menos: Termo[];
}
export interface Consulta {
  /** Alternativas (OU); vazio = busca vazia. */
  grupos: Grupo[];
  /** O que a busca descartou (palavra de 1 caractere, negação sem termo positivo), para avisar. */
  ignorados: string[];
}

/** Palavras como o índice do pacote as grava (`palavras` em export/portatil/busca.py): de 2 a 40 letras/números, sem "_". */
const PALAVRA = /[\p{L}\p{N}]{2,40}/gu;
const SEGMENTO = /[\p{L}\p{N}]+/gu;

/** Palavras buscáveis do trecho e os pedaços curtos demais (1 caractere). */
function pedacos(bruto: string): { palavras: string[]; curtas: string[] } {
  const palavras: string[] = [];
  const curtas: string[] = [];
  for (const seg of semAcento(bruto).match(SEGMENTO) ?? []) {
    if (Array.from(seg).length < 2) curtas.push(seg);
    else palavras.push(...(seg.match(PALAVRA) ?? []));
  }
  return { palavras, curtas };
}

const ehNao = (solta: string) => solta === solta.toUpperCase() && semAcento(solta) === "nao";

export function analisar(texto: string): Consulta {
  const grupos: Grupo[] = [{ mais: [], menos: [] }];
  const ignorados: string[] = [];
  let negar = false;
  for (const m of texto.matchAll(/(-)?(?:"([^"]*)"|(\S+))/g)) {
    const sinal = m[1] !== undefined;
    const frase = m[2];
    const solta = m[3];
    if (solta !== undefined && !sinal) {
      if (solta.toUpperCase() === "OU") {
        if (negar) ignorados.push("NÃO"); // NÃO sem termo antes do OU
        const g = grupos[grupos.length - 1];
        if (g.mais.length || g.menos.length) grupos.push({ mais: [], menos: [] });
        negar = false;
        continue;
      }
      if (solta.toUpperCase() === "E") continue;
      if (ehNao(solta)) {
        negar = true;
        continue;
      }
    }
    const neg = sinal || negar;
    negar = false;
    const { palavras, curtas } = pedacos(frase ?? solta);
    ignorados.push(...curtas);
    if (!palavras.length) continue;
    const g = grupos[grupos.length - 1];
    // A negação de várias palavras é a frase (não existe "nem uma nem outra" dentro de um termo só).
    if (neg) g.menos.push({ palavras, frase: palavras.length > 1 });
    else if (frase !== undefined && palavras.length > 1) g.mais.push({ palavras, frase: true });
    else g.mais.push(...palavras.map((p) => ({ palavras: [p], frase: false })));
  }
  if (negar) ignorados.push("NÃO"); // NÃO no fim da busca, sem termo depois
  const saida: Grupo[] = [];
  for (const g of grupos) {
    if (g.mais.length) saida.push(g);
    else if (g.menos.length) ignorados.push(...g.menos.map((t) => "-" + t.palavras.join(" ")));
  }
  return { grupos: saida, ignorados };
}

/**
 * Os termos que valem para o destaque: só os positivos da busca, como `analisar` os entende (sem OU, E, NÃO nem `-termo`, sem aspas,
 * pontuação separando palavras). Palavra solta vem sozinha (casa por começo de palavra); frase vem com as palavras separadas por espaço
 * (casa inteira, em ordem). Os termos de alternativas diferentes (OU) entram todos.
 */
export function termosBusca(q: string | null | undefined): string[] {
  if (!q) return [];
  const out: string[] = [];
  for (const g of analisar(q).grupos)
    for (const t of g.mais) {
      const s = t.palavras.join(" ");
      if (!out.includes(s)) out.push(s);
    }
  return out;
}

/**
 * Onde os termos da busca aparecem no texto, em ordem e sem sobreposição: [início, fim) nas posições do texto original. Mesma regra do
 * índice: sem acento nem caixa, a palavra solta casa por começo de palavra (só o pedaço digitado é marcado) e a frase casa palavra por
 * palavra, inteiras, com qualquer pontuação entre elas (marca do começo da primeira ao fim da última).
 */
export function marcasTermos(texto: string, termos: string[]): [number, number][] {
  if (!termos.length || !texto) return [];
  // Texto sem acento com a posição original de cada letra (tirar a marca pode encurtar, minúscula pode alongar).
  let base = "";
  const origem: number[] = [];
  for (let i = 0; i < texto.length;) {
    const c = String.fromCodePoint(texto.codePointAt(i)!);
    const n = semAcento(c);
    for (let k = 0; k < n.length; k++) origem.push(i);
    base += n;
    i += c.length;
  }
  const palavras = [...base.matchAll(SEGMENTO)].map((m) => ({ ini: m.index!, txt: m[0] }));
  const fim = (pos: number) => {
    const o = origem[pos];
    return o + String.fromCodePoint(texto.codePointAt(o)!).length;
  };
  const marcas: [number, number][] = [];
  for (const termo of termos) {
    const alvo = pedacos(termo).palavras;
    if (!alvo.length) continue;
    if (alvo.length === 1) {
      for (const w of palavras) if (w.txt.startsWith(alvo[0])) marcas.push([origem[w.ini], fim(w.ini + alvo[0].length - 1)]);
    } else {
      for (let i = 0; i + alvo.length <= palavras.length; i++) {
        if (alvo.every((a, k) => palavras[i + k].txt === a)) {
          const u = palavras[i + alvo.length - 1];
          marcas.push([origem[palavras[i].ini], fim(u.ini + u.txt.length - 1)]);
        }
      }
    }
  }
  marcas.sort((a, b) => a[0] - b[0] || b[1] - a[1]);
  let corte = 0;
  return marcas.filter(([ini, f]) => (ini < corte ? false : ((corte = f), true)));
}

/**
 * O texto satisfaz a consulta? Alguma alternativa (OU) com todos os termos positivos presentes e nenhum negado. Mesma regra de
 * `marcasTermos`, então o que conta como acerto é exatamente o que fica marcado. Consulta vazia não casa com nada.
 */
export function casaConsulta(texto: string, q: Consulta): boolean {
  if (!texto || !q.grupos.length) return false;
  const tem = (t: Termo) => marcasTermos(texto, [t.palavras.join(" ")]).length > 0;
  return q.grupos.some((g) => g.mais.every(tem) && !g.menos.some(tem));
}
