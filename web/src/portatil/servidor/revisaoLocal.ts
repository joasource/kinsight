// O que quem abre o pacote revisa na Análise: a SUA relevância, o SEU "verificado" e os SEUS marcadores. Nada vai para dentro do pacote
// (o SHA256SUMS continua valendo): ficam no armazém do navegador (`persistencia/armazem.ts`, cifrado em pacote com senha) e entram na
// resposta do servidor emulado por cima do que o analista deixou, que fica intacto. Onde a interface lê a relevância, o verificado ou
// as etiquetas de um item, o valor é o do leitor se ele revisou, senão o do analista; o detalhe diz "Revisado por: você, neste navegador".
// Marcador do analista não se mexe (o pacote é dele): pôr, tirar ou apagar um é recusado com a explicação.

import type { MetaExplorador, TabelaExplorador } from "../listas";
import { type MarcasLocais, apagarMarcador, criarMarcador, importarMarcas, marcar, mudarCor, renomear, vazias } from "../marcasLocais";
import { lerManifesto } from "../manifesto";
import { guardarMarcas, marcasGuardadas } from "../persistencia/marcasArmazenadas";

const CHAVE = "kinsight.revisao.v1";
export const REVISOR = "você, neste navegador";
export const COMENTARIO_LOCAL = "Marcador seu, guardado só neste navegador";

export interface Revisao {
  /** Relevância dada pelo leitor (null = ele a limpou) e se ele marcou como verificado. */
  rel?: number | null;
  ver?: boolean;
}
export interface EstadoLocal {
  versao: 1;
  pacote: string;
  itens: Record<string, Revisao>;
  marcas: MarcasLocais;
}

let estado: EstadoLocal | null = null;
const pacoteAtual = () => lerManifesto()?.pacote_id ?? "sem-id";
const casoAtual = () => lerManifesto()?.caso_uid ?? null;

/**
 * O estado guardado neste pacote (lido uma vez; o armazém já está hidratado quando a interface abre). A relevância e o "verificado"
 * ficam no bloco de escolhas (`kinsight.revisao.v1`); os marcadores e as marcas, na chave própria `kinsight.marcas.<pacote_id>`, que
 * outras páginas do pacote também leem. Quem tinha as marcas dentro do bloco antigo as vê migradas na primeira leitura.
 */
export function estadoLocal(): EstadoLocal {
  if (estado) return estado;
  const pacote = pacoteAtual();
  const proprias = marcasGuardadas(pacote, casoAtual());
  let itens: Record<string, Revisao> = {};
  let antigas: MarcasLocais | null = null;
  try {
    const lido = JSON.parse(localStorage.getItem(CHAVE) ?? "null") as EstadoLocal | null;
    if (lido && lido.versao === 1 && lido.pacote === pacote && lido.itens) {
      itens = lido.itens;
      if (lido.marcas?.marcadores?.length) antigas = lido.marcas;
    }
  } catch {
    /* ilegível: começa vazio */
  }
  if (!proprias && antigas) void guardarMarcas({ ...vazias(pacote), ...antigas, pacote }, casoAtual());
  return (estado = { versao: 1, pacote, itens, marcas: proprias ?? (antigas ? { ...vazias(pacote), ...antigas, pacote } : vazias(pacote)) });
}

/** Só para os testes e para recarregar depois de importar um arquivo. */
export function esquecerEstadoLocal() {
  estado = null;
}

function guardar(novo: EstadoLocal) {
  const marcasMudaram = estado?.marcas !== novo.marcas;
  estado = novo;
  if (marcasMudaram) void guardarMarcas(novo.marcas, casoAtual());
  try {
    localStorage.setItem(CHAVE, JSON.stringify({ versao: novo.versao, pacote: novo.pacote, itens: novo.itens }));
  } catch {
    /* sem armazenamento: vale na sessão (o armazém avisa) */
  }
}

// ─── O que a interface lê ────────────────────────────────────────────────────────────────────────────────────

/** A relevância do item: a do leitor, se ele deu uma; senão a do analista. */
export function relEfetiva(t: TabelaExplorador, i: number): number | null {
  const r = estadoLocal().itens[String(t.id[i])]?.rel;
  return r !== undefined ? r : t.mrel[i];
}
export function verEfetivo(t: TabelaExplorador, i: number): boolean {
  const v = estadoLocal().itens[String(t.id[i])]?.ver;
  return v !== undefined ? v : !!t.ver[i];
}
/** Os marcadores do item: os do analista e, em seguida, os do leitor. */
export function tagsEfetivas(t: TabelaExplorador, meta: MetaExplorador, i: number): string[] {
  const dele = estadoLocal().marcas.itens[String(t.id[i])];
  return dele?.length ? [...t.marc[i].map((k) => meta.marcadores[k]), ...dele] : t.marc[i].map((k) => meta.marcadores[k]);
}
export const revisadoPeloLeitor = (id: number): boolean => {
  const r = estadoLocal().itens[String(id)];
  return !!r && (r.rel !== undefined || r.ver !== undefined);
};
export const marcadoresLocais = () => estadoLocal().marcas.marcadores;
/** A tecla do marcador de quem lê na Análise e nos E-mails, pela ordem. 0 a 3 são da relevância (`lib/atalhos.ts`, que este módulo não
 * importa para não puxar a interface): com eles o primeiro marcador nunca respondia ao teclado. */
export const TECLAS_LIVRES = ["4", "5", "6", "7", "8", "9"];
export function tecla(nome: string): string | null {
  const i = estadoLocal().marcas.marcadores.findIndex((m) => m.nome === nome);
  return i < 0 ? null : (TECLAS_LIVRES[i] ?? null);
}

// ─── Escrita (POST /audios/lote, /marcadores…) ───────────────────────────────────────────────────────────────

export type Resultado<T> = { ok: T } | { erro: string; status: number };
const recusa = (erro: string, status = 400) => ({ erro, status });

const doAnalista = (meta: MetaExplorador, nome: string) => meta.marcadores.some((n) => n.trim().toLowerCase() === nome.trim().toLowerCase());
const noPacote = (t: TabelaExplorador, ids: number[]) => {
  const tem = new Set(t.id);
  return ids.filter((id) => tem.has(id));
};

/** `POST /audios/lote`: relevância e verificado do leitor, e pôr ou tirar um marcador dele. */
export function aplicarLote(
  t: TabelaExplorador,
  meta: MetaExplorador,
  corpo: { ids?: number[]; relevancia?: number | null; verificado?: boolean | null; adicionar_tag?: string | null; remover_tag?: string | null },
): Resultado<{ ok: true; n: number }> {
  const ids = noPacote(t, corpo.ids ?? []);
  if (!corpo.ids?.length) return recusa("Informe os itens.", 422);
  for (const tag of [corpo.adicionar_tag, corpo.remover_tag]) {
    if (tag?.trim() && doAnalista(meta, tag)) return recusa(`“${tag.trim()}” é marcador do analista e não pode ser mudado neste pacote.`);
    if (tag?.trim() && !estadoLocal().marcas.marcadores.some((m) => m.nome === tag.trim())) return recusa(`O marcador “${tag.trim()}” não existe.`, 404);
  }
  let e = estadoLocal();
  if ("relevancia" in corpo || ("verificado" in corpo && corpo.verificado != null)) {
    const itens = { ...e.itens };
    for (const id of ids) {
      const r: Revisao = { ...itens[String(id)] };
      if ("relevancia" in corpo) r.rel = corpo.relevancia ?? null;
      if ("verificado" in corpo && corpo.verificado != null) r.ver = corpo.verificado;
      itens[String(id)] = r;
    }
    e = { ...e, itens };
  }
  for (const [tag, pondo] of [
    [corpo.adicionar_tag, true],
    [corpo.remover_tag, false],
  ] as const)
    if (tag?.trim()) e = { ...e, marcas: marcar(e.marcas, ids, tag.trim(), pondo).marcas };
  guardar(e);
  return { ok: { ok: true, n: corpo.ids.length } };
}

/** `POST /marcadores/aplicar`: devolve os itens que mudaram de fato (o Desfazer refaz só esses). */
export function aplicarMarcadores(
  t: TabelaExplorador,
  meta: MetaExplorador,
  corpo: { ids?: number[]; marcadores?: string[]; remover?: boolean },
): Resultado<{ ok: true; ids: number[] }> {
  if (!corpo.ids?.length || !corpo.marcadores?.length) return recusa("Informe os itens e os marcadores.", 422);
  const ids = noPacote(t, corpo.ids);
  let marcas = estadoLocal().marcas;
  const mudaram = new Set<number>();
  for (const nome of corpo.marcadores) {
    if (doAnalista(meta, nome)) return recusa(`“${nome}” é marcador do analista e não pode ser mudado neste pacote.`);
    if (!marcas.marcadores.some((m) => m.nome === nome)) return recusa(`O marcador “${nome}” não existe.`, 404);
    const antes = marcas.itens;
    const r = marcar(marcas, ids, nome, !corpo.remover);
    for (const id of ids) if ((antes[String(id)] ?? []).includes(nome) !== (r.marcas.itens[String(id)] ?? []).includes(nome)) mudaram.add(id);
    marcas = r.marcas;
  }
  guardar({ ...estadoLocal(), marcas });
  return { ok: { ok: true, ids: [...mudaram].sort((a, b) => a - b) } };
}

const comoMarcador = (nome: string, cor: string, n: number) => ({ nome, cor, comentario: COMENTARIO_LOCAL, tecla: tecla(nome), n, tecla_de: null });

/** `POST /marcadores`. */
export function criarMarcadorLocal(meta: MetaExplorador, corpo: { nome?: string; cor?: string | null }) {
  const nome = (corpo.nome ?? "").trim();
  if (doAnalista(meta, nome)) return recusa("Já existe um marcador do analista com esse nome.");
  const r = criarMarcador(estadoLocal().marcas, nome, corpo.cor ?? undefined);
  if ("erro" in r) return recusa(r.erro);
  guardar({ ...estadoLocal(), marcas: r.ok });
  return { ok: comoMarcador(nome, r.ok.marcadores.find((m) => m.nome === nome)!.cor, 0) };
}

/** `PATCH /marcadores/{nome}`: renomear e mudar a cor (a tecla é a posição; o comentário é fixo). */
export function editarMarcadorLocal(meta: MetaExplorador, nome: string, corpo: { nome?: string | null; cor?: string | null }) {
  if (doAnalista(meta, nome)) return recusa(`“${nome}” é marcador do analista e não pode ser mudado neste pacote.`);
  let marcas = estadoLocal().marcas;
  if (!marcas.marcadores.some((m) => m.nome === nome)) return recusa(`O marcador “${nome}” não existe.`, 404);
  let atual = nome;
  if (corpo.nome && corpo.nome.trim() !== nome) {
    if (doAnalista(meta, corpo.nome)) return recusa("Já existe um marcador do analista com esse nome.");
    const r = renomear(marcas, nome, corpo.nome);
    if ("erro" in r) return recusa(r.erro);
    marcas = r.ok;
    atual = corpo.nome.trim();
  }
  if (corpo.cor) {
    const r = mudarCor(marcas, atual, corpo.cor);
    if ("erro" in r) return recusa(r.erro);
    marcas = r.ok;
  }
  guardar({ ...estadoLocal(), marcas });
  const n = Object.values(marcas.itens).filter((l) => l.includes(atual)).length;
  return { ok: comoMarcador(atual, marcas.marcadores.find((m) => m.nome === atual)!.cor, n) };
}

/** `DELETE /marcadores/{nome}`. */
export function apagarMarcadorLocal(meta: MetaExplorador, nome: string) {
  if (doAnalista(meta, nome)) return recusa(`“${nome}” é marcador do analista e não pode ser apagado neste pacote.`);
  const marcas = estadoLocal().marcas;
  if (!marcas.marcadores.some((m) => m.nome === nome)) return recusa(`O marcador “${nome}” não existe.`, 404);
  const n = Object.values(marcas.itens).filter((l) => l.includes(nome)).length;
  guardar({ ...estadoLocal(), marcas: apagarMarcador(marcas, nome) });
  return { ok: { ok: true, n } };
}

/** Junta ao que há as marcações lidas de um arquivo do mesmo caso (já conferidas por `ler` e vistas na prévia). */
export function importarMarcacoes(meta: MetaExplorador, t: TabelaExplorador, entrada: MarcasLocais): MarcasLocais {
  const e = estadoLocal();
  const marcas = importarMarcas(e.marcas, entrada, meta.marcadores, new Set(t.id));
  guardar({ ...e, marcas });
  return marcas;
}
