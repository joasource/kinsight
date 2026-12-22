// `GET /audios/facetas` sobre a tabela do pacote: as contagens da coluna esquerda, do painel Filtros e do funil das colunas
// (`FACETAS` e `_FACETAS_CABECALHO` em api/routes/audios_contagens.py). Cada campo é contado sem o próprio filtro, com todos os
// demais valendo; o valor vem como texto e a lista na ordem do servidor (mais frequentes primeiro, empate pelo valor).

import type { Facetas } from "@/api/types";
import { decisaoTriagem, foraDaTriagem, type MetaExplorador, type TabelaExplorador } from "../listas";
import { conteudoDoItem } from "./conteudo";
import { type Clausula, clausulas, passador } from "./filtros";
import { relEfetiva, tagsEfetivas, verEfetivo } from "./revisaoLocal";
import { rotulosDeFonte } from "./ids";

type Contagem = { valor: string; n: number; rotulo?: string };

/** Quantas facetas o servidor devolve nos campos de muitos valores (conversas, remetentes). */
const LIMITE_FACETA = 500;
const TITULAR = "titular";
const bool = (b: boolean) => (b ? "true" : "false");

interface Def {
  /** Os parâmetros do pedido que saem da conta deste campo (o próprio filtro dele). */
  ignorar: string[];
  /** Os valores da linha (vários nos de relação muitos-para-um; nenhum = não conta). */
  valores: (t: TabelaExplorador, meta: MetaExplorador, i: number) => string[];
}

const um = (v: string | null | undefined) => (v == null ? [] : [v]);

const DEFS: Record<string, Def> = {
  itens: {
    ignorar: ["itens", "nao_itens"],
    valores: (t, m, i) => {
      const vs = um(t.tipo[i] == null ? null : m.tipos[t.tipo[i] as number]);
      if (t.ma[i]) vs.push("midia_ausente");
      return vs;
    },
  },
  conteudo: { ignorar: ["conteudo"], valores: (t, m, i) => [conteudoDoItem(t, m, i)] },
  tag: { ignorar: ["tag", "nao_tag"], valores: (t, m, i) => tagsEfetivas(t, m, i) },
  com_tag: { ignorar: ["com_tag"], valores: (t, m, i) => [bool(tagsEfetivas(t, m, i).length > 0)] },
  categoria: { ignorar: ["categoria", "nao_categoria"], valores: (t, m, i) => t.cats[i].map((k) => m.cats[k]) },
  na_imagem: { ignorar: ["na_imagem", "nao_na_imagem"], valores: (t, m, i) => t.img[i].map((k) => m.imgs[k]) },
  categoria_gmail: { ignorar: ["categoria_gmail"], valores: (t, m, i) => um(t.cgm[i] == null ? null : m.cats_gmail?.[t.cgm[i] as number]) },
  triagem: {
    ignorar: ["triagem"],
    valores: (t, m, i) => {
      const d = decisaoTriagem(t, m, i);
      return d == null ? [] : [d < 0 ? "pendente" : m.triagens[d]];
    },
  },
  analisado: { ignorar: ["analisado"], valores: (t, _m, i) => [bool(t.rel[i] != null)] },
  llm_rel_min: { ignorar: ["llm_rel_min"], valores: (t, _m, i) => um(t.rel[i] == null ? null : String(t.rel[i])) },
  relevancia_min: { ignorar: ["relevancia_min"], valores: (t, _m, i) => um(relEfetiva(t, i) == null ? null : String(relEfetiva(t, i))) },
  verificado: { ignorar: ["verificado"], valores: (t, _m, i) => [bool(verEfetivo(t, i))] },
  tipos: { ignorar: ["tipos"], valores: (t, m, i) => um(t.tconv[i] == null ? null : m.tconvs[t.tconv[i] as number]) },
  origem: { ignorar: ["origem"], valores: (t, _m, i) => um(t.orig[i]) },
  status: { ignorar: ["status"], valores: (t, m, i) => um(t.stt[i] == null ? null : m.transcricoes[t.stt[i] as number]) },
  dia_semana: { ignorar: ["dia_semana"], valores: (t, _m, i) => (t.dsem[i] >= 0 ? [String(t.dsem[i])] : []) },
  apagado: { ignorar: ["apagado"], valores: (t, _m, i) => [bool(!!t.apag[i])] },
  so_miniatura: { ignorar: ["so_miniatura"], valores: (t, _m, i) => [bool(!!t.smb[i])] },
  com_midia: { ignorar: ["com_midia"], valores: (t, _m, i) => [bool(t.ext[i].length > 0)] },
  espelhado: { ignorar: ["espelhado"], valores: (t, _m, i) => [bool(!!t.dup[i])] },
  fora_da_triagem: { ignorar: ["fora_da_triagem"], valores: (t, _m, i) => (foraDaTriagem(t, i) ? ["true"] : []) },
  voz_remetente: { ignorar: ["voz_remetente"], valores: (t, _m, i) => um(t.vz[i] == null ? null : t.vz[i] === 1 ? "confere" : "diverge") },
};

const porFrequencia = (a: Contagem, b: Contagem) => b.n - a.n || (a.valor < b.valor ? -1 : a.valor > b.valor ? 1 : 0);

function contar(t: TabelaExplorador, meta: MetaExplorador, cl: Map<string, Clausula>, def: Def): Contagem[] {
  const passa = passador(cl, def.ignorar);
  const c = new Map<string, number>();
  for (let i = 0; i < t.n; i++) if (passa(i)) for (const v of def.valores(t, meta, i)) c.set(v, (c.get(v) ?? 0) + 1);
  return [...c].map(([valor, n]) => ({ valor, n })).sort(porFrequencia);
}

/** O nome que a interface mostra para a conversa quando o pacote não grava nome: ver `nomeConversa` em lib/format.ts. */
const rotuloConversa = (meta: MetaExplorador, id: number) => meta.conversas[String(id)] ?? `#${id}`;

function conversas(t: TabelaExplorador, meta: MetaExplorador, q: URLSearchParams, busca: string): Contagem[] {
  // Uma conta por conversa, como se só ela estivesse marcada: a cópia só some se a principal for da mesma conversa (`_faceta_conversas`).
  const sem = new URLSearchParams(q);
  sem.delete("conversas");
  sem.set("duplicatas_na_conversa", "1");
  const passa = passador(clausulas(sem, t, meta));
  const termo = busca.toLowerCase();
  const c = new Map<number, number>();
  for (let i = 0; i < t.n; i++) if (passa(i)) c.set(t.conv[i], (c.get(t.conv[i]) ?? 0) + 1);
  return [...c]
    .filter(([id]) => !termo || rotuloConversa(meta, id).toLowerCase().includes(termo))
    .sort((a, b) => b[1] - a[1] || a[0] - b[0])
    .map(([id, n]) => ({ valor: String(id), rotulo: rotuloConversa(meta, id), n }));
}

function remetentes(t: TabelaExplorador, meta: MetaExplorador, q: URLSearchParams, busca: string): Contagem[] {
  const passa = passador(clausulas(q, t, meta), ["remetentes", "com_remetente"]);
  const termo = busca.toLowerCase();
  const c = new Map<string, number>();
  for (let i = 0; i < t.n; i++) {
    if (!passa(i)) continue;
    const chave = t.tit[i] ? TITULAR : t.de[i] != null ? meta.remetentes[t.de[i] as number] : null;
    if (chave !== null) c.set(chave, (c.get(chave) ?? 0) + 1);
  }
  return [...c]
    .filter(([k]) => !termo || (k === TITULAR ? "titular da conta" : k).toLowerCase().includes(termo))
    .sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1))
    .map(([valor, n]) => ({ valor, rotulo: valor === TITULAR ? "Titular da conta" : valor, n }));
}

/** Uma conta por fonte, como se só ela estivesse marcada (a cópia só some se a principal for dessa fonte), só as que têm item, mais frequentes primeiro. */
function fontes(t: TabelaExplorador, meta: MetaExplorador, q: URLSearchParams): Contagem[] {
  const ids = [
    ...new Set([
      ...(meta.fontes_ids ?? rotulosDeFonte(meta).map((_, k) => k + 1)),
      ...(q.get("fontes") ?? "").split(",").flatMap((x) => (/^\d+$/.test(x.trim()) ? [Number(x)] : [])),
    ]),
  ];
  const saida: Contagem[] = [];
  for (const id of ids) {
    const um = new URLSearchParams(q);
    um.set("fontes", String(id));
    const passa = passador(clausulas(um, t, meta));
    let n = 0;
    for (let i = 0; i < t.n; i++) if (passa(i)) n++;
    if (n) saida.push({ valor: String(id), n });
  }
  return saida.sort((a, b) => b.n - a.n);
}

/** Itens por mês (sem o filtro de período), do mais recente ao mais antigo, só os meses com item. */
function meses(t: TabelaExplorador, meta: MetaExplorador, q: URLSearchParams): Contagem[] {
  const passa = passador(clausulas(q, t, meta), ["de", "ate"]);
  const c = new Map<string, number>();
  for (let i = 0; i < t.n; i++) if (t.ts[i] && passa(i)) c.set(t.ts[i].slice(0, 7), (c.get(t.ts[i].slice(0, 7)) ?? 0) + 1);
  return [...c].sort((a, b) => (a[0] < b[0] ? 1 : -1)).map(([valor, n]) => ({ valor, n }));
}

const CABECALHO: Record<string, (t: TabelaExplorador, meta: MetaExplorador, q: URLSearchParams, busca: string) => Contagem[]> = {
  conversas,
  remetentes,
  mes: (t, m, q) => meses(t, m, q),
  fontes: (t, m, q) => fontes(t, m, q),
};

export const NOMES_DE_FACETA = [...Object.keys(DEFS), ...Object.keys(CABECALHO)];

/** `GET /audios/facetas?campos=a,b&busca=`: sem `campos`, só os campos comuns (como o servidor). */
export function facetasDoFiltro(t: TabelaExplorador, meta: MetaExplorador, q: URLSearchParams): Facetas {
  const cl = clausulas(q, t, meta);
  const pedidos = (q.get("campos") ? q.get("campos")!.split(",") : ["fontes", ...Object.keys(DEFS)]).filter((c) => NOMES_DE_FACETA.includes(c));
  const busca = (q.get("busca") ?? "").trim();
  const campos: Record<string, Contagem[]> = {};
  const limitados: string[] = [];
  for (const nome of pedidos) {
    const lista = nome in CABECALHO ? CABECALHO[nome](t, meta, q, busca) : contar(t, meta, cl, DEFS[nome]);
    if (nome in CABECALHO && lista.length > LIMITE_FACETA) {
      campos[nome] = lista.slice(0, LIMITE_FACETA);
      limitados.push(nome);
    } else campos[nome] = lista;
  }
  return { campos, sem_busca: false, limitados } as Facetas;
}

/** A ordem fixa das categorias da IA de visão (`midia.CATEGORIAS` no servidor); as desconhecidas vão ao fim. */
const ORDEM_VISAO = [
  "documento_pessoal",
  "comprovante_financeiro",
  "dinheiro",
  "arma",
  "droga",
  "veiculo",
  "placa",
  "nudez",
  "pessoa",
  "local",
  "conversa",
  "outro",
];

/** `GET /audios/na-imagem`: itens por categoria vista na mídia (sem o próprio filtro) e quantos ainda estão fora da Triagem. */
export function naImagemDoFiltro(t: TabelaExplorador, meta: MetaExplorador, q: URLSearchParams) {
  const passa = passador(clausulas(q, t, meta), ["na_imagem", "nao_na_imagem"]);
  const n = new Map<string, { n: number; fora: number }>();
  for (let i = 0; i < t.n; i++) {
    if (!passa(i)) continue;
    for (const k of new Set(t.img[i])) {
      const c = n.get(meta.imgs[k]) ?? { n: 0, fora: 0 };
      c.n++;
      if (foraDaTriagem(t, i)) c.fora++;
      n.set(meta.imgs[k], c);
    }
  }
  const ordem = (c: string) => (ORDEM_VISAO.includes(c) ? ORDEM_VISAO.indexOf(c) : ORDEM_VISAO.length);
  return {
    categorias: [...n].sort((a, b) => ordem(a[0]) - ordem(b[0])).map(([categoria, v]) => ({ categoria, n: v.n, fora_da_triagem: v.fora })),
  };
}
