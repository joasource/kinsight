// O que quem abre o pacote revisa na Análise: a SUA relevância, o SEU "verificado" e os SEUS marcadores. Nada vai para dentro do pacote
// (o SHA256SUMS continua valendo): ficam no armazém do navegador (`persistencia/armazem.ts`, cifrado em pacote com senha) e entram na
// resposta do servidor emulado por cima do que o analista deixou, que fica intacto. Onde a interface lê a relevância, o verificado ou
// as etiquetas de um item, o valor é o do leitor se ele revisou, senão o do analista; o detalhe diz "Revisado por: você, neste navegador".
// Marcador do analista também se edita, sem mexer no pacote: na primeira mudança (pôr, tirar, renomear, cor) ele é ADOTADO, isto é,
// copiado (nome, cor e itens) para os do leitor com `origem`, e o original some da leitura (`adotados`). Apagar só esconde. "Restaurar" desfaz.

import type { MetaExplorador, TabelaExplorador } from "../listas";
import {
  type MarcadorLocal,
  type MarcasLocais,
  adotado,
  adotar,
  apagarMarcador,
  criarMarcador,
  esconder,
  importarMarcas,
  marcar,
  mudarCor,
  normNome,
  renomear,
  restaurar,
  vazias,
} from "../marcasLocais";
import { lerManifesto } from "../manifesto";
import { guardarMarcas, hidratarMarcas, marcasGuardadas } from "../persistencia/marcasArmazenadas";

const CHAVE = "kinsight.revisao.v1";
export const REVISOR = "você, neste navegador";
export const COMENTARIO_LOCAL = "Marcador seu, guardado só neste navegador";
/** O comentário do marcador do leitor: a cópia adotada diz de quem ela era. */
export const comentarioLocal = (m: MarcadorLocal): string => (m.origem ? `Era do analista («${m.origem}»); agora é seu, só neste navegador` : COMENTARIO_LOCAL);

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
/** Os marcadores do analista que o leitor ainda vê (os adotados, editados ou apagados por ele ficam de fora). */
export const nomesAnalistaVisiveis = (meta: MetaExplorador): string[] => {
  const { marcas } = estadoLocal();
  return marcas.adotados?.length ? meta.marcadores.filter((n) => !adotado(marcas, n)) : meta.marcadores;
};

// `tagsEfetivas` roda por linha (centenas de milhares nos filtros e nas facetas): o "está escondido?" de cada marcador do analista é
// calculado uma vez por estado das marcas (a identidade muda a cada gravação) e consultado por índice, sem Set por linha.
let ocultosEm: { marcas: MarcasLocais; meta: MetaExplorador; ocultos: boolean[] | null } | null = null;
function ocultosDe(meta: MetaExplorador): boolean[] | null {
  const { marcas } = estadoLocal();
  if (ocultosEm?.marcas === marcas && ocultosEm.meta === meta) return ocultosEm.ocultos;
  const ocultos = marcas.adotados?.length ? meta.marcadores.map((n) => adotado(marcas, n)) : null;
  ocultosEm = { marcas, meta, ocultos };
  return ocultos;
}

/** Os marcadores do item: os do analista (menos os adotados) e, em seguida, os do leitor. */
export function tagsEfetivas(t: TabelaExplorador, meta: MetaExplorador, i: number): string[] {
  const dele = estadoLocal().marcas.itens[String(t.id[i])];
  const ocultos = ocultosDe(meta);
  const analista = ocultos ? t.marc[i].filter((k) => !ocultos[k]).map((k) => meta.marcadores[k]) : t.marc[i].map((k) => meta.marcadores[k]);
  return dele?.length ? [...analista, ...dele] : analista;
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

/** O nome, como o analista o grafou, se `nome` é de um marcador dele que o leitor ainda vê (não adotado); senão null. */
const nomeVisivelDoAnalista = (meta: MetaExplorador, nome: string): string | null =>
  nomesAnalistaVisiveis(meta).find((n) => normNome(n) === normNome(nome)) ?? null;
const doAnalista = (meta: MetaExplorador, nome: string) => nomeVisivelDoAnalista(meta, nome) !== null;

/** Adota o marcador do analista `nome` (já com a grafia dele) se ainda não foi: copia os itens que o analista pôs, lidos da tabela. */
export function adotarSePreciso(t: TabelaExplorador, meta: MetaExplorador, nome: string, marcas: MarcasLocais): MarcasLocais {
  if (adotado(marcas, nome)) return marcas;
  const k = meta.marcadores.findIndex((n) => normNome(n) === normNome(nome));
  if (k < 0) return marcas;
  const ids: number[] = [];
  for (let i = 0; i < t.n; i++) if (t.marc[i].includes(k)) ids.push(t.id[i]);
  return adotar(marcas, { nome: meta.marcadores[k], cor: meta.marcadores_info[k]?.cor }, ids);
}
/** Se `nome` é de um marcador visível do analista, adota-o e devolve a grafia dele; senão devolve `nome` como veio. */
function adotando(t: TabelaExplorador, meta: MetaExplorador, nome: string, marcas: MarcasLocais): { marcas: MarcasLocais; nome: string } {
  const analista = nomeVisivelDoAnalista(meta, nome);
  return analista ? { marcas: adotarSePreciso(t, meta, analista, marcas), nome: analista } : { marcas, nome };
}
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
  let e = estadoLocal();
  // Marcador do analista: vira do leitor (adoção) e a operação segue com a cópia, que tem o mesmo nome. Só vale se tudo der certo (o estado novo só é guardado no fim).
  const nomes: Record<string, string | null> = {};
  for (const [campo, tag] of [
    ["adicionar", corpo.adicionar_tag],
    ["remover", corpo.remover_tag],
  ] as const) {
    if (!tag?.trim()) continue;
    const r = adotando(t, meta, tag.trim(), e.marcas);
    e = { ...e, marcas: r.marcas };
    nomes[campo] = r.nome;
    if (!e.marcas.marcadores.some((m) => m.nome === r.nome)) return recusa(`O marcador “${tag.trim()}” não existe.`, 404);
  }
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
    [nomes.adicionar, true],
    [nomes.remover, false],
  ] as const)
    if (tag) e = { ...e, marcas: marcar(e.marcas, ids, tag, pondo).marcas };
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
  for (const pedido of corpo.marcadores) {
    const adotada = adotando(t, meta, pedido, marcas);
    marcas = adotada.marcas;
    const nome = adotada.nome;
    if (!marcas.marcadores.some((m) => m.nome === nome)) return recusa(`O marcador “${pedido}” não existe.`, 404);
    const antes = marcas.itens;
    const r = marcar(marcas, ids, nome, !corpo.remover);
    for (const id of ids) if ((antes[String(id)] ?? []).includes(nome) !== (r.marcas.itens[String(id)] ?? []).includes(nome)) mudaram.add(id);
    marcas = r.marcas;
  }
  guardar({ ...estadoLocal(), marcas });
  return { ok: { ok: true, ids: [...mudaram].sort((a, b) => a - b) } };
}

const comoMarcador = (m: MarcadorLocal, n: number) => ({ nome: m.nome, cor: m.cor, comentario: comentarioLocal(m), tecla: tecla(m.nome), n, tecla_de: null });

/** `POST /marcadores`. */
export function criarMarcadorLocal(meta: MetaExplorador, corpo: { nome?: string; cor?: string | null }) {
  const nome = (corpo.nome ?? "").trim();
  if (doAnalista(meta, nome)) return recusa("Já existe um marcador do analista com esse nome.");
  const r = criarMarcador(estadoLocal().marcas, nome, corpo.cor ?? undefined);
  if ("erro" in r) return recusa(r.erro);
  guardar({ ...estadoLocal(), marcas: r.ok });
  return {
    ok: comoMarcador(
      r.ok.marcadores.find((m) => m.nome === nome)!,
      0,
    ),
  };
}

/** `PATCH /marcadores/{nome}`: renomear e mudar a cor (a tecla é a posição; o comentário é fixo). */
export function editarMarcadorLocal(t: TabelaExplorador, meta: MetaExplorador, pedido: string, corpo: { nome?: string | null; cor?: string | null }) {
  const adotada = adotando(t, meta, pedido, estadoLocal().marcas);
  let marcas = adotada.marcas;
  const nome = adotada.nome;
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
  return {
    ok: comoMarcador(
      marcas.marcadores.find((m) => m.nome === atual)!,
      n,
    ),
  };
}

/** `DELETE /marcadores/{nome}`. O do analista só some para o leitor (fica em `adotados`, sem cópia); `n` = itens que o analista pôs nele. */
export function apagarMarcadorLocal(t: TabelaExplorador, meta: MetaExplorador, nome: string) {
  const analista = nomeVisivelDoAnalista(meta, nome);
  if (analista) {
    const k = meta.marcadores.findIndex((n) => n === analista);
    let n = 0;
    for (let i = 0; i < t.n; i++) if (t.marc[i].includes(k)) n++;
    guardar({ ...estadoLocal(), marcas: esconder(estadoLocal().marcas, analista) });
    return { ok: { ok: true, n } };
  }
  const marcas = estadoLocal().marcas;
  if (!marcas.marcadores.some((m) => m.nome === nome)) return recusa(`O marcador “${nome}” não existe.`, 404);
  const n = Object.values(marcas.itens).filter((l) => l.includes(nome)).length;
  guardar({ ...estadoLocal(), marcas: apagarMarcador(marcas, nome) });
  return { ok: { ok: true, n } };
}

/** Junta ao que há as marcações lidas de um arquivo do mesmo caso (já conferidas por `ler` e vistas na prévia). */
export function importarMarcacoes(meta: MetaExplorador, t: TabelaExplorador, entrada: MarcasLocais): MarcasLocais {
  const e = estadoLocal();
  const marcas = importarMarcas(e.marcas, entrada, nomesAnalistaVisiveis(meta), new Set(t.id));
  guardar({ ...e, marcas });
  return marcas;
}

/** Devolve os marcadores do analista adotados (todos, ou `nomes`): as cópias e as edições do leitor nelas são descartadas. */
export function restaurarDoAnalista(nomes?: string[]): Resultado<{ ok: true }> {
  const r = restaurar(estadoLocal().marcas, nomes);
  if ("erro" in r) return recusa(r.erro);
  guardar({ ...estadoLocal(), marcas: r.ok });
  return { ok: { ok: true } };
}

/** Relê as marcas do armazenamento (outra aba, a do Leitor, pode ter gravado: adoção, por exemplo) e, só se mudaram, troca o estado em
 * memória. Uma aba velha da Análise não pode escrever por cima do que o Leitor guardou. Devolve se mudou (a interface refaz as consultas). */
export async function reidratarMarcas(): Promise<boolean> {
  const pacote = pacoteAtual();
  const antes = JSON.stringify(estadoLocal().marcas);
  await hidratarMarcas(pacote, casoAtual());
  const lidas = marcasGuardadas(pacote, casoAtual()); // null = ilegível (ex.: senha): fica o que está em memória
  if (!lidas || JSON.stringify({ ...lidas }) === antes) return false;
  esquecerEstadoLocal();
  return true;
}
