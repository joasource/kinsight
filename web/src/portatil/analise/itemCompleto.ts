// O item inteiro no pacote: o texto, a transcrição, a análise da IA, os anexos e as respostas não estão na tabela do
// Explorador (só a prévia) e sim nos arquivos da conversa que o leitor grava (`dados/conversas/<id>-<n>.js`, blocos de
// BLOCO_ITENS itens em ordem de data). Aqui se lê só o bloco que tem o item, sob demanda, com o mesmo registro
// (`window.LEITOR_FRAG`) que o leitor usa.

import { marcasTermos } from "@/lib/format";

/** Itens por arquivo de dados dentro de uma conversa (`BLOCO_ITENS` em export/portatil/geracao.py). */
export const BLOCO_ITENS = 5000;

export interface Extracao {
  tipo: string;
  rotulo: string;
  motor?: string | null;
  texto: string;
  conf?: number | null;
}
export interface AnexoPacote {
  id: number;
  seq: number;
  tipo: string;
  nome?: string | null;
  mime?: string | null;
  tamanho?: number | null;
  sha256?: string | null;
  md5?: string | null;
  caminho?: string | null;
  tem_arquivo?: boolean;
  fmt?: string | null;
  arquivo?: string | null;
  exibicao?: string | null;
  extr?: Extracao[];
  /** Como o arquivo se liga ao item (ex.: o vídeo da Live Photo). */
  vinculo?: string | null;
}
/** O item como o leitor o grava (só os campos que o pacote mostra; o que está vazio não vem). */
export interface ItemPacote {
  id: number;
  tipo: string;
  fonte?: number;
  ts?: string;
  de?: string | null;
  rem?: string | null;
  de_titular?: number | boolean;
  texto?: string | null;
  transcricao?: string | null;
  conf?: number | null;
  st_transc?: string | null;
  duracao?: number | null;
  status?: string | null;
  estado?: string | null;
  apagado?: number | boolean;
  encaminhada?: number | boolean | null;
  resposta?: number | null;
  resposta_sem_alvo?: number | null;
  msg_uid?: string | null;
  origem_id?: string | null;
  origem?: unknown;
  /** Blocos de detalhes do retorno do Google (só com a camada "origem"). */
  det?: Record<string, unknown>;
  /** Citação do item do Google: o zip interno aponta para `zips_google` do cabeçalho da conversa. */
  google?: { interno?: number };
  decodificador?: string | null;
  iped_id?: string | null;
  caminho?: string | null;
  sha256?: string | null;
  md5?: string | null;
  repetido?: number | null;
  tem_arquivo?: boolean;
  fmt?: string | null;
  arquivo?: string | null;
  exibicao?: string | null;
  mencoes?: { tipo: string; valor: string; confere?: number | null; entidade?: string | null }[];
  voz?: { voz?: string | null; pessoa?: string | null; sim?: number | null; confere?: number | null };
  rostos?: unknown;
  marcadores?: string[];
  anexos?: AnexoPacote[];
  ia?: {
    rel: number;
    cats?: string[];
    resumo?: string | null;
    trechos?: { texto: string; confere?: number | null }[];
    modelo?: string | null;
    prompt?: string | null;
    herdado?: number | null;
    triagem?: string | null;
    triagem_por?: string | null;
    triagem_em?: string | null;
  };
  coment?: { texto: string; por?: string | null; em?: string | null };
  rev?: { rel?: number | null; verificado?: boolean };
}

/** O registro de blocos já lidos (o do leitor, na janela). */
export interface Registro {
  c: Record<string, { blocos: number; zips_google?: Record<string, { nome?: string }> } | undefined>;
  b: Record<string, ItemPacote[] | undefined>;
  i: Record<string, unknown>;
}
export type LerArquivo = (arquivo: string) => Promise<void>;

export function registro(): Registro {
  const w = window as unknown as { LEITOR_FRAG?: Registro };
  return (w.LEITOR_FRAG ??= { c: {}, b: {}, i: {} });
}

/** Lê um arquivo de dados pela tag `<script>` (em `file://` o `fetch` não lê arquivo). */
export const lerPorScript: LerArquivo = (arquivo) =>
  new Promise((ok, falhou) => {
    const s = document.createElement("script");
    s.src = arquivo;
    s.onload = () => ok();
    s.onerror = () => falhou(new Error(`Arquivo ausente neste pacote: ${arquivo}`));
    document.head.appendChild(s);
  });

/** O bloco em que o item deve estar, dada a posição dele na conversa (a mesma ordem da tabela: data, depois id). */
export const blocoProvavel = (posicao: number, porBloco = BLOCO_ITENS) => Math.max(0, Math.floor(posicao / porBloco));

async function bloco(reg: Registro, ler: LerArquivo, conv: number, n: number): Promise<ItemPacote[]> {
  const k = `${conv}-${n}`;
  if (!reg.b[k]) await ler(`dados/conversas/${k}.js`);
  return reg.b[k] ?? [];
}

async function blocosDa(reg: Registro, ler: LerArquivo, conv: number): Promise<number> {
  const k = String(conv);
  if (!reg.c[k]) await ler(`dados/conversas/${k}.js`);
  return reg.c[k]?.blocos ?? 0;
}

/** O nome do zip (interno) em que o item do Google está; null nos demais. */
export function zipDoItem(it: ItemPacote, conv: number, reg: Registro = registro()): string | null {
  const z = it.google?.interno;
  return z == null ? null : (reg.c[String(conv)]?.zips_google?.[String(z)]?.nome ?? null);
}

/** O item `id` da conversa `conv`. `posicao` (quantos itens a conversa tem antes dele) diz por qual bloco começar; se não
 * estiver lá, vai aos outros, do mais perto ao mais longe. Item que o recorte tirou não existe: devolve null. */
export async function lerItem(
  conv: number,
  id: number,
  posicao: number,
  ler: LerArquivo = lerPorScript,
  reg: Registro = registro(),
): Promise<ItemPacote | null> {
  const total = await blocosDa(reg, ler, conv);
  const ini = Math.min(blocoProvavel(posicao), Math.max(total - 1, 0));
  const ordem = Array.from({ length: total }, (_, n) => n).sort((a, b) => Math.abs(a - ini) - Math.abs(b - ini) || a - b);
  for (const n of ordem) {
    const achou = (await bloco(reg, ler, conv, n)).find((x) => x.id === id);
    if (achou) return achou;
  }
  return null;
}

/** Todos os itens da conversa (só quando o painel precisa olhar a conversa inteira: as respostas ao item). */
export async function lerConversa(conv: number, ler: LerArquivo = lerPorScript, reg: Registro = registro()): Promise<ItemPacote[]> {
  const total = await blocosDa(reg, ler, conv);
  const out: ItemPacote[] = [];
  for (let n = 0; n < total; n++) out.push(...(await bloco(reg, ler, conv, n)));
  return out;
}

/** Os itens da lista que respondem ao `id`, na ordem em que estão. */
export const respostasA = (itens: readonly ItemPacote[], id: number) => itens.filter((x) => x.resposta === id);

// ─── Seções de texto (o que a busca destaca) ───────────────────────────────────────────────────────────────────

export interface Secao {
  id: string;
  titulo: string;
  sub?: string;
  texto: string;
}

/** O texto do item: a transcrição e a mensagem e, depois, o que foi lido de cada anexo (a descrição da IA fica na aba IA). */
export function secoesDoItem(it: ItemPacote): Secao[] {
  const out: Secao[] = [];
  if (it.transcricao?.trim()) out.push({ id: "transcricao", titulo: "Transcrição", texto: it.transcricao });
  if (it.texto?.trim()) out.push({ id: "texto", titulo: "Mensagem", texto: it.texto });
  for (const a of it.anexos ?? [])
    for (const e of a.extr ?? [])
      if (e.tipo !== "descricao" && e.texto?.trim())
        out.push({ id: `extr-${a.id}-${e.tipo}`, titulo: e.rotulo, sub: [a.nome, e.motor].filter(Boolean).join(" · "), texto: e.texto });
  return out;
}

/** O texto cortado nas marcas da busca: pedaços alternados, `marca` verdadeiro nos que casaram. */
export function partirPorBusca(texto: string, termos: string[]): { texto: string; marca: boolean }[] {
  const marcas = marcasTermos(texto, termos);
  if (!marcas.length) return [{ texto, marca: false }];
  const out: { texto: string; marca: boolean }[] = [];
  let p = 0;
  for (const [ini, fim] of marcas) {
    if (ini > p) out.push({ texto: texto.slice(p, ini), marca: false });
    out.push({ texto: texto.slice(ini, fim), marca: true });
    p = fim;
  }
  if (p < texto.length) out.push({ texto: texto.slice(p), marca: false });
  return out;
}

// ─── Metadados ─────────────────────────────────────────────────────────────────────────────────────────────────

export type LinhaMeta = [rotulo: string, valor: string];

const simNao = (v: unknown) => (v ? "sim" : "não");

/** Os campos do item que o analista confere (identificação, origem, hashes). Só os que existem. */
export function metadadosDoItem(it: ItemPacote): LinhaMeta[] {
  const l: [string, unknown][] = [
    ["Item", `#${it.id}`],
    ["Tipo", it.tipo],
    ["Data e hora (fuso do caso)", it.ts],
    ["Remetente", it.de],
    ["Identificador do remetente", it.rem],
    ["Enviado pelo titular", it.de_titular == null ? null : simNao(it.de_titular)],
    ["Apagado ou recuperado", it.apagado ? "sim" : null],
    ["Encaminhada", it.encaminhada ? "sim" : null],
    ["Situação da mensagem", it.status],
    ["Estado na origem", it.estado],
    ["Duração (s)", it.duracao],
    ["Transcrição", [it.st_transc, it.conf != null ? `confiança ${Math.round(it.conf * 100)}%` : null].filter(Boolean).join(" · ") || null],
    ["Identificador da mensagem", it.msg_uid],
    ["Identificador na origem", it.origem_id],
    ["Identificador no IPED", it.iped_id],
    ["Decodificador", it.decodificador],
    ["Caminho no aparelho", it.caminho],
    ["Vezes que o arquivo aparece", it.repetido],
    ["SHA-256", it.sha256],
    ["MD5", it.md5],
  ];
  if (it.origem && typeof it.origem === "object")
    for (const [k, v] of Object.entries(it.origem as Record<string, unknown>)) l.push([`Origem: ${k}`, typeof v === "object" ? JSON.stringify(v) : v]);
  return l.filter((x): x is [string, string | number] => x[1] != null && x[1] !== "").map(([k, v]) => [k, String(v)]);
}

/** Frase que diz por que o arquivo do anexo (ou do item) não abre. */
export const arquivoDoAnexo = (a: { arquivo?: string | null; exibicao?: string | null; fmt?: string | null; tem_arquivo?: boolean }) =>
  a.exibicao || (a.fmt === "heic" ? null : a.arquivo) || null;
