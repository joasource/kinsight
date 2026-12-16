// `/audios` e `/audios/{id}` sobre a tabela do pacote: a linha vira o `AudioItem` que a interface ao vivo recebe do servidor
// (seção 22.2). O que a tabela não tem vem nulo ou vazio, nunca inventado; cada campo que falta está no mapa (`paridade/mapa.ts`)
// como C na etapa em que o dado entra. Ids de fonte e de conta são a posição no pacote + 1 (o pacote não grava os do caso).

import type { Anexo, AudioDetalhe, AudioItem, PaginaItens } from "@/api/types";
import type { components } from "@/api/schema";
import { type ItemPacote, arquivoDoAnexo, lerConversa, lerItem, zipDoItem } from "../analise/itemCompleto";
import { chaveMascara, normalizarHash } from "../mascarasItens";
import { motorMascaras } from "./motores";
import type { MetaExplorador, TabelaExplorador } from "../listas";
import { clausulas, linhasDoFiltro } from "./filtros";
import { FUSO_PADRAO, epochDeLocal } from "./fuso";
import { registrarAnexo, registrarAudio } from "./midia";
import { REVISOR, relEfetiva, revisadoPeloLeitor, tagsEfetivas, verEfetivo } from "./revisaoLocal";
import { idDaFonte } from "./ids";
import { notasDaConsulta } from "../aoVivo";
import { transcricaoEscrita } from "./transcricoesLocais";

const MAXIMO = 1000;

const ou = <T>(v: T | null | undefined): T | null => (v === undefined ? null : v);

/** A linha `i` da tabela como o servidor a devolveria em `/audios`. */
export function itemDaLinha(t: TabelaExplorador, meta: MetaExplorador, i: number): AudioItem {
  const tipo = (t.tipo[i] == null ? "outro" : meta.tipos[t.tipo[i] as number]) as AudioItem["item_tipo"];
  const previa = t.previa[i] || null;
  const de = t.de[i] == null ? null : meta.remetentes[t.de[i] as number];
  const conta = t.conta[i];
  const triagem = t.tri[i];
  const status = t.stm[i];
  const transcricao = t.stt[i];
  const escrita = transcricaoEscrita(t.id[i]);
  return {
    id: t.id[i],
    iped_id: null,
    ts_local: t.ts[i] || null,
    ts_fonte: "desconhecida",
    duracao: ou(t.dur[i]),
    // A tabela só leva a prévia: no áudio ela é o começo da transcrição; no resto, do texto.
    transcricao: tipo === "audio" ? (escrita ?? previa) : null,
    confianca: null,
    transcricao_manual: escrita !== null && tipo === "audio",
    status_transcricao: (transcricao == null ? null : (meta.transcricoes[transcricao] ?? null)) as AudioItem["status_transcricao"],
    n_ocorrencias: 0,
    sessao: 0,
    origem: t.orig[i] ?? "",
    fonte_id: idDaFonte(meta, t.fonte[i]),
    conversa_id: t.conv[i],
    conta_id: conta == null ? null : conta + 1,
    tem_arquivo: !!t.arq[i],
    hash_ok: null,
    jid: "",
    conversa_tipo: (t.tconv[i] == null ? "individual" : meta.tconvs[t.tconv[i] as number]) as AudioItem["conversa_tipo"],
    conversa_numero: null,
    conversa_rotulo: null,
    conversa_telefone: null,
    conta_numero: null,
    conta_rotulo: conta == null ? null : (meta.contas[conta] ?? null),
    conta_nome: null,
    conta_telefone: null,
    conversa_nome: meta.conversas[String(t.conv[i])] ?? null,
    conversa_nome_origem: null,
    item_tipo: tipo,
    remetente: null, // o identificador bruto (jid, telefone) só vem no detalhe; a tabela leva o nome
    de_titular: t.tit[i],
    remetente_nome: de,
    texto: tipo === "audio" ? null : previa,
    encaminhada: false,
    resposta_id: null,
    resposta_sem_alvo: false,
    status_msg: status == null ? null : (meta.status[status] ?? null),
    estado_origem: null,
    deleted: !!t.apag[i],
    tem_midia: t.ext[i].length > 0,
    ligacao: null,
    // Na tabela do pacote `rel` é a relevância da IA e `mrel` a do analista (ordem das colunas em export/portatil/explorador.py).
    relevancia: relEfetiva(t, i),
    verificado: verEfetivo(t, i),
    nota: null,
    tags: tagsEfetivas(t, meta, i),
    llm_relevancia: ou(t.rel[i]),
    llm_resumo: null,
    llm_categorias: t.cats[i].map((c) => meta.cats[c]),
    llm_triagem: (triagem == null ? null : (meta.triagens[triagem] ?? null)) as AudioItem["llm_triagem"],
    llm_trechos_ok: null,
    duplicata_de: ou(t.dpd[i]),
    duplicata_criterio: null, // o critério da duplicata (hash, texto…) o pacote não grava
    fonte_fora: 0,
    tambem_fontes: fontesDasCopias(t, meta, t.id[i]),
    // A tabela leva uma imagem por item (miniatura ou original): vira um anexo de id negativo que a Galeria mostra (ver `midia.ts`).
    ...(t.arq[i] ? { anexos: [anexoDaTabela(t, i)] } : {}),
  };
}

const porPrincipal = new WeakMap<TabelaExplorador, Map<number, number[]>>();

/** As linhas que são cópia do item `id` (a coluna `dpd` do pacote), por principal. */
function copiasDe(t: TabelaExplorador, id: number): number[] {
  let m = porPrincipal.get(t);
  if (!m) {
    m = new Map();
    for (let i = 0; i < t.n; i++) if (t.dpd[i] != null) m.set(t.dpd[i] as number, [...(m.get(t.dpd[i] as number) ?? []), i]);
    porPrincipal.set(t, m);
  }
  return m.get(id) ?? [];
}

/** As fontes (ids do caso) das cópias do item, sem repetir e em ordem. */
function fontesDasCopias(t: TabelaExplorador, meta: MetaExplorador, id: number): number[] {
  return [...new Set(copiasDe(t, id).map((k) => idDaFonte(meta, t.fonte[k])))].sort((a, b) => a - b);
}

const VIDEO = /\.(mp4|webm|mov|m4v|3gp|mkv)$/i;

/** O anexo que representa a imagem da linha na lista: id = -id do item, aberto por `midia.ts`. */
function anexoDaTabela(t: TabelaExplorador, i: number): Anexo {
  const arq = (t.orig[i] || t.arq[i]) as string;
  const video = VIDEO.test(arq) || VIDEO.test(t.arq[i] as string);
  return { id: -t.id[i], tipo: video ? "video" : "imagem", nome: null, mime: null, tamanho: null, url: null, hash_ok: null, tem_arquivo: true };
}

function inteiro(q: URLSearchParams, nome: string, padrao: number, min: number, max: number): number {
  const n = Number(q.get(nome));
  return Number.isFinite(n) && q.get(nome) !== null && q.get(nome) !== "" ? Math.min(max, Math.max(min, Math.trunc(n))) : padrao;
}

/** O valor de cada ordenação do servidor (`ORDENACOES` em query.py) para a linha; nulo vai para o fim em qualquer direção. */
const CHAVE_ORDEM: Record<string, (t: TabelaExplorador, meta: MetaExplorador, i: number) => string | number | null> = {
  ts: (t, _m, i) => t.ts[i] || null, // a data local em texto ordena como o instante (o pacote grava no fuso do caso)
  id: (t, _m, i) => t.id[i],
  duracao: (t, _m, i) => t.dur[i],
  confianca: () => null, // a tabela não leva a confiança da transcrição
  conversa: (t, _m, i) => t.conv[i],
  ocorrencias: () => 0,
  llm: (t, _m, i) => t.rel[i],
  tipo: (t, m, i) => (t.tipo[i] == null ? null : m.tipos[t.tipo[i] as number]),
  relevancia: (t, _m, i) => relEfetiva(t, i),
  fonte: (t, m, i) => idDaFonte(m, t.fonte[i]),
};

/** A ordem do servidor: `col IS NULL, col dir, id dir` (sem valor no fim, empate pelo id na mesma direção). */
export function ordemDaLista(t: TabelaExplorador, meta: MetaExplorador, q: URLSearchParams): number[] {
  const sinal = q.get("direcao") === "desc" ? -1 : 1;
  // Semelhança com os rostos do filtro: só vale com o filtro por rosto; sem ele a ordem é a padrão.
  const notas = q.get("ordem") === "similaridade" ? notasDaConsulta(q) : null;
  const chave = notas
    ? (tb: TabelaExplorador, _m: MetaExplorador, i: number) => notas.get(tb.id[i]) ?? 0
    : (CHAVE_ORDEM[q.get("ordem") ?? "ts"] ?? CHAVE_ORDEM.ts);
  const valores = Array.from({ length: t.n }, (_, i) => chave(t, meta, i));
  // Só as linhas que passam nos filtros, depois ordenadas.
  return linhasDoFiltro(clausulas(q, t, meta), t.n).sort((a, b) => {
    const va = valores[a];
    const vb = valores[b];
    if ((va === null) !== (vb === null)) return va === null ? 1 : -1;
    if (va !== null && vb !== null && va !== vb) return (va < vb ? -1 : 1) * sinal;
    return (t.id[a] - t.id[b]) * sinal;
  });
}

/** `GET /audios`. */
export function paginaDeItens(t: TabelaExplorador, meta: MetaExplorador, q: URLSearchParams): PaginaItens {
  const ordem = ordemDaLista(t, meta, q);
  const offset = inteiro(q, "offset", 0, 0, Number.MAX_SAFE_INTEGER);
  const limit = inteiro(q, "limit", 200, 1, MAXIMO);
  const notas = notasDaConsulta(q);
  return {
    total: ordem.length,
    offset,
    itens: ordem.slice(offset, offset + limit).map((i) => {
      const it = itemDaLinha(t, meta, i);
      return notas ? { ...it, semelhanca_rosto: notas.get(t.id[i]) ?? null } : it;
    }),
  };
}

/** `GET /audios/ids`: os ids do filtro, na ordem da lista. */
export function idsDoFiltro(t: TabelaExplorador, meta: MetaExplorador, q: URLSearchParams): { ids: number[] } {
  return { ids: ordemDaLista(t, meta, q).map((i) => t.id[i]) };
}

/** `GET /audios/posicao?id=`: onde o item está na lista (a partir de 0); null fora do resultado. */
export function posicaoNoFiltro(t: TabelaExplorador, meta: MetaExplorador, q: URLSearchParams): { posicao: number | null; total: number | null } {
  const ordem = ordemDaLista(t, meta, q);
  const id = Number(q.get("id"));
  const pos = ordem.findIndex((i) => t.id[i] === id);
  return { posicao: pos < 0 ? null : pos, total: ordem.length };
}

const posicoes = new WeakMap<TabelaExplorador, { linha: Map<number, number>; naConversa: Int32Array }>();

/** Linha de cada id e, em cada linha, quantos itens a mesma conversa tem antes dela (diz por qual bloco do leitor começar). */
function indice(t: TabelaExplorador) {
  let p = posicoes.get(t);
  if (!p) {
    const linha = new Map<number, number>();
    const naConversa = new Int32Array(t.n);
    const vistos = new Map<number, number>();
    for (let i = 0; i < t.n; i++) {
      linha.set(t.id[i], i);
      const n = vistos.get(t.conv[i]) ?? 0;
      naConversa[i] = n;
      vistos.set(t.conv[i], n + 1);
    }
    p = { linha, naConversa };
    posicoes.set(t, p);
  }
  return p;
}

/** O texto extraído do anexo como a interface o espera; o pacote leva só o texto, o motor e a confiança. */
type Extracao = components["schemas"]["Extracao"];

function extracaoDe(anexo: number, k: number, e: NonNullable<NonNullable<ItemPacote["anexos"]>[number]["extr"]>[number]): Extracao {
  return {
    id: anexo * 100 + k, // o pacote não grava o id da extração; este só distingue as do mesmo anexo
    anexo_id: anexo,
    tipo: e.tipo as Extracao["tipo"],
    versao: "",
    status: "ok",
    texto: e.texto,
    confianca: ou(e.conf),
    dados: null,
    parametros: e.motor ? { motor: e.motor } : null,
    arquivo_sha256: null,
    duracao_proc: null,
    herdado_de: null,
    em_uso: true,
    criado_em: "",
    criado_por: null,
  };
}

function anexoDe(a: NonNullable<ItemPacote["anexos"]>[number], item: number): Anexo {
  const arquivo = arquivoDoAnexo(a);
  const extracoes = ["imagem", "video", "documento"].includes(a.tipo) ? (a.extr ?? []).map((e, k) => extracaoDe(a.id, k, e)) : [];
  registrarAnexo(a.id, { item, arquivo, extracoes });
  return {
    id: a.id,
    tipo: a.tipo as Anexo["tipo"],
    nome: ou(a.nome),
    mime: ou(a.mime),
    tamanho: ou(a.tamanho),
    url: null,
    hash_ok: null,
    tem_arquivo: !!arquivo, // o que o pacote tem para abrir (um anexo cujo arquivo ficou de fora do pacote não abre)
    ...(["imagem", "video", "documento"].includes(a.tipo) ? { extracoes: (a.extr ?? []).map((e, k) => extracaoDe(a.id, k, e)) } : {}),
    sha256: ou(a.sha256),
    md5: ou(a.md5),
    caminho: ou(a.caminho),
    vinculo: ou(a.vinculo) as Anexo["vinculo"],
  };
}

/** Os `detalhes` que a interface lê: os blocos do Google e o "Arquivo de origem"; sem nada, null. */
function detalhesDe(it: ItemPacote): AudioDetalhe["detalhes"] {
  const d = { ...it.det, ...(it.origem ? { origem: it.origem } : {}) };
  return Object.keys(d).length ? d : null;
}

const CONTEXTO = 4; // itens de cada lado na aba Contexto (`detalhe` do servidor)

const porConversa = new WeakMap<TabelaExplorador, Map<number, number[]>>();

/** As linhas com data de cada conversa, em ordem de data e id (os vizinhos de um item, como `ts_epoch, id` no servidor). */
function linhasDaConversa(t: TabelaExplorador): Map<number, number[]> {
  let m = porConversa.get(t);
  if (!m) {
    m = new Map();
    for (let i = 0; i < t.n; i++) if (t.ts[i]) m.set(t.conv[i], [...(m.get(t.conv[i]) ?? []), i]);
    for (const l of m.values()) l.sort((a, b) => (t.ts[a] < t.ts[b] ? -1 : t.ts[a] > t.ts[b] ? 1 : t.id[a] - t.id[b]));
    porConversa.set(t, m);
  }
  return m;
}

/** Os até 4 itens antes e depois do item na conversa (o sem data não tem vizinhos, como no servidor). */
function vizinhos(t: TabelaExplorador, meta: MetaExplorador, i: number): { antes: AudioItem[]; depois: AudioItem[] } {
  if (!t.ts[i]) return { antes: [], depois: [] };
  const l = linhasDaConversa(t).get(t.conv[i]) ?? [];
  const k = l.indexOf(i);
  return {
    antes: l.slice(Math.max(0, k - CONTEXTO), k).map((x) => itemDaLinha(t, meta, x)),
    depois: l.slice(k + 1, k + 1 + CONTEXTO).map((x) => itemDaLinha(t, meta, x)),
  };
}

/** O mesmo arquivo em outros itens: o índice de hash do pacote (os 16 primeiros caracteres); sem hash próprio, nada (como no servidor). */
async function ocorrenciasDoArquivo(t: TabelaExplorador, meta: MetaExplorador, i: number, sha256: string | null): Promise<AudioItem[]> {
  const h = normalizarHash(sha256 ?? "");
  if (!h) return [];
  const m = await motorMascaras.resolver(chaveMascara.sha(h), t).catch(() => null);
  if (!m) return [];
  const saida: number[] = [];
  for (let k = 0; k < t.n; k++) if (m[k] && k !== i) saida.push(k);
  return saida.sort((a, b) => ((t.ts[a] || "￿") < (t.ts[b] || "￿") ? -1 : 1)).map((k) => itemDaLinha(t, meta, k));
}

/** O resultado da IA como a API o devolve (o pacote leva a relevância, as categorias, o resumo, os trechos, a triagem e as menções). */
function llmDoItem(id: number, it: ItemPacote): AudioDetalhe["llm"] {
  const ia = it.ia;
  if (!ia) return null;
  return {
    audio_id: id,
    bloco_id: null,
    analise_id: null,
    relevancia: ia.rel,
    categorias: ia.cats ?? [],
    resumo: ou(ia.resumo),
    trechos: (ia.trechos ?? []).map((x) => ({ texto: x.texto, confere: x.confere ?? 0 })),
    trechos_ok: null,
    herdado_de: ou(ia.herdado),
    texto_hash: null,
    triagem: (ia.triagem ?? null) as NonNullable<AudioDetalhe["llm"]>["triagem"],
    triagem_por: ou(ia.triagem_por),
    triagem_em: ou(ia.triagem_em),
    atualizado_em: "",
    modelo: ou(ia.modelo),
    perfil: null,
    remoto: false,
    analise_em: null,
    prompt_versao: ou(ia.prompt),
    mencoes: (it.mencoes ?? []).map((m) => ({
      tipo: m.tipo,
      valor: m.valor,
      confere: ou(m.confere),
      entidade_id: null,
      entidade_nome: ou(m.entidade),
      entidade_alvo: null,
    })),
    ajustes: [],
  };
}

/** A voz do áudio: o pacote leva o rótulo, a pessoa e a semelhança; o resto (id da voz, estado) não vai. */
function falanteDoItem(it: ItemPacote): AudioDetalhe["falante"] {
  const v = it.voz;
  if (!v?.voz) return null;
  return { id: 0, rotulo: v.voz, estado: v.pessoa ? "confirmada" : "sugerida", entidade_id: null, entidade: ou(v.pessoa), similaridade: ou(v.sim), fixo: 0 };
}

/** A mesma mensagem em outra fonte: a principal e todas as cópias dela, menos o próprio item, por fonte e id (`outras_fontes` do servidor). */
function outrasFontes(t: TabelaExplorador, meta: MetaExplorador, i: number): AudioItem[] {
  const raiz = t.dpd[i] ?? t.id[i];
  const principal = t.id.indexOf(raiz);
  const grupo = [...(principal >= 0 ? [principal] : []), ...copiasDe(t, raiz)].filter((k) => k !== i);
  return grupo.sort((a, b) => idDaFonte(meta, t.fonte[a]) - idDaFonte(meta, t.fonte[b]) || t.id[a] - t.id[b]).map((k) => itemDaLinha(t, meta, k));
}

/** `GET /audios/{id}`: a linha da tabela mais o item inteiro que o leitor gravou (texto, transcrição, anexos, hashes). Item que o
 * recorte tirou do pacote: null (a rota responde 404). */
export async function detalheDoItem(t: TabelaExplorador, meta: MetaExplorador, id: number): Promise<AudioDetalhe | null> {
  const { linha, naConversa } = indice(t);
  const i = linha.get(id);
  if (i === undefined) return null;
  const base = itemDaLinha(t, meta, i);
  const it = await lerItem(t.conv[i], id, naConversa[i]);
  if (it) registrarAudio(id, it.exibicao || it.arquivo || null);
  const instante = t.ts[i] ? epochDeLocal(t.ts[i], FUSO_PADRAO) : null;
  const { antes, depois } = vizinhos(t, meta, i);
  // As respostas vêm da conversa inteira (um item responde a outro por id); a que este responde, da tabela.
  const conversa = it ? await lerConversa(t.conv[i]).catch(() => [] as ItemPacote[]) : [];
  const linhaDe = (x: number) => linha.get(x);
  const alvo = it?.resposta != null ? linhaDe(it.resposta) : undefined;
  const respondidoPor = conversa.filter((x) => x.resposta === id).flatMap((x) => (linhaDe(x.id) === undefined ? [] : [itemDaLinha(t, meta, linhaDe(x.id)!)]));
  return {
    ...base,
    texto: it ? ou(it.texto) : base.texto,
    transcricao: base.transcricao_manual ? transcricaoEscrita(id) : it ? ou(it.transcricao) : base.transcricao,
    confianca: base.transcricao_manual ? null : it ? ou(it.conf) : null,
    encaminhada: !!it?.encaminhada,
    resposta_id: it ? ou(it.resposta) : null,
    resposta_sem_alvo: !!it?.resposta_sem_alvo,
    estado_origem: it ? ou(it.estado) : null,
    nota: it?.coment ? ou(it.coment.texto) : null,
    remetente: it ? ou(it.rem) : base.remetente,
    anexos: it?.anexos?.map((a) => anexoDe(a, id)) ?? [],
    tem_arquivo: base.tem_arquivo || !!(it?.exibicao || it?.arquivo),
    nome: `#${id}`,
    ext: null,
    sha256: it ? ou(it.sha256) : null,
    md5: it ? ou(it.md5) : null,
    tamanho: null,
    path: it ? ou(it.caminho) : null,
    ts_utc: instante === null ? null : new Date(instante * 1000).toISOString().replace(".000Z", "Z"),
    regex: {},
    container: it ? zipDoItem(it, t.conv[i]) : null,
    ts_epoch: instante,
    msg_uid: it ? ou(it.msg_uid) : null,
    app: t.app[i] == null ? null : meta.apps[t.app[i] as number],
    decodificador: it ? ou(it.decodificador) : null,
    detalhes: it ? detalhesDe(it) : null,
    revisado_por: revisadoPeloLeitor(id) ? REVISOR : it?.coment ? ou(it.coment.por) : null,
    revisado_em: it?.coment && !revisadoPeloLeitor(id) ? ou(it.coment.em) : null,
    ocorrencias: await ocorrenciasDoArquivo(t, meta, i, it?.sha256 ?? null),
    contexto_antes: antes,
    contexto_depois: depois,
    resposta_a: alvo === undefined ? null : itemDaLinha(t, meta, alvo),
    respondido_por: respondidoPor,
    outras_fontes: outrasFontes(t, meta, i),
    llm: it ? llmDoItem(id, it) : null,
    falante: it ? falanteDoItem(it) : null,
    transcricao_versao: null,
  };
}
