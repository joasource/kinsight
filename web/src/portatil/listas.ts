import { semAcento } from "@/lib/busca";
import type { EventoLinha, Fato, Fio, ListaIdentificadores } from "@/api/types";
import { analisar, casaConsulta } from "@/lib/busca";

// Filtros que o servidor faria e que, no pacote, rodam no navegador sobre a lista gravada (o exportador grava a lista
// inteira, contada só sobre o que está no pacote). Espelham `identificadores.listar` (src/kinsight/identificadores).

const LIMITE_PADRAO = 500;

export function filtrarIdentificadores(lista: ListaIdentificadores, p: URLSearchParams): ListaIdentificadores {
  const tipos = (p.get("tipos") ?? "").split(",").filter(Boolean);
  const minFontes = Number(p.get("min_fontes")) || 1;
  const minConversas = Number(p.get("min_conversas")) || 1;
  const q = (p.get("q") ?? "").trim().toLowerCase();
  const digitos = q.replace(/\D/g, "");
  const servico = p.get("servico") === "true";
  const decisao = p.get("decisao");
  const limite = Number(p.get("limite")) || LIMITE_PADRAO;

  let linhas = lista.identificadores.filter(
    (i) =>
      (!tipos.length || tipos.includes(i.tipo)) &&
      (!q || i.exemplo.toLowerCase().includes(q) || i.valor_norm.includes(q) || (!!digitos && i.valor_norm.includes(digitos))) &&
      i.fontes >= minFontes &&
      i.conversas >= minConversas,
  );
  const ocultos = linhas.filter((i) => i.so_servico).length;
  if (!servico) linhas = linhas.filter((i) => !i.so_servico);
  if (decisao) linhas = linhas.filter((i) => (i.decisao ?? "pendente") === decisao);
  if (p.get("ligados") === "true") linhas = linhas.filter((i) => i.ligacoes_total > 0);
  const por_tipo: Record<string, number> = {};
  for (const t of Object.keys(lista.rotulos)) {
    const n = linhas.filter((i) => i.tipo === t).length;
    if (n) por_tipo[t] = n;
  }
  return {
    ...lista,
    total: linhas.length,
    cortado: linhas.length > limite || (lista.cortado && linhas.length === lista.identificadores.length),
    ocultos_servico: servico ? 0 : ocultos,
    por_tipo,
    identificadores: linhas.slice(0, limite),
  };
}

type ListaFatos = { itens: Fato[]; total: number; soma_valores: number | null };

/** `/sintese/fatos?tipo&estado&busca` sobre a lista gravada (que só tem sugeridos e confirmados, como o servidor sem `estado`). */
export function filtrarFatos(lista: ListaFatos, p: URLSearchParams): ListaFatos {
  const tipo = p.get("tipo");
  const estado = p.get("estado");
  const busca = (p.get("busca") ?? "").trim().toLowerCase();
  const itens = lista.itens.filter(
    (f) =>
      (!tipo || f.tipo === tipo) &&
      (!estado || f.estado === estado) &&
      (!busca || [f.descricao, f.valor, f.trecho, ...f.partes.map((x) => x.texto)].some((t) => (t ?? "").toLowerCase().includes(busca))),
  );
  const valores = itens.map((f) => f.valor_num).filter((v): v is number => v != null);
  return { itens, total: itens.length, soma_valores: valores.length ? valores.reduce((a, b) => a + b, 0) : null };
}

/** `/sintese/linha-do-tempo?tipos&audios&so_confirmados`: `tipos` vale só para fatos; os itens de relevância alta saem com `audios=false`. */
export function filtrarLinha(lista: { itens: EventoLinha[]; total: number }, p: URLSearchParams) {
  const tipos = (p.get("tipos") ?? "").split(",").filter(Boolean);
  const audios = p.get("audios") !== "false";
  const soConfirmados = p.get("so_confirmados") === "true";
  const itens = lista.itens.filter((e) =>
    e.tipo === "audio" ? audios : (!tipos.length || tipos.includes(e.subtipo ?? "")) && (!soConfirmados || e.estado === "confirmado"),
  );
  return { itens, total: itens.length };
}

/** `/sintese/fios?situacao&estado`: sem `estado`, os descartados ficam de fora (como no servidor); a lista gravada traz todos. */
export function filtrarFios(lista: { itens: Fio[] }, p: URLSearchParams) {
  const situacao = p.get("situacao");
  const estado = p.get("estado");
  return { itens: lista.itens.filter((f) => (!situacao || f.situacao === situacao) && (estado ? f.estado === estado : f.estado !== "descartado")) };
}

// ─── Contatos, ligações e apagados: listas simples filtradas no navegador ────────────────────────────────────────

export interface ContatoPacote {
  id: number;
  fonte_id: number;
  app: string | null;
  nome: string | null;
  grupo: string | null;
  apagado: number;
  ids: { tipo: string; valor: string; categoria: string | null }[];
}
export interface LigacaoPacote {
  id: number;
  conversa_id: number | null;
  ts: string | null;
  app: string | null;
  de_titular: number | null;
  parte: string | null;
  texto: string | null;
  duracao: number | null;
  video: number;
  apagado: number;
}
export interface ApagadoPacote {
  id: number;
  conversa_id: number | null;
  ts: string | null;
  tipo: string;
  app: string | null;
  de_titular: number | null;
  remetente: string | null;
  previa: string | null;
  como: "apagado" | "recuperado";
}
export interface ListaPacote<T> {
  itens: T[];
  total: number;
  cortado?: boolean;
  completo?: boolean;
}

const contem = (campos: (string | null | undefined)[], q: string) => {
  const termo = semAcento(q.trim());
  const digitos = q.replace(/\D/g, "");
  if (!termo) return true;
  return campos.some((c) => !!c && (semAcento(c).includes(termo) || (digitos.length >= 3 && c.replace(/\D/g, "").includes(digitos))));
};

export type Direcao = "todas" | "feitas" | "recebidas";

export function filtrarContatos(itens: ContatoPacote[], f: { q: string; app: string }): ContatoPacote[] {
  return itens.filter((c) => (!f.app || c.app === f.app) && contem([c.nome, c.grupo, ...c.ids.map((i) => i.valor)], f.q));
}

export function filtrarLigacoes(itens: LigacaoPacote[], f: { q: string; direcao: Direcao; app: string; nomes: Record<string, string> }): LigacaoPacote[] {
  return itens.filter(
    (l) =>
      (!f.app || l.app === f.app) &&
      (f.direcao === "todas" || (f.direcao === "feitas" ? l.de_titular === 1 : l.de_titular === 0)) &&
      contem([l.parte, l.texto, l.conversa_id ? f.nomes[String(l.conversa_id)] : null], f.q),
  );
}

export function filtrarApagados(itens: ApagadoPacote[], f: { q: string; tipo: string; como: string; nomes: Record<string, string> }): ApagadoPacote[] {
  return itens.filter(
    (a) =>
      (!f.tipo || a.tipo === f.tipo) &&
      (!f.como || a.como === f.como) &&
      contem([a.previa, a.remetente, a.conversa_id ? f.nomes[String(a.conversa_id)] : null], f.q),
  );
}

/** "2024-03-10 09:02:00" (hora local do caso, como gravada) → "10/03/2024 09:02". */
export function dataLocal(ts: string | null): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})/.exec(ts ?? "");
  return m ? `${m[3]}/${m[2]}/${m[1]} ${m[4]}:${m[5]}` : (ts ?? "—");
}

/** 155 → "2 min 35 s"; 3725 → "1 h 02 min 05 s". */
export function duracaoCurta(s: number | null): string {
  if (s == null) return "—";
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const seg = s % 60;
  if (h) return `${h} h ${String(m).padStart(2, "0")} min ${String(seg).padStart(2, "0")} s`;
  return m ? `${m} min ${String(seg).padStart(2, "0")} s` : `${seg} s`;
}

// ─── Explorador: a tabela de itens do pacote (colunas) filtrada no navegador ─────────────────────────────────────
// Espelha o formato de `src/kinsight/export/portatil/explorador.py`: um vetor por campo; os valores que se repetem vão num
// dicionário (`MetaExplorador`) e a coluna guarda o índice.

/** Como o tipo da conversa aparece (o valor cru do caso quando não há rótulo). */
export const TIPO_CONVERSA = (t: string) => ({ individual: "Individual", grupo: "Grupo", transmissao: "Transmissão", sistema: "Sistema" })[t] ?? t;

export interface MetaExplorador {
  total: number;
  blocos: number;
  tipos: string[];
  apps: string[];
  remetentes: string[];
  marcadores: string[];
  /** Cor (#RRGGBB) e comentário de cada marcador de `marcadores`, na mesma ordem, e a paleta do caso (para escolher o texto legível sobre
   * a cor, como a interface); vazios quando o pacote não leva a camada dos marcadores. */
  marcadores_info: { cor: string | null; comentario: string | null }[];
  marcadores_paleta: string[];
  /** Origem e conversa (3b): aparelho, conta, tipo da conversa e status da mensagem. Lista vazia = o pacote não tem esse dado
   * (ou tem um valor só) e a faceta não aparece. */
  fontes: string[];
  contas: string[];
  tconvs: string[];
  status: string[];
  /** Análise da IA (3c): categorias do texto, o que a IA de visão viu na imagem e decisões da Triagem presentes no pacote
   * (vazio = sem o dado e sem faceta); quantos itens têm análise e quantos têm voz conferida com o remetente. */
  cats: string[];
  imgs: string[];
  triagens: string[];
  analisados: number;
  com_voz: number;
  /** Revisão do analista e mídia (3d): tipos de texto extraído das mídias, estados da transcrição (vazio = sem faceta), quantos
   * itens têm relevância do analista e quantos estão verificados, e se o pacote mistura estados de mídia (original, só miniatura, fora). */
  exts: string[];
  transcricoes: string[];
  /** Origens do item (midia, export_zip, avulso) e os ids das fontes na ordem de `fontes`: só em pacote da etapa 8 da Análise igual. */
  origens?: string[];
  fontes_ids?: number[];
  /** Retorno do Google: dicionários das colunas `cgm` e `ativ`, e se o pacote leva os detalhes (sem isso os filtros do Google não têm dado). */
  cats_gmail?: string[];
  atividades?: string[];
  com_det?: boolean;
  com_rev: number;
  verificados: number;
  midia_pacote: boolean;
  /** Itens de que só a miniatura veio no backup do iCloud (0 = sem essa faceta). */
  so_miniatura_backup: number;
  /** Filtros por pessoa, identificador e arquivo (3e): as pessoas do módulo Pessoas com itens no pacote (mais itens primeiro) e se o
   * pacote leva as fatias de identificador e de hash (sem elas o filtro não aparece). */
  pessoas: { id: number; nome: string; n: number }[];
  identificadores_itens: boolean;
  hashes: boolean;
  com_midia: number;
  conversas: Record<string, string>;
}
export interface BlocoExplorador {
  ts: string[];
  id: number[];
  conv: number[];
  tipo: (number | null)[];
  app: (number | null)[];
  de: (number | null)[];
  tit: number[];
  rel: (number | null)[];
  apag: number[];
  anexo: number[];
  marc: number[][];
  previa: string[];
  /** O que a galeria mostra: a miniatura quando o pacote tem, senão o próprio arquivo. */
  arq: (string | null)[];
  /** O original de quem mostra miniatura em `arq` (o item aberto usa este); só vem em bloco que tem alguma miniatura. */
  orig?: (string | null)[];
  // Colunas de origem: opcionais por bloco, ausente = "sem dado".
  fonte?: (number | null)[];
  conta?: (number | null)[];
  tconv?: (number | null)[];
  stm?: (number | null)[];
  /** 1 = o mesmo arquivo aparece em outro item. */
  dup?: number[];
  /** Duração em segundos (áudio, vídeo, ligação). */
  dur?: (number | null)[];
  // Análise da IA: opcionais por bloco. `vz`: 1 = a voz é a do remetente, 2 = diverge.
  cats?: number[][];
  tri?: (number | null)[];
  img?: number[][];
  vz?: (number | null)[];
  // Texto extraído, revisão do analista, transcrição e mídia no pacote (3d): opcionais por bloco.
  ext?: number[][];
  mrel?: (number | null)[];
  ver?: number[];
  stt?: (number | null)[];
  /** 1 = o original está no pacote, 2 = só a miniatura, 3 = não incluída (sem arquivo no caso: null). */
  mid?: (number | null)[];
  /** 1 = só a miniatura veio no backup do iCloud (a mídia não). */
  smb?: number[];
  /** 1 = o arquivo do áudio foi localizado na extração; origem do item (índice em `meta.origens`); id do item de que este é cópia. */
  loc?: number[];
  org?: (number | null)[];
  dpd?: (number | null)[];
  /** Google: categoria do Gmail (índice em `meta.cats_gmail`), Drive compartilhado, grupo da atividade (`meta.atividades`) e lugar consultado. */
  cgm?: (number | null)[];
  comp?: number[];
  ativ?: (number | null)[];
  lug?: number[];
  /** 1 = categoria virtual `midia_ausente` (espelho de `query.SQL_MIDIA_AUSENTE`). */
  ma?: number[];
}
/** Todos os blocos juntos, mais a coluna `busca` (prévia, remetente e conversa sem acento) para a busca por texto. */
export interface TabelaExplorador extends Omit<
  BlocoExplorador,
  | "orig"
  | "fonte"
  | "conta"
  | "tconv"
  | "stm"
  | "dup"
  | "dur"
  | "cats"
  | "tri"
  | "img"
  | "vz"
  | "ext"
  | "mrel"
  | "ver"
  | "stt"
  | "mid"
  | "smb"
  | "loc"
  | "org"
  | "dpd"
  | "cgm"
  | "comp"
  | "ativ"
  | "lug"
  | "ma"
> {
  orig: (string | null)[];
  fonte: (number | null)[];
  conta: (number | null)[];
  tconv: (number | null)[];
  stm: (number | null)[];
  dup: number[];
  dur: (number | null)[];
  cats: number[][];
  tri: (number | null)[];
  img: number[][];
  vz: (number | null)[];
  ext: number[][];
  mrel: (number | null)[];
  ver: number[];
  stt: (number | null)[];
  mid: (number | null)[];
  smb: number[];
  loc: number[];
  org: (number | null)[];
  dpd: (number | null)[];
  cgm: (number | null)[];
  comp: number[];
  ativ: (number | null)[];
  lug: number[];
  ma: number[];
  /** O pacote traz os dados da etapa 8 da Análise igual (localizado, origem, cópia de, ids das fontes): senão esses filtros não têm dado. */
  com8: boolean;
  n: number;
  busca: string[];
  /** Dia da semana (0 = domingo) e hora de cada linha, -1 sem data: a Rotina e o filtro de dia e hora leem daqui. */
  dsem: Int8Array;
  hora: Int8Array;
  /** Resultado da busca por item já resolvido (`buscaItens.ts`), por texto sem acento: linha → 1 se casa. Enquanto a busca de um
   * texto não chegou, vale a procura antiga na coluna `busca`. */
  mascaras: Map<string, Uint8Array>;
  /** Máscaras dos filtros por pessoa, identificador e hash (`mascarasItens.ts`), por chave própria e sem plano B. */
  mascarasItens: Map<string, Uint8Array>;
}

const SEM_LISTA: number[] = [];

export function juntarBlocos(meta: MetaExplorador, blocos: BlocoExplorador[]): TabelaExplorador {
  const t: TabelaExplorador = {
    ts: [],
    id: [],
    conv: [],
    tipo: [],
    app: [],
    de: [],
    tit: [],
    rel: [],
    apag: [],
    anexo: [],
    marc: [],
    previa: [],
    arq: [],
    orig: [],
    fonte: [],
    conta: [],
    tconv: [],
    stm: [],
    dup: [],
    dur: [],
    cats: [],
    tri: [],
    img: [],
    vz: [],
    ext: [],
    mrel: [],
    ver: [],
    stt: [],
    mid: [],
    smb: [],
    loc: [],
    org: [],
    dpd: [],
    cgm: [],
    comp: [],
    ativ: [],
    lug: [],
    ma: [],
    com8: false,
    n: 0,
    busca: [],
    dsem: new Int8Array(0),
    hora: new Int8Array(0),
    mascaras: new Map(),
    mascarasItens: new Map(),
  };
  for (const b of blocos) {
    for (const k of ["ts", "id", "conv", "tipo", "app", "de", "tit", "rel", "apag", "anexo", "marc", "previa", "arq"] as const) {
      const alvo = t[k] as unknown[];
      for (const v of b[k]) alvo.push(v);
    }
    for (let i = 0; i < b.id.length; i++) {
      t.orig.push(b.orig?.[i] ?? null);
      t.fonte.push(b.fonte?.[i] ?? null);
      t.conta.push(b.conta?.[i] ?? null);
      t.tconv.push(b.tconv?.[i] ?? null);
      t.stm.push(b.stm?.[i] ?? null);
      t.dup.push(b.dup?.[i] ?? 0);
      t.dur.push(b.dur?.[i] ?? null);
      t.cats.push(b.cats?.[i] ?? SEM_LISTA);
      t.tri.push(b.tri?.[i] ?? null);
      t.img.push(b.img?.[i] ?? SEM_LISTA);
      t.vz.push(b.vz?.[i] ?? null);
      t.ext.push(b.ext?.[i] ?? SEM_LISTA);
      t.mrel.push(b.mrel?.[i] ?? null);
      t.ver.push(b.ver?.[i] ?? 0);
      t.stt.push(b.stt?.[i] ?? null);
      t.mid.push(b.mid?.[i] ?? null);
      t.smb.push(b.smb?.[i] ?? 0);
      t.loc.push(b.loc?.[i] ?? 0);
      t.org.push(b.org?.[i] ?? null);
      t.dpd.push(b.dpd?.[i] ?? null);
      t.cgm.push(b.cgm?.[i] ?? null);
      t.comp.push(b.comp?.[i] ?? 0);
      t.ativ.push(b.ativ?.[i] ?? null);
      t.lug.push(b.lug?.[i] ?? 0);
      t.ma.push(b.ma?.[i] ?? 0);
    }
  }
  t.n = t.id.length;
  t.com8 = meta.origens !== undefined;
  t.dsem = new Int8Array(t.n).fill(-1);
  t.hora = new Int8Array(t.n).fill(-1);
  const dias = new Map<string, number>(); // o dia da semana de cada data, calculado uma vez por data
  for (let i = 0; i < t.n; i++) {
    const m = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2})/.exec(t.ts[i]);
    if (!m) continue;
    const d = m[1] + m[2] + m[3];
    let w = dias.get(d);
    if (w == null) dias.set(d, (w = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])).getUTCDay()));
    t.dsem[i] = w;
    t.hora[i] = +m[4];
  }
  const conversas: Record<number, string> = {};
  for (const [k, v] of Object.entries(meta.conversas)) conversas[Number(k)] = semAcento(v);
  for (let i = 0; i < t.n; i++)
    t.busca.push(`${semAcento(t.previa[i])}\n${t.de[i] == null ? "" : semAcento(meta.remetentes[t.de[i] as number])}\n${conversas[t.conv[i]] ?? ""}`);
  return t;
}

/** A linha casa com o texto: pela máscara da busca por item, se já chegou; senão pela prévia, remetente e conversa. */
export function casaTexto(t: TabelaExplorador, i: number, termo: string): boolean {
  const m = t.mascaras.get(termo);
  if (m) return m[i] === 1;
  const c = analisar(termo); // plano B (pacote sem índice): mesma gramática sobre prévia, remetente e conversa
  return c.grupos.length ? casaConsulta(t.busca[i], c) : true;
}

/** A linha `i` passa em todos os filtros menos nos da `ignorar`; veja `filtros/registro.ts`. */

/** Estados da mídia do item no pacote (coluna `mid`). */
export const ORIGINAL = 1;
export const SO_MINIATURA = 2;
export const FORA_PACOTE = 3;

/** Valor de `FiltroExplorador.triagem` para "tem análise e nenhuma decisão do analista". */
export const PENDENTE = -1;

/** A decisão do analista na Triagem do item: o índice dela em `meta.triagens`, `PENDENTE` (tem análise e nenhuma decisão) ou nada
 * (sem análise). Só há o que contar quando o pacote leva a triagem; sem ela "pendente" seria todo item analisado e não diria nada. */
export function decisaoTriagem(t: TabelaExplorador, meta: MetaExplorador, i: number): number | null {
  if (!meta.triagens.length || t.rel[i] == null) return null;
  return t.tri[i] ?? PENDENTE;
}

/** Sem análise de texto ou relevância abaixo de Média (2): o que a Triagem não mostra. */
export const foraDaTriagem = (t: TabelaExplorador, i: number): boolean => t.rel[i] == null || (t.rel[i] as number) < 2;

// ── Ordem e seleção da tabela ──
