// As transcrições que quem abre o pacote escreveu à mão (editor do leitor, `js/05-transcricao-manual.js`): chave própria
// `kinsight.transcricoes.<pacote_id>` no armazenamento verdadeiro do navegador, arquivo `kinsight-transcricoes-do-pacote` v1, cifrado com a
// chave da sessão (rótulo `transcricoes:<pacote_id>`) em pacote com senha. A Análise só LÊ: o editor é do leitor. Leitura síncrona; a
// decifragem acontece uma vez, em `hidratarTranscricoes`, antes de a interface abrir. Passa direto pelo armazém (prefixo em `armazem.ts`).

import { armazenamentoDoNavegador, comSenha, decifrar } from "./cofreDoPacote";

const TIPO = "kinsight-transcricoes-do-pacote";
const CHAVE = (pacote: string) => `kinsight.transcricoes.${pacote}`;
const ROTULO = (pacote: string) => `transcricoes:${pacote}`;
const MAX_TEXTO = 200000;

export interface TranscricaoLocal {
  texto: string;
  em: string | null;
}
const cache = new Map<string, Record<string, TranscricaoLocal>>();

/** Valida o arquivo como o leitor faz: tipo, pacote (ou caso) conferem e só ficam ids numéricos com texto não vazio. */
export function lerTranscricoes(texto: string, pacote: string, caso: string | null): Record<string, TranscricaoLocal> | null {
  try {
    const o = JSON.parse(texto) as { tipo?: string; pacote?: string; caso?: string | null; itens?: unknown };
    if (o?.tipo !== TIPO || !o.itens || typeof o.itens !== "object" || Array.isArray(o.itens)) return null;
    if (o.pacote !== pacote && !(o.caso && o.caso === caso)) return null;
    const saida: Record<string, TranscricaoLocal> = {};
    for (const [id, v] of Object.entries(o.itens as Record<string, { texto?: unknown; em?: unknown }>))
      if (/^\d+$/.test(id) && v && typeof v.texto === "string" && v.texto.trim() && v.texto.length <= MAX_TEXTO)
        saida[id] = { texto: v.texto, em: typeof v.em === "string" ? v.em : null };
    return saida;
  } catch {
    return null;
  }
}

/** Lê (e, com senha, decifra) as transcrições guardadas deste pacote. Chamado uma vez antes de a interface abrir; nunca lança. */
export async function hidratarTranscricoes(pacote: string, caso: string | null = null): Promise<void> {
  cache.delete(pacote);
  try {
    const bruto = armazenamentoDoNavegador()?.getItem(CHAVE(pacote));
    if (!bruto) return;
    const texto = comSenha() ? await decifrar(ROTULO(pacote), bruto) : bruto;
    const t = lerTranscricoes(texto, pacote, caso);
    if (t) cache.set(pacote, t);
  } catch {
    /* ilegível (outra senha, outro formato): sem transcrições locais */
  }
}

/** As transcrições escritas neste navegador para o pacote, por id do item (vazio se não houver). */
export const transcricoesDoPacote = (pacote: string): Record<string, TranscricaoLocal> => cache.get(pacote) ?? {};

/** Só para os testes. */
export function definirTranscricoesEmMemoria(pacote: string, t: Record<string, TranscricaoLocal>) {
  cache.set(pacote, t);
}
export function esquecerTranscricoesEmMemoria() {
  cache.clear();
}
