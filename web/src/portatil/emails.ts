// E-mails no Caso portátil: o adaptador responde `/api/emails*` com o que `export/portatil/emails.py` gravou (a lista dos fios
// num arquivo e as mensagens em blocos, lidos sob demanda) e refaz aqui o filtro e a busca que o servidor faria. A busca é a mesma
// gramática da página (`kinsight/emails/busca.py`): de: para: cc: assunto: tem:anexo antes: depois: rotulo: marcador: conta:.

import { semAcento } from "@/lib/busca";
import type { CaixasEmail, FioAbertoEmail, FioEmail, FiosEmail, ListaMarcadores, MensagemEmail, OriginalEmail } from "@/api/types";
import type { MetaExplorador, TabelaExplorador } from "./listas";
import { adotado } from "./marcasLocais";
import { comentarioLocal, estadoLocal, marcadoresLocais, tecla } from "./servidor/revisaoLocal";
import { carregarTabela } from "./servidor/tabela";

/** Uma linha da lista como o pacote a grava: o resumo do fio mais o bloco em que as mensagens estão, as categorias (""= sem
 * categoria) e as conversas de origem. */
export type FioDoPacote = FioEmail & { b: number; h: number; cats: string[]; convs: number[] };
type Bloco = Record<string, FioAbertoEmail>;
/** `itens` (ids dos e-mails de cada marcador) só vem em pacote gerado depois da edição dos marcadores do analista; o antigo não o traz. */
type DoAnalista = { marcadores: { nome: string; cor: string; comentario: string | null; itens?: number[] }[]; paleta: string[] };

export interface Busca {
  de: string[];
  para: string[];
  cc: string[];
  assunto: string[];
  rotulo: string[];
  marcador: string[];
  conta: string[];
  termos: string[];
  temAnexo: boolean;
  antes: string | null;
  depois: string | null;
}

const OPERADORES = ["de", "para", "cc", "assunto", "tem", "antes", "depois", "rotulo", "marcador", "conta"];

/** AAAA-MM-DD ou DD/MM/AAAA (ou com ponto/barra) → AAAA-MM-DD; data impossível não filtra. */
export function dia(valor: string): string | null {
  let a: number, m: number, d: number;
  let r = /^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$/.exec(valor);
  if (r) [a, m, d] = [Number(r[1]), Number(r[2]), Number(r[3])];
  else {
    r = /^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})$/.exec(valor);
    if (!r) return null;
    [d, m, a] = [Number(r[1]), Number(r[2]), Number(r[3])];
  }
  const t = new Date(Date.UTC(a, m - 1, d));
  if (t.getUTCFullYear() !== a || t.getUTCMonth() !== m - 1 || t.getUTCDate() !== d) return null;
  return `${String(a).padStart(4, "0")}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
}

/** Espelha `emails/busca.py:analisar`. */
export function analisarBusca(texto: string | null | undefined): Busca {
  const b: Busca = { de: [], para: [], cc: [], assunto: [], rotulo: [], marcador: [], conta: [], termos: [], temAnexo: false, antes: null, depois: null };
  for (const m of (texto ?? "").matchAll(/(?:(\w+):)?(?:"([^"]*)"|(\S+))/gu)) {
    const op = m[1] ? m[1].toLowerCase() : null;
    const valor = (m[2] ?? m[3] ?? "").trim();
    if (!valor) continue;
    if (op === null || !OPERADORES.includes(op)) b.termos.push(op === null ? m[0].replace(/^"+|"+$/g, "") : `${m[1]}:${valor}`);
    else if (op === "tem") {
      if (["anexo", "anexos"].includes(valor.toLowerCase())) b.temAnexo = true;
      else b.termos.push(`${op}:${valor}`);
    } else if (op === "antes" || op === "depois") {
      const d = dia(valor);
      if (d) b[op] = d;
    } else b[op as "de"].push(valor);
  }
  return b;
}

export const buscaVazia = (b: Busca) =>
  !(b.de.length || b.para.length || b.cc.length || b.assunto.length || b.rotulo.length || b.marcador.length || b.conta.length || b.termos.length) &&
  !b.temAnexo &&
  !b.antes &&
  !b.depois;

const tem = (texto: string | null | undefined, v: string) => semAcento(texto ?? "").includes(semAcento(v));

/** A mensagem passa em todas as condições da busca (cada operador repetido também vale)? Como no servidor, a conta é a de qualquer
 * cópia da mensagem; destinatários são lidos como o texto da lista. */
export function mensagemPassa(m: MensagemEmail, b: Busca, contas: CaixasEmail["contas"]): boolean {
  const para = m.para.join(" ");
  const cc = m.cc.join(" ");
  return (
    b.de.every((v) => tem(m.de, v) || tem(m.de_nome, v)) &&
    b.para.every((v) => tem(para, v)) &&
    b.cc.every((v) => tem(cc, v)) &&
    b.assunto.every((v) => tem(m.assunto, v)) &&
    b.termos.every((v) => tem(m.assunto, v) || tem(m.texto, v) || tem(m.de, v) || tem(m.de_nome, v) || tem(para, v) || tem(cc, v)) &&
    (!b.temAnexo || m.anexos.length > 0) &&
    (!b.depois || (m.ts_utc ?? "") >= b.depois) &&
    (!b.antes || (m.ts_utc ?? "") < b.antes) &&
    b.rotulo.every((v) => m.rotulos.some((r) => r.toLowerCase() === v.toLowerCase())) &&
    b.marcador.every((v) => m.marcadores.some((t) => t.toLowerCase() === v.toLowerCase())) &&
    b.conta.every((v) =>
      m.copias.some((c) => {
        const k = contas.find((x) => x.id === c.conta_id);
        return !!k && (k.numero === v || tem(k.email, v) || tem(k.rotulo, v));
      }),
    )
  );
}

/** Categoria pedida × as do fio: "Principal" é o que não tem categoria (ou é Pessoal); as demais casam pelo nome. */
export const fioDaCategoria = (f: FioDoPacote, pedida: string) =>
  pedida === "Principal" ? f.cats.some((c) => c === "" || c === "Pessoal") : f.cats.includes(pedida);

type Dados = Record<string, unknown>;
const dados = (): Dados => window.K?.dados ?? {};

async function carregarChave<T>(chave: string, carregar: (c: string) => Promise<boolean>): Promise<T | null> {
  if (!(chave in dados()) && !(await carregar(chave))) return null;
  return (dados()[chave] as T) ?? null;
}

export const CHAVE_LISTA = "/portatil/emails";
export const chaveBloco = (n: number) => `/portatil/emails/bloco/${n}`;
/** O HTML original vai à parte dos fios: a busca lê todos os blocos, e ele pesa cem vezes mais. */
export const chaveHtml = (n: number) => `/portatil/emails/html/${n}`;

export interface Contexto {
  carregar: (chave: string) => Promise<boolean>;
}
export interface RespostaEmails {
  corpo: unknown;
  status?: number;
}

async function lista(c: Contexto): Promise<FioDoPacote[]> {
  return (await carregarChave<{ itens: FioDoPacote[] }>(CHAVE_LISTA, c.carregar))?.itens ?? [];
}
const bloco = (c: Contexto, n: number) => carregarChave<Bloco>(chaveBloco(n), c.carregar);

/** O fio que tem o item (para o link antigo `/conversas/<id>?audio=<item>` de um e-mail) ou, dada a conversa, o da mensagem mais recente. */
export async function localizar(
  c: Contexto,
  item: number | null,
  conversa: number | null,
): Promise<{ fio: string; conta_id: number | null; item_id: number } | null> {
  const todos = await lista(c);
  const f = item != null ? todos.find((x) => x.ids.includes(item)) : conversa != null ? todos.find((x) => x.convs.includes(conversa)) : undefined;
  if (!f) return null;
  const item_id = item ?? f.ids_recente[0];
  return { fio: f.fio, conta_id: f.contas[0] ?? null, item_id };
}

/** Há a tabela dos itens (módulo Explorador)? Com ela, quem guarda e lista os marcadores é o servidor emulado da Análise. */
const temTabela = () => "/portatil/explorador" in dados();

/** Os marcadores do analista que o leitor ainda vê: os que ele adotou, editou ou apagou saem (a cópia, se há, vem entre os dele). */
const visiveisDoAnalista = <T extends { nome: string }>(lista: T[]): T[] => {
  const { marcas } = estadoLocal();
  return marcas.adotados?.length ? lista.filter((m) => !adotado(marcas, m.nome)) : lista;
};

const comMarcas = (doAnalista: string[], ids: number[]): string[] => {
  const minhas = estadoLocal().marcas.itens;
  const dele = ids.flatMap((id) => minhas[String(id)] ?? []);
  const { marcas } = estadoLocal();
  const dosAnalista = marcas.adotados?.length ? doAnalista.filter((n) => !adotado(marcas, n)) : doAnalista;
  return dele.length ? [...new Set([...dosAnalista, ...dele])] : dosAnalista;
};

const fioComMarcas = (f: FioAbertoEmail): FioAbertoEmail => ({
  ...f,
  mensagens: f.mensagens.map((m) => ({
    ...m,
    marcadores: comMarcas(
      m.marcadores,
      m.copias.map((x) => x.id),
    ),
  })),
});

/** Quantos itens dos e-mails do pacote (da conta, se pedida) cada marcador de quem lê tem. */
async function minhasContagens(c: Contexto, conta: string | null): Promise<Map<string, number>> {
  const minhas = estadoLocal().marcas.itens;
  const n = new Map<string, number>();
  for (const f of await lista(c)) {
    if (conta && !f.contas.includes(Number(conta))) continue;
    for (const id of f.ids) for (const nome of minhas[String(id)] ?? []) n.set(nome, (n.get(nome) ?? 0) + 1);
  }
  return n;
}

async function caixasComMarcas(c: Contexto, caixas: CaixasEmail, conta: string | null): Promise<CaixasEmail> {
  const n = await minhasContagens(c, conta);
  const meus = marcadoresLocais().flatMap((m) => (n.get(m.nome) ? [{ nome: m.nome, cor: m.cor, n: n.get(m.nome)! }] : []));
  return { ...caixas, marcadores: [...visiveisDoAnalista(caixas.marcadores), ...meus] };
}

async function marcadoresDoPacote(c: Contexto): Promise<ListaMarcadores> {
  const doAnalista = dados()["/portatil/emails/marcadores"] as DoAnalista | undefined;
  const caixas = dados()["/emails/caixas"] as CaixasEmail | undefined;
  const n = await minhasContagens(c, null);
  return {
    marcadores: [
      ...visiveisDoAnalista(doAnalista?.marcadores ?? []).map((m) => ({ ...m, tecla: null, n: caixas?.marcadores.find((x) => x.nome === m.nome)?.n ?? 0 })),
      // Os de quem lê, depois dos do analista, com a tecla pela ordem entre eles (como na Análise do pacote).
      ...marcadoresLocais().map((m) => ({ nome: m.nome, cor: m.cor, comentario: comentarioLocal(m), tecla: tecla(m.nome), n: n.get(m.nome) ?? 0 })),
    ],
    paleta: doAnalista?.paleta ?? [],
  };
}

/** Os itens e os marcadores do analista que as marcações de quem lê precisam conhecer: a tabela do Explorador quando o pacote a leva;
 * no pacote só de e-mails, os itens da lista e os marcadores gravados pelo módulo (as escritas só usam isto). */
export async function alvoDasMarcas(c: Contexto): Promise<{ t: TabelaExplorador; meta: MetaExplorador }> {
  if (temTabela() || !window.K?.carga?.[CHAVE_LISTA]) return carregarTabela();
  const id = [...new Set((await lista(c)).flatMap((f) => f.ids))];
  const doAnalista = dados()["/portatil/emails/marcadores"] as DoAnalista | undefined;
  // Adotar um marcador do analista copia os itens dele (`marc` = índices em `marcadores`): vêm da lista de ids que o pacote grava em cada um.
  const linha = new Map(id.map((x, i) => [x, i]));
  const marc: number[][] = id.map(() => []);
  (doAnalista?.marcadores ?? []).forEach((m, k) => {
    for (const x of m.itens ?? []) {
      const i = linha.get(x);
      if (i !== undefined) marc[i].push(k);
    }
  });
  return {
    t: { n: id.length, id, marc } as unknown as TabelaExplorador,
    meta: {
      marcadores: (doAnalista?.marcadores ?? []).map((m) => m.nome),
      marcadores_info: (doAnalista?.marcadores ?? []).map((m) => ({ cor: m.cor, comentario: m.comentario })),
      marcadores_paleta: doAnalista?.paleta ?? [],
    } as unknown as MetaExplorador,
  };
}

/** `GET /emails`: os fios da página (filtros e busca como no servidor; mais recentes primeiro, que é a ordem em que o pacote os grava). */
async function listar(c: Contexto, q: URLSearchParams): Promise<FiosEmail> {
  const conta = q.get("conta");
  const pasta = q.get("pasta");
  const rotulo = q.get("rotulo");
  const categoria = q.get("categoria");
  const marcador = q.get("marcador");
  const busca = analisarBusca(q.get("busca"));
  // As marcas de quem lê entram por cima das do analista, sem mexer no que o pacote gravou.
  let fios = (await lista(c)).map((f) => ({ ...f, marcadores: comMarcas(f.marcadores, f.ids) }));
  fios = fios.filter(
    (f) =>
      (!conta || f.contas.includes(Number(conta))) &&
      (!pasta || f.pastas.includes(pasta)) &&
      (!rotulo || f.rotulos.includes(rotulo)) &&
      (!categoria || fioDaCategoria(f, categoria)) &&
      (!marcador || f.marcadores.includes(marcador)),
  );
  if (!buscaVazia(busca)) {
    // Sem servidor, a busca lê as mensagens: abre os blocos dos fios que sobraram (uma vez cada; ficam em memória).
    const contas = (dados()["/emails/caixas"] as CaixasEmail | undefined)?.contas ?? [];
    const achados: FioDoPacote[] = [];
    for (const f of fios) {
      const fio = (await bloco(c, f.b))?.[f.fio];
      if (fio && fioComMarcas(fio).mensagens.some((m) => mensagemPassa(m, busca, contas))) achados.push(f);
    }
    fios = achados;
  }
  const inicio = Math.max(0, Number(q.get("inicio") ?? 0) || 0);
  const limite = Math.min(500, Math.max(1, Number(q.get("limite") ?? 100) || 100));
  return { total: fios.length, itens: fios.slice(inicio, inicio + limite).map(({ b: _b, h: _h, cats: _c, convs: _v, ...resto }) => resto) };
}

/** As rotas `/emails*` que o pacote responde; `null` para o que não é de e-mail (ou já está gravado em `K.dados`, como as caixas). */
export async function responderEmails(caminho: string, q: URLSearchParams, c: Contexto): Promise<RespostaEmails | null> {
  if (!(CHAVE_LISTA in dados() || window.K?.carga?.[CHAVE_LISTA])) return null;
  // Pacote só de e-mails (sem a tabela do Explorador): a lista de marcadores sai das caixas e das marcas de quem lê.
  if (caminho === "/marcadores" && !temTabela()) return { corpo: await marcadoresDoPacote(c) };
  if (!caminho.startsWith("/emails")) return null;
  if (caminho === "/emails/caixas") {
    const chave = q.get("conta") ? `/emails/caixas?conta=${q.get("conta")}` : "/emails/caixas";
    const caixas = dados()[chave] as CaixasEmail | undefined;
    return caixas ? { corpo: await caixasComMarcas(c, caixas, q.get("conta")) } : null;
  }
  if (caminho === "/emails") return { corpo: await listar(c, q) };
  if (caminho === "/emails/localizar") {
    const r = await localizar(c, q.get("item") ? Number(q.get("item")) : null, q.get("conversa") ? Number(q.get("conversa")) : null);
    return r ? { corpo: r } : { corpo: { detail: "E-mail não encontrado." }, status: 404 };
  }
  const fio = /^\/emails\/fio\/(.+)$/.exec(caminho);
  if (fio) {
    const f = (await lista(c)).find((x) => x.fio === fio[1]);
    const aberto = f ? (await bloco(c, f.b))?.[f.fio] : undefined;
    return aberto ? { corpo: fioComMarcas(aberto) } : { corpo: { detail: "Fio de e-mail não encontrado." }, status: 404 };
  }
  const original = /^\/emails\/(\d+)\/original$/.exec(caminho);
  if (original) {
    const id = Number(original[1]);
    const f = (await lista(c)).find((x) => x.ids.includes(id));
    const o = f ? (await carregarChave<Record<string, OriginalEmail>>(chaveHtml(f.h), c.carregar))?.[`original:${id}`] : undefined;
    return o ? { corpo: o } : { corpo: { detail: "O pacote não leva o original deste e-mail." }, status: 404 };
  }
  return null;
}
