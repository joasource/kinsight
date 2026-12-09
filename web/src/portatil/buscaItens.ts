// Busca comum por item no pacote (Explorador e Análise): o campo de busca enxerga o texto inteiro, a transcrição e o texto das
// mídias, não só a prévia de 120 caracteres. As regras são as da gramática única (`lib/busca.ts`, igual à do servidor): palavras soltas = todas (E),
// por começo de palavra, sem acento nem caixa; `OU` entre termos; "frase entre aspas"; `NÃO termo` ou `-termo`.
//
// O índice vem do exportador (`dados/busca-itens/<hex>.js`, export/portatil/busca.py): palavra → ids dos itens, em diferença,
// em fatias pelas 2 primeiras letras, carregadas só quando alguém busca por elas. Como a carga é assíncrona e o filtro da tabela
// é síncrono, a busca é resolvida ANTES: vira uma máscara de linhas (`Uint8Array`) guardada em `t.mascaras`, que `passa()` lê.

import { type Termo, analisar } from "@/lib/busca";
import { semAcento } from "@/lib/format";
import type { MetaExplorador, TabelaExplorador } from "./listas";

/** Fatia do índice: palavra → ids em diferença (`[primeiro, d1, d2…]`). */
export type Fatia = Record<string, number[]>;

/** Como o navegador chega aos dados: injetado para o teste não depender de `window`. */
export interface Fonte {
  fatia(prefixo: string): Promise<Fatia | null>;
  /** Textos dos itens de uma conversa (só para conferir frase entre aspas). */
  textosDaConversa(conv: number): Promise<Map<number, string>>;
}

/** Palavras como o índice as grava (`palavras` em busca.py: `[^\W_]{2,40}` sobre o texto sem acento, em minúsculas). O `\w` do
 * JavaScript só conhece ASCII, por isso letras e números Unicode; conferido com o Python pela fixture `busca.fixture.json`. */
export function quebrar(texto: string): string[] {
  return semAcento(texto).match(/[\p{L}\p{N}]{2,40}/gu) ?? [];
}

/** Nome da fatia: os dois primeiros caracteres em hexadecimal (`chave_prefixo` em busca.py). */
export const chavePrefixo = (palavra: string): string =>
  Array.from(palavra)
    .slice(0, 2)
    .map((c) => (c.codePointAt(0) as number).toString(16))
    .join("-");

/** Quantos blocos de conversa se aceita ler para conferir uma frase (B1); acima disso ela fica "não conferida". */
export const MAX_BLOCOS_FRASE = 40;
const ITENS_POR_BLOCO = 5000;

export interface Resultado {
  /** Linhas da tabela que casam; null = consulta vazia (não restringe). */
  mascara: Uint8Array | null;
  ignorados: string[];
  /** Há frase que só teve as palavras conferidas (muitos blocos para ler). */
  fraseNaoConferida: boolean;
}

function decodificar(dif: number[]): number[] {
  const ids: number[] = [];
  let a = 0;
  for (let i = 0; i < dif.length; i++) ids.push((a = i === 0 ? dif[0] : a + dif[i]));
  return ids;
}

export class MotorBusca {
  private fatias = new Map<string, Promise<Fatia | null>>();
  private linhaDoId: Map<number, number> | null = null;
  private tabela: TabelaExplorador | null = null;

  constructor(
    private fonte: Fonte,
    private maxBlocos = MAX_BLOCOS_FRASE,
  ) {}

  private fatia(pre: string) {
    let p = this.fatias.get(pre);
    if (!p) this.fatias.set(pre, (p = this.fonte.fatia(pre)));
    return p;
  }

  private linhas(t: TabelaExplorador): Map<number, number> {
    if (this.tabela !== t || !this.linhaDoId) {
      this.tabela = t;
      this.linhaDoId = new Map(t.id.map((id, i) => [id, i]));
    }
    return this.linhaDoId;
  }

  /** Linhas com a palavra por começo de palavra: no texto dos itens, no remetente ou no nome da conversa. */
  private async palavra(w: string, t: TabelaExplorador, meta: MetaExplorador): Promise<Uint8Array> {
    const m = new Uint8Array(t.n);
    const porId = this.linhas(t);
    const fatia = await this.fatia(chavePrefixo(w));
    if (fatia)
      for (const [p, dif] of Object.entries(fatia))
        if (p.startsWith(w))
          for (const id of decodificar(dif)) {
            const i = porId.get(id);
            if (i !== undefined) m[i] = 1;
          }
    const tem = (nome: string) => quebrar(nome).some((p) => p.startsWith(w));
    const rem = new Set(meta.remetentes.flatMap((n, k) => (tem(n) ? [k] : [])));
    const conv = new Set(Object.entries(meta.conversas).flatMap(([k, n]) => (tem(n) ? [Number(k)] : [])));
    if (rem.size || conv.size) for (let i = 0; i < t.n; i++) if (!m[i] && ((t.de[i] != null && rem.has(t.de[i] as number)) || conv.has(t.conv[i]))) m[i] = 1;
    return m;
  }

  /** Frase: as palavras no mesmo item e, se couber, a ordem conferida lendo o texto das conversas candidatas. */
  private async frase(termo: Termo, t: TabelaExplorador, meta: MetaExplorador): Promise<{ m: Uint8Array; conferida: boolean }> {
    const ms = await Promise.all(termo.palavras.map((w) => this.palavra(w, t, meta)));
    const m = new Uint8Array(t.n);
    const porConversa = new Map<number, number[]>();
    for (let i = 0; i < t.n; i++)
      if (ms.every((x) => x[i])) {
        m[i] = 1;
        porConversa.set(t.conv[i], [...(porConversa.get(t.conv[i]) ?? []), i]);
      }
    let blocos = 0;
    const contagem = new Map<number, number>();
    for (let i = 0; i < t.n; i++) if (porConversa.has(t.conv[i])) contagem.set(t.conv[i], (contagem.get(t.conv[i]) ?? 0) + 1);
    for (const n of contagem.values()) blocos += Math.ceil(n / ITENS_POR_BLOCO);
    if (blocos > this.maxBlocos) return { m, conferida: false };
    const alvo = ` ${termo.palavras.join(" ")} `;
    for (const [conv, linhas] of porConversa) {
      const textos = await this.fonte.textosDaConversa(conv);
      for (const i of linhas) {
        const texto = textos.get(t.id[i]);
        // Sem o texto do item (nome do remetente/conversa casou): fica como as palavras no mesmo item.
        if (texto !== undefined && !` ${quebrar(texto).join(" ")} `.includes(alvo)) m[i] = 0;
      }
    }
    return { m, conferida: true };
  }

  async buscar(q: string, t: TabelaExplorador, meta: MetaExplorador): Promise<Resultado> {
    const c = analisar(q);
    if (!c.grupos.length) return { mascara: null, ignorados: c.ignorados, fraseNaoConferida: false };
    const saida = new Uint8Array(t.n);
    let naoConferida = false;
    const mascaraDe = async (termo: Termo): Promise<Uint8Array> => {
      if (!termo.frase) return this.palavra(termo.palavras[0], t, meta);
      const r = await this.frase(termo, t, meta);
      naoConferida ||= !r.conferida;
      return r.m;
    };
    for (const grupo of c.grupos) {
      let g: Uint8Array | null = null;
      for (const termo of grupo.mais) {
        const m = await mascaraDe(termo);
        if (!g) g = m;
        else for (let i = 0; i < t.n; i++) g[i] &= m[i];
      }
      if (!g) continue;
      for (const termo of grupo.menos) {
        const m = await mascaraDe(termo);
        for (let i = 0; i < t.n; i++) if (m[i]) g[i] = 0;
      }
      for (let i = 0; i < t.n; i++) saida[i] |= g[i];
    }
    return { mascara: saida, ignorados: c.ignorados, fraseNaoConferida: naoConferida };
  }
}
