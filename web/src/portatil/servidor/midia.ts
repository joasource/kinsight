// As mídias da Análise: a interface pede `<img src="/api/anexos/12/miniatura">`, `<video src="/api/anexos/12/arquivo">`, o áudio
// `/api/audios/5/arquivo`. Num pacote não há servidor (e o `fetch` do adaptador não vê `src`), então os endereços são trocados
// pelos arquivos do pacote no momento em que a interface os põe no elemento (`src` de imagem, vídeo, áudio e fonte, `href` de link e
// `window.open`). A tabela do pacote leva uma imagem por item (`arq`: miniatura ou original; `orig`: o original, quando está no pacote):
// na lista, cada item com imagem tem um anexo de id negativo (-id do item) que aponta para ela; os anexos do detalhe têm id real e
// entram no registro quando o detalhe é lido. O que o pacote não tem vira um endereço inexistente: o elemento dispara `error` e a
// interface mostra o que mostra para um arquivo que falta.

import type { TabelaExplorador } from "../listas";

export interface ArquivoDoAnexo {
  item: number;
  /** O texto extraído do anexo (OCR, PDF, fala do vídeo, descrição) como o detalhe o leu: `GET /anexos/{id}/extracoes`. */
  extracoes?: unknown[];
  /** O arquivo que abre no navegador (a cópia de exibição, ou o original que o navegador abre); null = não está no pacote. */
  arquivo: string | null;
}

const anexos = new Map<number, ArquivoDoAnexo>();

/** As extrações do anexo (de id real; o anexo da lista, de id negativo, não as tem): vazio se o detalhe do item ainda não foi lido. */
export const extracoesDoAnexo = (id: number): unknown[] => anexos.get(id)?.extracoes ?? [];
const audios = new Map<number, string | null>();
let tabela: TabelaExplorador | null = null;
let linhaDoId: Map<number, number> | null = null;

export const ARQUIVO_AUSENTE = "dados/arquivo-nao-incluido";

export function usarTabela(t: TabelaExplorador) {
  if (tabela === t) return;
  tabela = t;
  linhaDoId = null;
}
export const registrarAnexo = (id: number, a: ArquivoDoAnexo) => void anexos.set(id, a);
export const registrarAudio = (item: number, arquivo: string | null) => void audios.set(item, arquivo);

function linha(item: number): number | null {
  if (!tabela) return null;
  linhaDoId ??= new Map(tabela.id.map((id, i) => [id, i]));
  return linhaDoId.get(item) ?? null;
}

const RE_ANEXO = /^\/api\/anexos\/(-?\d+)\/(arquivo|imagem|video\/arquivo|miniatura|capa|quadros\/\d+)$/;
const RE_AUDIO = /^\/api\/audios\/(\d+)\/arquivo$/;
const RE_ROSTO = /^\/api\/rostos\/(\d+)\/recorte$/;

const dadosDoPacote = () => (window.K?.dados ?? {}) as Record<string, Record<string, string> | undefined>;

/** O endereço no pacote para um endereço da API de mídia; null se o endereço não é desse tipo (fica como veio). */
export function enderecoDoPacote(url: string): string | null {
  const caminho = url.split("?")[0];
  const a = RE_ANEXO.exec(caminho);
  if (a) {
    const n = Number(a[1]);
    const miniatura = a[2] === "miniatura" || a[2] === "capa" || a[2].startsWith("quadros/");
    const item = n < 0 ? -n : (anexos.get(n)?.item ?? null);
    const i = item == null ? null : linha(item);
    if (miniatura) return (i != null && tabela!.arq[i]) || ARQUIVO_AUSENTE;
    if (n < 0) return (i != null && (tabela!.orig[i] || tabela!.arq[i])) || ARQUIVO_AUSENTE;
    return anexos.get(n)?.arquivo ?? ARQUIVO_AUSENTE;
  }
  const au = RE_AUDIO.exec(caminho);
  if (au) return audios.get(Number(au[1])) ?? dadosDoPacote()["/portatil/vozes-audios"]?.[au[1]] ?? ARQUIVO_AUSENTE; // a página Vozes traz o mapa dos áudios
  const ro = RE_ROSTO.exec(caminho);
  if (ro) return dadosDoPacote()["/portatil/rostos-arquivos"]?.[ro[1]] ?? ARQUIVO_AUSENTE; // recorte do rosto (página Rostos)
  return null;
}

let instalado = false;

/** Passa a trocar os endereços da API de mídia pelos do pacote. Idempotente. */
export function instalarRoteadorDeMidia() {
  if (instalado) return;
  instalado = true;
  const trocar = (v: unknown) => (typeof v === "string" ? (enderecoDoPacote(v) ?? v) : v);
  const COM_SRC = ["IMG", "VIDEO", "AUDIO", "SOURCE"];
  for (const [Classe, prop] of [
    [HTMLImageElement, "src"],
    [HTMLMediaElement, "src"],
    [HTMLSourceElement, "src"],
    [HTMLAnchorElement, "href"],
  ] as const) {
    const d = Object.getOwnPropertyDescriptor(Classe.prototype, prop);
    if (d?.set)
      Object.defineProperty(Classe.prototype, prop, {
        ...d,
        set: function (this: Element, v: string) {
          d.set!.call(this, trocar(v));
        },
      });
  }
  const original = Element.prototype.setAttribute;
  Element.prototype.setAttribute = function (nome: string, valor: string) {
    const n = nome.toLowerCase();
    if ((n === "src" && COM_SRC.includes(this.tagName)) || (n === "href" && this.tagName === "A")) valor = trocar(valor) as string;
    return original.call(this, nome, valor);
  };
  const abrir = window.open.bind(window);
  window.open = ((url?: string | URL, ...resto: unknown[]) =>
    abrir(trocar(url === undefined ? undefined : String(url)) as string, ...(resto as []))) as typeof window.open;
}
