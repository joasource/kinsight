// As páginas de acervo (Notas, Calendário, Arquivos, Atividade, Fotos) dentro do Caso portátil. O pacote grava a lista inteira de
// cada página (`export/portatil/acervos.py`); aqui se refaz o filtro, a ordem e a paginação que o servidor faria, e se responde no
// formato das rotas, para as páginas da interface rodarem sem mudança.

import { semAcento } from "@/lib/busca";
import { detalheDoItem } from "./servidor/itens";
import { instalarRoteadorDeMidia, usarTabela } from "./servidor/midia";
import { carregarTabela } from "./servidor/tabela";

type Marcador = { nome: string; cor: string };
type Linha = { id: number; conversa_id?: number; [k: string]: unknown };
type Nota = Linha & { titulo: string | null; texto: string; conta_id: number | null };
type Evento = Linha & { titulo: string | null; dia: string | null; descricao: string; participantes: unknown[]; calendario_id: number };
type Registro = Linha & { produto: string; grupo: string | null; dia: string | null; lugar: unknown; fora: boolean; texto_busca: string };
type Foto = Linha & {
  nome: string | null;
  tipo: string;
  origem: string;
  mes: string | null;
  ts_utc: string | null;
  live: boolean;
  gps: boolean;
  apagado: boolean;
  conta: string;
  albuns: string[];
};
type Arquivo = Linha & { raiz: string; caminho: string; nome: string | null; ext: string | null; tipo: string; tamanho: number | null; ts_utc: string | null };

interface Resposta {
  corpo: unknown;
  status?: number;
}
export interface Contexto {
  carregar: (chave: string) => Promise<boolean>;
}

export const chaveAcervo = (pagina: string) => `/portatil/acervo/${pagina}`;

/** As páginas de acervo que este pacote tem, com quantos itens cada uma (vazio: nenhuma). */
export const acervosDoPacote = (): Record<string, number> => (window.K?.dados?.["/portatil/acervos"] as Record<string, number> | undefined) ?? {};

async function ler<T>(pagina: string, ctx: Contexto): Promise<T | null> {
  const chave = chaveAcervo(pagina);
  const dados = window.K?.dados ?? {};
  if (!(chave in dados) && !(await ctx.carregar(chave))) return null;
  return (dados[chave] as T) ?? null;
}

const num = (q: URLSearchParams, k: string) => (q.get(k) == null || q.get(k) === "" ? null : Number(q.get(k)));
const sim = (q: URLSearchParams, k: string) => q.get(k) === "true" || q.get(k) === "1";
const contem = (texto: unknown, termo: string) => semAcento(String(texto ?? "")).includes(termo);
const termoDe = (q: URLSearchParams) => semAcento((q.get("q") ?? "").trim());

function pagina<T>(linhas: T[], q: URLSearchParams, padrao: number) {
  const limite = num(q, "limite") ?? padrao;
  const n = num(q, "pagina") ?? 0;
  return { itens: linhas.slice(n * limite, (n + 1) * limite), total: linhas.length, pagina: n, limite };
}

const naoAchou = (o: string): Resposta => ({ corpo: { detail: `${o} não está neste pacote.` }, status: 404 });

/** O dia (AAAA-MM-DD) de um instante no fuso do caso. */
export function diaNoFuso(ts: string | null, fuso: string): string | null {
  if (!ts) return null;
  return new Intl.DateTimeFormat("en-CA", { timeZone: fuso, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(ts));
}

// ─── Notas ──────────────────────────────────────────────────────────────────

type DadosNotas = { contas: unknown[]; itens: Nota[]; conversas: Record<string, number | null>; marcadores: Marcador[] };

export function notas(d: DadosNotas, caminho: string, q: URLSearchParams): Resposta {
  if (caminho === "/notas/contas") return { corpo: { contas: d.contas } };
  if (caminho === "/notas/localizar") {
    const item = num(q, "item");
    if (item != null) {
      const n = d.itens.find((x) => x.id === item);
      return n ? { corpo: { item, conta: n.conta_id } } : naoAchou("Esta nota");
    }
    const c = q.get("conversa") ?? "";
    return c in d.conversas ? { corpo: { item: null, conta: d.conversas[c] } } : naoAchou("Esta nota");
  }
  if (caminho === "/notas") {
    const conta = num(q, "conta");
    const t = termoDe(q);
    const linhas = d.itens.filter((x) => (conta == null || x.conta_id === conta) && (!t || contem(x.titulo, t) || contem(x.texto, t)));
    return { corpo: { ...pagina(linhas, q, 100), marcadores: d.marcadores } };
  }
  const n = d.itens.find((x) => caminho === `/notas/${x.id}`);
  return n ? { corpo: n } : naoAchou("Esta nota");
}

// ─── Calendário ─────────────────────────────────────────────────────────────

type DadosCalendario = { calendarios: unknown[]; primeiro_dia: string | null; ultimo_dia: string | null; itens: Evento[]; marcadores: Marcador[] };

export function calendario(d: DadosCalendario, caminho: string, q: URLSearchParams): Resposta | undefined {
  if (caminho === "/calendario/calendarios") return { corpo: { calendarios: d.calendarios, primeiro_dia: d.primeiro_dia, ultimo_dia: d.ultimo_dia } };
  if (caminho === "/calendario/localizar") {
    const item = num(q, "item");
    if (item != null) {
      const e = d.itens.find((x) => x.id === item);
      return e ? { corpo: { calendario: e.calendario_id, dia: e.dia, item } } : naoAchou("Este evento");
    }
    const c = num(q, "conversa");
    return d.itens.some((x) => x.calendario_id === c) ? { corpo: { calendario: c, dia: null, item: null } } : naoAchou("Este evento");
  }
  if (caminho !== "/calendario/eventos") return undefined;
  const item = num(q, "item");
  const [de, ate] = item == null ? [q.get("de"), q.get("ate")] : [null, null];
  const cal = num(q, "calendario");
  const t = termoDe(q);
  const linhas = d.itens.filter(
    (x) =>
      (item == null || x.id === item) &&
      (cal == null || x.calendario_id === cal) &&
      (!t || contem(x.titulo, t) || contem(x.descricao, t) || contem(x.local, t) || contem(JSON.stringify(x.participantes), t)) &&
      (!(de || ate) || (x.dia != null && (!de || x.dia >= de) && (!ate || x.dia <= ate))),
  );
  return { corpo: { ...pagina(linhas, q, 200), marcadores: d.marcadores } };
}

// ─── Atividade ──────────────────────────────────────────────────────────────

type DadosAtividade = { itens: Registro[]; marcadores: Marcador[] };

function contar(linhas: Registro[], de: (x: Registro) => string) {
  const n = new Map<string, number>();
  for (const x of linhas) n.set(de(x), (n.get(de(x)) ?? 0) + 1);
  return [...n].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1));
}

export function atividade(d: DadosAtividade, caminho: string, q: URLSearchParams): Resposta | undefined {
  if (caminho === "/atividade/localizar") {
    const item = num(q, "item");
    if (item != null) {
      const x = d.itens.find((r) => r.id === item);
      return x ? { corpo: { item, produto: x.produto, dia: x.dia, todos: x.fora } } : naoAchou("Este registro");
    }
    const dela = d.itens.filter((r) => r.conversa_id === num(q, "conversa"));
    if (!dela.length) return naoAchou("Este registro");
    return { corpo: { item: null, produto: dela.map((r) => r.produto).sort()[0], dia: null, todos: dela.some((r) => r.fora) } };
  }
  if (caminho !== "/atividade") return undefined;
  const [produto, grupo, de, ate] = ["produto", "grupo", "de", "ate"].map((k) => q.get(k) || null);
  const t = termoDe(q);
  const grupoDe = (x: Registro) => x.grupo ?? "outra";
  const passa = (x: Registro, sem?: "produto" | "grupo" | "corte") =>
    (!produto || sem === "produto" || x.produto === produto) &&
    (!grupo || sem === "grupo" || grupoDe(x) === grupo) &&
    (sim(q, "todos") || sem === "corte" || !x.fora) &&
    (!de || (x.dia != null && x.dia >= de)) &&
    (!ate || (x.dia != null && x.dia <= ate)) &&
    (!t || contem(x.texto_busca, t)) &&
    (!sim(q, "so_lugares") || x.lugar != null);
  const p = pagina(
    d.itens.filter((x) => passa(x)),
    q,
    200,
  );
  const primeira = p.pagina === 0;
  return {
    corpo: {
      ...p,
      itens: p.itens.map(({ fora: _f, texto_busca: _t, ...x }) => x),
      produtos: primeira
        ? contar(
            d.itens.filter((x) => passa(x, "produto")),
            (x) => x.produto,
          ).map(([nome, n]) => ({ produto: nome, n }))
        : [],
      grupos: primeira
        ? contar(
            d.itens.filter((x) => passa(x, "grupo")),
            grupoDe,
          ).map(([nome, n]) => ({ grupo: nome, n }))
        : [],
      escondidos: primeira && !sim(q, "todos") ? d.itens.filter((x) => x.fora && passa(x, "corte")).length : 0,
      marcadores: d.marcadores,
    },
  };
}

// ─── Fotos ──────────────────────────────────────────────────────────────────

type DadosFotos = { filtros: { contas: { id: number | null; app: string; rotulo: string }[] }; itens: Foto[]; marcadores: Marcador[] };

export function fotos(d: DadosFotos, caminho: string, q: URLSearchParams, fuso: string): Resposta | undefined {
  if (caminho === "/fotos-acervo/filtros") return { corpo: d.filtros };
  if (caminho === "/fotos-acervo/localizar") {
    const item = num(q, "item");
    const x = d.itens.find((f) => (item != null ? f.id === item : f.conversa_id === num(q, "conversa")));
    if (!x) return naoAchou("Esta foto");
    const conta = d.filtros.contas.find((c) => c.app === x.origem && c.rotulo.endsWith(x.conta));
    return { corpo: { item: item ?? null, origem: x.origem, conta: conta?.id ?? null } };
  }
  if (caminho !== "/fotos-acervo") return undefined;
  const conta = num(q, "conta");
  const rotuloDaConta = conta == null ? null : d.filtros.contas.filter((c) => c.id === conta);
  const [origem, album, tipo, de, ate] = ["origem", "album", "tipo", "de", "ate"].map((k) => q.get(k) || null);
  const t = termoDe(q);
  let linhas = d.itens.filter((x) => {
    if (origem && x.origem !== origem) return false;
    if (rotuloDaConta && !rotuloDaConta.some((c) => c.app === x.origem && c.rotulo.endsWith(x.conta))) return false;
    if (album && !x.albuns.includes(album)) return false;
    if ((tipo === "foto" && x.tipo !== "imagem") || (tipo === "video" && x.tipo !== "video") || (tipo === "live" && !x.live)) return false;
    if (de || ate) {
      const dia = diaNoFuso(x.ts_utc, fuso);
      if (dia == null || (de && dia < de) || (ate && dia > ate)) return false;
    }
    if ((sim(q, "com_gps") && !x.gps) || sim(q, "com_lugar") || (sim(q, "apagadas") && !x.apagado)) return false;
    return !t || contem(x.nome, t);
  });
  // gravadas das mais recentes às mais antigas, sem data no fim; "antigas" inverte só as que têm data
  if (q.get("ordem") === "antigas") linhas = [...linhas.filter((x) => x.ts_utc).reverse(), ...linhas.filter((x) => !x.ts_utc).reverse()];
  const p = pagina(linhas, q, 120);
  let meses: { mes: string | null; n: number }[] = [];
  if (p.pagina === 0) {
    const n = new Map<string | null, number>();
    for (const x of linhas) n.set(x.mes, (n.get(x.mes) ?? 0) + 1);
    meses = [...n].map(([mes, total]) => ({ mes, n: total }));
  }
  return { corpo: { ...p, itens: p.itens.map(({ albuns: _a, ...x }) => x), meses, marcadores: d.marcadores } };
}

// ─── Arquivos ───────────────────────────────────────────────────────────────

type DadosArquivos = { raizes: unknown[]; itens: Arquivo[]; marcadores: Marcador[] };

const texto = (a: unknown, b: unknown) => semAcento(String(a ?? "")).localeCompare(semAcento(String(b ?? "")), "pt-BR");
function comparar(ordem: string): (a: Arquivo, b: Arquivo) => number {
  const d = ordem.startsWith("-") ? -1 : 1;
  const nuloNoFim = (k: "tamanho" | "ts_utc") => (a: Arquivo, b: Arquivo) => {
    if (a[k] == null || b[k] == null) return (a[k] == null ? 1 : 0) - (b[k] == null ? 1 : 0);
    return d * (a[k]! < b[k]! ? -1 : a[k]! > b[k]! ? 1 : 0);
  };
  const por: Record<string, (a: Arquivo, b: Arquivo) => number> = {
    nome: (a, b) => d * texto(a.nome, b.nome),
    tamanho: nuloNoFim("tamanho"),
    data: nuloNoFim("ts_utc"),
    tipo: (a, b) => d * (texto(a.tipo, b.tipo) || texto(a.ext, b.ext)),
    caminho: (a, b) => d * (texto(a.caminho, b.caminho) || texto(a.nome, b.nome)),
  };
  const f = por[ordem.replace(/^-/, "")] ?? por.nome;
  return (a, b) => f(a, b) || a.id - b.id;
}

export function arquivos(d: DadosArquivos, caminho: string, q: URLSearchParams): Resposta | undefined {
  if (caminho === "/arquivos/raizes") return { corpo: { raizes: d.raizes } };
  if (caminho === "/arquivos/localizar") {
    const item = num(q, "item");
    const x = d.itens.find((a) => (item != null ? a.id === item : a.conversa_id === num(q, "conversa")));
    return x ? { corpo: { raiz: x.raiz, caminho: x.caminho, item: item ?? null } } : naoAchou("Este arquivo");
  }
  if (caminho !== "/arquivos/pasta") return undefined;
  const raiz = q.get("raiz") ?? "";
  const daRaiz = d.itens.filter((x) => x.raiz === raiz);
  const aqui = (q.get("caminho") ?? "").replace(/\\/g, "/").replace(/^\/+|\/+$/g, "");
  const t = termoDe(q);
  const subs = new Map<string, { nome: string; caminho: string; n: number; tamanho: number }>();
  for (const x of daRaiz) {
    if (x.caminho === aqui || (aqui && !x.caminho.startsWith(aqui + "/"))) continue;
    const nome = x.caminho.slice(aqui.length).replace(/^\/+/, "").split("/", 1)[0];
    const s = subs.get(nome) ?? { nome, caminho: aqui ? `${aqui}/${nome}` : nome, n: 0, tamanho: 0 };
    s.n += 1;
    s.tamanho += x.tamanho ?? 0;
    subs.set(nome, s);
  }
  const tipo = q.get("tipo");
  const linhas = daRaiz.filter((x) => (t ? contem(x.nome, t) : x.caminho === aqui) && (!tipo || x.tipo === tipo));
  if (!daRaiz.length || (aqui && !t && !subs.size && !daRaiz.some((x) => x.caminho === aqui))) return naoAchou("Esta pasta");
  linhas.sort(comparar(q.get("ordem") ?? "nome"));
  const p = pagina(linhas, q, 100);
  return {
    corpo: {
      raiz,
      caminho: aqui,
      pastas: t ? [] : [...subs.values()].sort((a, b) => texto(a.nome, b.nome)),
      ...p,
      itens: p.itens.map(({ raiz: _r, ...x }) => x),
      busca: !!t,
      marcadores: d.marcadores,
    },
  };
}

// ─── Conteúdo repetido ──────────────────────────────────────────────────────

type Grupo = {
  sha256: string;
  item_id: number;
  nome: string | null;
  tipo: string;
  tamanho: number | null;
  padroes: { id: string }[];
  envios: number;
  sem_horario: number;
  conversas: number;
  n_contas: number;
  contas: string[];
  remetentes: string[];
  nomes_conversas: string[];
  trecho: string | null;
  primeiro: string | null;
  relevancia: number | null;
  relevancia_ia: number | null;
  anexo: { id: number } | null;
  ids: number[];
};
type DadosRepetidos = { itens: Grupo[]; linhas: Record<string, unknown[]> };

const circulacoes = (g: Grupo) => g.envios + g.sem_horario;
const ORDEM_REPETIDOS: Record<string, (g: Grupo) => number[]> = {
  n: (g) => [-circulacoes(g), -g.n_contas],
  conversas: (g) => [-g.conversas, -circulacoes(g)],
  relevancia: (g) => [-Math.max(g.relevancia || -1, g.relevancia_ia || -1), -g.envios],
  data: () => [],
};
const miudo = (g: Grupo) => g.tipo === "figurinha" || (g.tipo !== "audio" && (g.tamanho || 5120) < 5120);

export function repetidos(d: DadosRepetidos, caminho: string, q: URLSearchParams): Resposta | undefined {
  if (caminho !== "/stats/espelhos") {
    const sha = caminho.slice("/stats/espelhos/".length);
    const g = d.itens.find((x) => x.sha256 === sha);
    return g ? { corpo: { grupo: g, linha: d.linhas[sha] ?? [] } } : naoAchou("Este conteúdo");
  }
  let grupos = d.itens;
  const tipos = [...new Set(grupos.map((g) => g.tipo))].sort();
  if (q.get("ocultar_miudos") !== "false") grupos = grupos.filter((g) => !miudo(g));
  const tipo = q.get("tipo");
  if (tipo) grupos = grupos.filter((g) => g.tipo === tipo);
  const t = termoDe(q);
  if (t) grupos = grupos.filter((g) => contem([g.nome, g.sha256, g.trecho, ...g.remetentes, ...g.nomes_conversas, ...g.contas].join(" "), t));
  const contagens: Record<string, unknown> = { todos: grupos.length, tipos };
  for (const p of ["lados", "pres", "diss", "rep", "re"]) contagens[p] = grupos.filter((g) => g.padroes.some((x) => x.id === p)).length;
  const padrao = q.get("padrao");
  if (padrao) grupos = grupos.filter((g) => g.padroes.some((x) => x.id === padrao));
  const chave = ORDEM_REPETIDOS[q.get("ordem") ?? "n"] ?? ORDEM_REPETIDOS.n;
  grupos = [...grupos].sort((a, b) => {
    const [ka, kb] = [chave(a), chave(b)];
    for (let i = 0; i < ka.length; i++) if (ka[i] !== kb[i]) return ka[i] - kb[i];
    if ((a.primeiro === null) !== (b.primeiro === null)) return a.primeiro === null ? 1 : -1;
    return (a.primeiro ?? "") < (b.primeiro ?? "") ? -1 : (a.primeiro ?? "") > (b.primeiro ?? "") ? 1 : a.sha256 < b.sha256 ? -1 : 1;
  });
  const inicio = num(q, "inicio") ?? 0;
  return { corpo: { total: grupos.length, contagens, grupos: grupos.slice(inicio, inicio + (num(q, "limite") ?? 50)) } };
}

// ─── Entrada ────────────────────────────────────────────────────────────────

const PREFIXOS: [string, string][] = [
  ["/notas", "notas"],
  ["/calendario", "calendario"],
  ["/atividade", "atividade"],
  ["/fotos-acervo", "fotos"],
  ["/arquivos", "arquivos"],
  ["/participantes", "participantes"],
  ["/stats/espelhos", "espelhos"],
  ["/llm/resumo", "triagem"],
];

/** Responde as rotas das páginas de acervo; `undefined` se a rota não é delas. */
export async function responderAcervos(caminho: string, q: URLSearchParams, ctx: Contexto): Promise<Resposta | undefined> {
  const achou = PREFIXOS.find(([p]) => caminho === p || caminho.startsWith(p + "/"));
  if (!achou) return undefined;
  const nome = achou[1];
  if (!(nome in acervosDoPacote())) return undefined;
  // Miniaturas e anexos vêm por `src` e `href`: sem o roteador ligado, sairiam para um /api que o pacote não tem.
  const { meta, t } = await carregarTabela();
  usarTabela(t);
  instalarRoteadorDeMidia();
  if (caminho === "/arquivos/itens" || caminho === "/fotos-acervo/itens") {
    // O visualizador abre os itens como a Análise os abre: o detalhe sai da tabela do pacote.
    const ids = (q.get("ids") ?? "").split(",").filter((x) => /^\d+$/.test(x));
    const itens = [];
    for (const id of ids) {
      const item = await detalheDoItem(t, meta, Number(id));
      if (item) itens.push(item);
    }
    return { corpo: { itens } };
  }
  if (nome === "notas") {
    const d = await ler<DadosNotas>(nome, ctx);
    if (!d) return undefined;
    const r = notas(d, caminho, q);
    const uma = /^\/notas\/(\d+)$/.exec(caminho);
    if (uma && !r.status) await detalheDoItem(t, meta, Number(uma[1])); // registra os anexos da nota, para os links abrirem
    return r;
  }
  if (nome === "calendario") {
    const d = await ler<DadosCalendario>(nome, ctx);
    return d ? calendario(d, caminho, q) : undefined;
  }
  if (nome === "atividade") {
    const d = await ler<DadosAtividade>(nome, ctx);
    return d ? atividade(d, caminho, q) : undefined;
  }
  if (nome === "fotos") {
    const d = await ler<DadosFotos>(nome, ctx);
    const fuso = (window.K?.dados?.["/meta"] as { timezone?: string } | undefined)?.timezone ?? "America/Sao_Paulo";
    if (!d) return undefined;
    const r = fotos(d, caminho, q, fuso);
    if (r && caminho === "/fotos-acervo") {
      // Na grade, a miniatura é a imagem que a tabela do pacote tem para o item (anexo de id negativo, ver servidor/midia.ts).
      const linha = new Map(t.id.map((id, i) => [id, i]));
      const corpo = r.corpo as { itens: { id: number; anexo_id: number | null }[] };
      corpo.itens = corpo.itens.map((x) => ({ ...x, anexo_id: t.arq[linha.get(x.id) ?? -1] ? -x.id : null }));
    }
    return r;
  }
  if (nome === "participantes") {
    const d = await ler<{ itens: unknown[] }>(nome, ctx);
    return d && caminho === "/participantes" ? { corpo: d.itens } : undefined;
  }
  if (nome === "triagem") {
    const d = await ler<{ resumo: unknown }>(nome, ctx);
    return d ? { corpo: d.resumo } : undefined;
  }
  if (nome === "espelhos") {
    const d = await ler<DadosRepetidos>(nome, ctx);
    if (!d) return undefined;
    const r = repetidos(d, caminho, q);
    // A miniatura é a imagem de um dos registros na tabela do pacote; o áudio toca pelo detalhe do item, que registra o arquivo.
    const linha = new Map(t.id.map((id, i) => [id, i]));
    const comArquivo = (g: Grupo) => {
      const id = g.ids.find((x) => t.arq[linha.get(x) ?? -1]);
      return { ...g, anexo: g.anexo && id != null ? { ...g.anexo, id: -id } : null };
    };
    if (r && !r.status) {
      const corpo = r.corpo as { grupos?: Grupo[]; grupo?: Grupo };
      if (corpo.grupos) return { corpo: { ...corpo, grupos: corpo.grupos.map(comArquivo) } };
      if (corpo.grupo) {
        await detalheDoItem(t, meta, corpo.grupo.item_id);
        return { corpo: { ...corpo, grupo: comArquivo(corpo.grupo) } };
      }
    }
    return r;
  }
  const d = await ler<DadosArquivos>(nome, ctx);
  return d ? arquivos(d, caminho, q) : undefined;
}
