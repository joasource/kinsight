// Os filtros da URL (`?tipos=…&tag=…`, os mesmos que a API recebe) como condições sobre a tabela do pacote. Espelha
// `Filtros.sql` (src/kinsight/query.py) condição a condição: cada parâmetro é uma cláusula própria, de modo que as contagens de
// uma faceta possam "ignorar o próprio filtro", como o servidor faz com `replace(f, campo=vazio)`.
//
// Parâmetro sem dado no pacote (`origem`, `localizado`, `duplicatas`): a cláusula
// deixa tudo passar (nunca esconde item por um dado que o pacote não tem); o mapa de paridade marca cada um como C, com a etapa
// em que o dado entra. Valor que o servidor recusaria (número que não é número, lista vazia) é ignorado, como lá.

import { celulaNaRotina, lerRotina } from "@/lib/rotina";
import { casaTexto, foraDaTriagem, type MetaExplorador, type TabelaExplorador } from "../listas";
import { chaveMascara, normalizarHash } from "../mascarasItens";
import { relEfetiva, tagsEfetivas, verEfetivo } from "./revisaoLocal";
import { transcricaoEscrita } from "./transcricoesLocais";
import { conteudoDoItem } from "./conteudo";
import { idDaFonte } from "./ids";
import { notasDoFiltro } from "../aoVivo";

export type Clausula = (i: number) => boolean;
const TODOS: Clausula = () => true;

const lista = (v: string | null) =>
  (v ?? "")
    .split(",")
    .map((x) => x.trim())
    .filter(Boolean);
const inteiros = (v: string | null) =>
  lista(v)
    .filter((x) => /^\d+$/.test(x))
    .map(Number);
const inteiro = (v: string | null): number | null => (v !== null && /^-?\d+$/.test(v.trim()) ? Number(v) : null);
const logico = (v: string | null): boolean | null => (v === null || v.trim() === "" ? null : ["1", "true", "sim"].includes(v.trim().toLowerCase()));
const numero = (v: string | null): number | null => (v !== null && v.trim() !== "" && Number.isFinite(Number(v)) ? Number(v) : null);

/** Parâmetros que viram cláusula (os que existem em `_PARAMETROS` do servidor, mais `duplicatas` e `combinado`, tratados à parte). */
export const PARAMETROS = [
  "contas",
  "conversas",
  "fontes",
  "tipos",
  "itens",
  "conteudo",
  "na_imagem",
  "status",
  "origem",
  "de",
  "ate",
  "q",
  "tag",
  "sha256",
  "categoria",
  "triagem",
  "voz_remetente",
  "remetentes",
  "com_remetente",
  "com_tag",
  "com_relevancia",
  "dur_min",
  "dur_max",
  "relevancia_min",
  "hora_de",
  "hora_ate",
  "dia_semana",
  "rotina",
  "llm_rel_min",
  "entidade",
  "identificador",
  "espelhado",
  "localizado",
  "verificado",
  "analisado",
  "com_midia",
  "apagado",
  "so_miniatura",
  "transcricao_manual",
  "fora_da_triagem",
  "categoria_gmail",
  "compartilhado",
  "atividade",
  "lugar_consultado",
  "e_na_imagem",
  "nao_na_imagem",
  "e_categoria",
  "nao_categoria",
  "e_tag",
  "nao_tag",
  "nao_itens",
  "rostos",
  "e_rostos",
] as const;
export type Parametro = (typeof PARAMETROS)[number];

/** Os parâmetros que o pacote ainda não consegue aplicar por falta de dado: passam tudo (etapa 8 traz o dado; pessoa, identificador,
 * hash e texto, que vêm por máscara lida antes de filtrar: `mascaras.ts`). */
export const SEM_DADO: readonly Parametro[] = [];

type Fabrica = (v: string, t: TabelaExplorador, meta: MetaExplorador) => Clausula | null;

const FABRICAS: Record<Parametro, Fabrica> = {
  // Filtro por rosto: os ids são de buscas feitas nesta sessão no servidor local (aoVivo.ts); "ao menos um" e "todos" juntos
  // valem como no servidor (basta ter um dos `rostos` e todos os `e_rostos`).
  rostos: (v, t) => {
    const notas = notasDoFiltro(inteiros(v), []);
    return (i) => notas.has(t.id[i]);
  },
  e_rostos: (v, t) => {
    const notas = notasDoFiltro([], inteiros(v));
    return (i) => notas.has(t.id[i]);
  },
  contas: (v, t) => {
    const ids = inteiros(v);
    return ids.length ? (i) => t.conta[i] != null && ids.includes((t.conta[i] as number) + 1) : null;
  },
  conversas: (v, t) => {
    const ids = inteiros(v);
    return ids.length ? (i) => ids.includes(t.conv[i]) : null;
  },
  fontes: (v, t, m) => {
    const ids = inteiros(v);
    return ids.length ? (i) => ids.includes(idDaFonte(m, t.fonte[i])) : null;
  },
  tipos: (v, t, m) => {
    const tipos = lista(v);
    // Coluna omitida (uma só espécie de conversa no pacote): não há como separar, passa tudo.
    return tipos.length && m.tconvs.length ? (i) => t.tconv[i] != null && tipos.includes(m.tconvs[t.tconv[i] as number]) : null;
  },
  itens: (v, t, m) => {
    const tipos = lista(v);
    if (!tipos.length) return null;
    const querMa = tipos.includes("midia_ausente");
    const reais = tipos.filter((x) => x !== "midia_ausente");
    return (i) => (querMa && !!t.ma[i]) || (reais.length > 0 && t.tipo[i] != null && reais.includes(m.tipos[t.tipo[i] as number]));
  },
  conteudo: (v, t, m) => {
    const c = lista(v);
    return c.length ? (i) => c.includes(conteudoDoItem(t, m, i)) : null;
  },
  na_imagem: (v, t, m) => {
    const cats = lista(v);
    return cats.length ? (i) => t.img[i].some((k) => cats.includes(m.imgs[k])) : null;
  },
  // E: cada valor tem que estar no item; NÃO: nenhum deles (item sem o dado passa), como no servidor.
  e_na_imagem: (v, t, m) => {
    const cats = lista(v);
    return cats.length ? (i) => cats.every((c) => t.img[i].some((k) => m.imgs[k] === c)) : null;
  },
  nao_na_imagem: (v, t, m) => {
    const cats = lista(v);
    return cats.length ? (i) => !t.img[i].some((k) => cats.includes(m.imgs[k])) : null;
  },
  e_categoria: (v, t, m) => {
    const cats = lista(v);
    return cats.length ? (i) => cats.every((c) => t.cats[i].some((k) => m.cats[k] === c)) : null;
  },
  nao_categoria: (v, t, m) => {
    const cats = lista(v);
    return cats.length ? (i) => !t.cats[i].some((k) => cats.includes(m.cats[k])) : null;
  },
  e_tag: (v, t, m) => {
    const nomes = lista(v);
    return nomes.length
      ? (i) => {
          const tem = tagsEfetivas(t, m, i);
          return nomes.every((n) => tem.includes(n));
        }
      : null;
  },
  nao_tag: (v, t, m) => {
    const nomes = lista(v);
    return nomes.length ? (i) => !tagsEfetivas(t, m, i).some((n) => nomes.includes(n)) : null;
  },
  nao_itens: (v, t, m) => {
    const tipos = lista(v);
    if (!tipos.length) return null;
    const semMa = tipos.includes("midia_ausente");
    const reais = tipos.filter((x) => x !== "midia_ausente");
    return (i) => !((semMa && !!t.ma[i]) || (reais.length > 0 && t.tipo[i] != null && reais.includes(m.tipos[t.tipo[i] as number])));
  },
  status: (v, t, m) => {
    const st = lista(v);
    return st.length && m.transcricoes.length ? (i) => t.stt[i] != null && st.includes(m.transcricoes[t.stt[i] as number]) : null;
  },
  // Origem do item e "localizado": só em pacote da etapa 8 (`t.com8`); no anterior não há o dado e nada é escondido.
  origem: (v, t, m) => {
    const o = lista(v);
    return o.length && t.com8 ? (i) => t.org[i] != null && o.includes((m.origens ?? [])[t.org[i] as number]) : null;
  },
  de: (v, t) => (/^\d{4}-\d{2}-\d{2}$/.test(v) ? (i) => !!t.ts[i] && t.ts[i] >= `${v} 00:00:00` : null),
  ate: (v, t) => (/^\d{4}-\d{2}-\d{2}$/.test(v) ? (i) => !!t.ts[i] && t.ts[i] <= `${v} 23:59:59` : null),
  q: (v, t) => {
    const termo = v.trim(); // bruto: `NÃO` em maiúsculas é operador (lib/busca.ts)
    // Com a máscara do texto (`mascaras.ts`) a busca vale para todo o texto do item; sem índice no pacote, o plano B do registro (prévia, remetente e conversa).
    return termo ? (i) => casaTexto(t, i, termo) : null;
  },
  tag: (v, t, m) => {
    const nomes = lista(v);
    return nomes.length ? (i) => tagsEfetivas(t, m, i).some((n) => nomes.includes(n)) : null;
  },
  sha256: (v, t) => {
    const h = normalizarHash(v);
    return h ? (i) => t.mascarasItens.get(chaveMascara.sha(h))?.[i] === 1 : null;
  },
  categoria: (v, t, m) => {
    const cats = lista(v);
    return cats.length ? (i) => t.cats[i].some((k) => cats.includes(m.cats[k])) : null;
  },
  triagem: (v, t, m) => {
    const dec = lista(v);
    if (!dec.length) return null;
    return (i) => {
      if (t.rel[i] == null) return false; // sem análise da IA não tem decisão (nem "pendente")
      const d = t.tri[i];
      return d == null ? dec.includes("pendente") : dec.includes(m.triagens[d]);
    };
  },
  voz_remetente: (v, t) => (v === "confere" || v === "diverge" ? (i) => t.vz[i] === (v === "confere" ? 1 : 2) : null),
  remetentes: (v, t, m) => {
    const chaves = lista(v);
    if (!chaves.length) return null;
    // O pacote não grava a chave bruta do remetente: vale o rótulo (a mesma chave que as facetas devolvem).
    return (i) => (t.tit[i] ? chaves.includes("titular") : t.de[i] != null && chaves.includes(m.remetentes[t.de[i] as number]));
  },
  com_remetente: (v, t) => {
    const b = logico(v);
    return b === null ? null : (i) => (!!t.tit[i] || t.de[i] != null) === b;
  },
  com_tag: (v, t, m) => {
    const b = logico(v);
    return b === null ? null : (i) => tagsEfetivas(t, m, i).length > 0 === b;
  },
  com_relevancia: (v, t) => {
    const b = logico(v);
    return b === null ? null : (i) => (relEfetiva(t, i) != null) === b;
  },
  dur_min: (v, t) => {
    const n = numero(v);
    return n === null ? null : (i) => t.dur[i] != null && (t.dur[i] as number) >= n;
  },
  dur_max: (v, t) => {
    const n = numero(v);
    return n === null ? null : (i) => t.dur[i] != null && (t.dur[i] as number) <= n;
  },
  relevancia_min: (v, t) => {
    const n = inteiro(v);
    return n === null ? null : (i) => (relEfetiva(t, i) ?? -1) >= n;
  },
  // hora_de e hora_ate se juntam (de 22 a 5 vira a meia-noite): tratados em `clausulas`.
  hora_de: () => null,
  hora_ate: () => null,
  dia_semana: (v, t) => {
    const dias = inteiros(v).filter((d) => d <= 6);
    return dias.length ? (i) => t.dsem[i] >= 0 && dias.includes(t.dsem[i]) : null;
  },
  // Vários retângulos dia × hora do mapa da Rotina: qualquer um deles (sem data, fica de fora).
  rotina: (v, t) => {
    const rs = lerRotina(v);
    return rs.length ? (i) => t.dsem[i] >= 0 && t.hora[i] >= 0 && celulaNaRotina(t.dsem[i], t.hora[i], rs) : null;
  },
  llm_rel_min: (v, t) => {
    const n = inteiro(v);
    return n === null ? null : (i) => t.rel[i] != null && (t.rel[i] as number) >= n;
  },
  entidade: (v, t) => {
    const id = inteiro(v);
    return id === null ? null : (i) => t.mascarasItens.get(chaveMascara.pessoa(id))?.[i] === 1;
  },
  identificador: (v, t) => (v.includes(":") ? (i) => t.mascarasItens.get(chaveMascara.identificador(v))?.[i] === 1 : null),
  // O pacote grava se o arquivo aparece em mais de um item (`dup`, de `n_ocorrencias > 1`).
  espelhado: (v, t) => {
    const b = logico(v);
    return b === null ? null : (i) => !!t.dup[i] === b;
  },
  localizado: (v, t) => {
    const b = logico(v);
    return b === null || !t.com8 ? null : (i) => !!t.loc[i] === b;
  },
  verificado: (v, t) => {
    const b = logico(v);
    return b === null ? null : (i) => verEfetivo(t, i) === b;
  },
  analisado: (v, t) => {
    const b = logico(v);
    return b === null ? null : (i) => (t.rel[i] != null) === b;
  },
  com_midia: (v, t) => {
    const b = logico(v);
    return b === null ? null : (i) => t.ext[i].length > 0 === b;
  },
  apagado: (v, t) => {
    const b = logico(v);
    return b === null ? null : (i) => !!t.apag[i] === b;
  },
  so_miniatura: (v, t) => {
    const b = logico(v);
    return b === null ? null : (i) => !!t.smb[i] === b;
  },
  transcricao_manual: (v, t) => {
    const b = logico(v);
    return b === null ? null : (i) => (t.tipo[i] != null && transcricaoEscrita(t.id[i]) !== null) === b;
  },
  fora_da_triagem: (v, t) => (logico(v) ? (i) => foraDaTriagem(t, i) : null),
  // Retorno do Google: sem os detalhes no pacote (camada "origem" fora, ou pacote anterior) não há o dado e nada é escondido.
  categoria_gmail: (v, t, m) => {
    const cats = lista(v);
    if (!cats.length || !m.com_det) return null;
    const enviados = cats.includes("Enviados");
    return (i) =>
      (t.cgm[i] != null && cats.includes((m.cats_gmail ?? [])[t.cgm[i] as number])) ||
      (enviados &&
        !!t.tit[i] &&
        t.app[i] != null &&
        m.apps[t.app[i] as number] === "email" &&
        t.org[i] != null &&
        m.origens?.[t.org[i] as number] === "google");
  },
  compartilhado: (v, t, m) => {
    const b = logico(v);
    return b === null || !m.com_det ? null : (i) => !!t.comp[i] === b;
  },
  atividade: (v, t, m) => {
    const grupos = lista(v);
    return grupos.length && m.com_det ? (i) => t.ativ[i] != null && grupos.includes((m.atividades ?? [])[t.ativ[i] as number]) : null;
  },
  lugar_consultado: (v, t, m) => {
    const b = logico(v);
    return b === null || !m.com_det ? null : (i) => !!t.lug[i] === b;
  },
};

/** A faixa de hora (de/até, 0 a 23); `de` maior que `até` atravessa a meia-noite. Sem data, fica de fora. */
function faixaDeHora(q: URLSearchParams, t: TabelaExplorador): Clausula | null {
  const de = inteiro(q.get("hora_de"));
  const ate = inteiro(q.get("hora_ate"));
  if (de === null && ate === null) return null;
  return (i) => {
    const h = t.hora[i];
    if (h < 0) return false;
    if (de !== null && ate !== null && de > ate) return h >= de || h <= ate;
    return (de === null || h >= de) && (ate === null || h <= ate);
  };
}

/** O filtro combinado: grupo `{o: "e"|"ou", i: [...]}` ou bloco `{f: {parâmetros da URL}}`; qualquer nó pode ser `n: 1` (NÃO). */
export type NoCombinado = { f: Record<string, string>; r?: string; n?: number } | { o: "e" | "ou"; i: NoCombinado[]; n?: number };

export class CombinadoInvalido extends Error {}

const MAX_BLOCOS = 20;
const MAX_NIVEIS = 3;
const MAX_TEXTO = 12000;

/** O combinado da URL (JSON) conferido como `ler_combinado` do servidor: limites de blocos e níveis e formato dos nós. */
export function lerCombinado(texto: string): NoCombinado {
  if (texto.length > MAX_TEXTO) throw new CombinadoInvalido("Filtro combinado grande demais.");
  let no: unknown;
  try {
    no = JSON.parse(texto);
  } catch {
    throw new CombinadoInvalido("Filtro combinado não é um JSON válido.");
  }
  let blocos = 0;
  const ver = (n: unknown, nivel: number): NoCombinado => {
    if (typeof n !== "object" || n === null || Array.isArray(n)) throw new CombinadoInvalido("Expressão mal formada.");
    const o = n as Record<string, unknown>;
    const nao = o.n ? { n: 1 } : {};
    if ("f" in o) {
      if (++blocos > MAX_BLOCOS) throw new CombinadoInvalido(`Blocos demais (máximo ${MAX_BLOCOS}).`);
      if (typeof o.f !== "object" || o.f === null || Array.isArray(o.f) || !Object.keys(o.f).length) throw new CombinadoInvalido("Bloco sem filtros.");
      const f = Object.fromEntries(
        Object.entries(o.f as Record<string, unknown>)
          .map(([k, v]) => [k, String(v).trim()])
          .filter(([, v]) => v !== ""),
      );
      if (!Object.keys(f).length) throw new CombinadoInvalido("Bloco sem filtros.");
      return { f, ...(typeof o.r === "string" && o.r ? { r: o.r } : {}), ...nao };
    }
    if ((o.o !== "e" && o.o !== "ou") || !Array.isArray(o.i)) throw new CombinadoInvalido("Grupo mal formado (precisa de o = e|ou e da lista i).");
    if (nivel > MAX_NIVEIS) throw new CombinadoInvalido(`Grupos dentro de grupos demais (máximo ${MAX_NIVEIS} níveis).`);
    if (!o.i.length) throw new CombinadoInvalido("Grupo vazio.");
    return { o: o.o, i: o.i.map((x) => ver(x, nivel + 1)), ...nao };
  };
  return ver(no, 1);
}

/** Os blocos (folhas) da expressão, na ordem em que aparecem. */
export const blocosDoCombinado = (no: NoCombinado): { f: Record<string, string> }[] => ("f" in no ? [no] : no.i.flatMap(blocosDoCombinado));

/** A expressão como condição da linha: o bloco é o conjunto dos filtros comuns dele; o NÃO nega (o que não tem dado passa). */
export function compilarCombinado(no: NoCombinado, t: TabelaExplorador, meta: MetaExplorador): Clausula {
  let c: Clausula;
  if ("f" in no) c = passador(clausulas(new URLSearchParams(no.f), t, meta, true));
  else {
    const partes = no.i.map((x) => compilarCombinado(x, t, meta));
    c = no.o === "e" ? (i) => partes.every((p) => p(i)) : (i) => partes.some((p) => p(i));
  }
  return no.n ? (i) => !c(i) : c;
}

/** Duplicatas (a mesma mensagem registrada por mais de uma fonte): `ocultar` (o padrão da API) esconde a cópia cuja principal também está no
 * resultado possível (na conversa e nas fontes escolhidas, se há filtro delas); `so` mostra só as cópias; `todas` não mexe. `naConversa` é a
 * contagem das conversas: a principal tem de ser da mesma conversa da cópia (a regra de `_faceta_conversas` do servidor). */
function duplicatas(q: URLSearchParams, t: TabelaExplorador, meta: MetaExplorador, padrao: string | null): Clausula | null {
  if (!t.com8) return null; // pacote sem a coluna de cópia: nada a esconder
  const modo = q.get("duplicatas") ?? padrao;
  if (modo === "so") return (i) => t.dpd[i] != null;
  if (modo !== "ocultar") return null;
  const linha = new Map(t.id.map((id, i) => [id, i]));
  const conversas = inteiros(q.get("conversas"));
  const fontes = inteiros(q.get("fontes"));
  const mesma = q.get("duplicatas_na_conversa") === "1";
  // A principal só esconde a cópia se também tiver o hash pedido (a regra do servidor): se só a cópia o tem, sumiria.
  const hash = normalizarHash(q.get("sha256") ?? "");
  const comHash = hash ? t.mascarasItens.get(chaveMascara.sha(hash)) : null;
  return (i) => {
    const p = t.dpd[i] == null ? undefined : linha.get(t.dpd[i] as number);
    if (p === undefined) return true; // não é cópia, ou a principal ficou fora do pacote: a cópia é o único registro
    if (hash && comHash?.[p] !== 1) return true;
    if (mesma && t.conv[p] !== t.conv[i]) return true;
    if (conversas.length && !conversas.includes(t.conv[p])) return true;
    if (fontes.length && !fontes.includes(idDaFonte(meta, t.fonte[p]))) return true;
    return false;
  };
}

/** As cláusulas ativas do pedido, por parâmetro (`combinado` incluso: o filtro combinado da URL, que soma com E aos demais). `folha`: o pedido é
 * de um bloco do combinado ou da contagem "só o combinado", onde `duplicatas` não tem padrão (só `so` vale). */
export function clausulas(q: URLSearchParams, t: TabelaExplorador, meta: MetaExplorador, folha = false): Map<string, Clausula> {
  const r = new Map<string, Clausula>();
  for (const p of PARAMETROS) {
    const v = q.get(p);
    if (v === null || v.trim() === "") continue;
    const c = FABRICAS[p](v.trim(), t, meta);
    if (c) r.set(p, c);
  }
  const hora = faixaDeHora(q, t);
  if (hora) r.set("hora", hora);
  const dup = duplicatas(q, t, meta, folha ? null : "ocultar");
  if (dup) r.set("duplicatas", dup);
  const combinado = q.get("combinado");
  if (combinado && combinado.trim()) r.set("combinado", compilarCombinado(lerCombinado(combinado), t, meta));
  return r;
}

/** Os parâmetros que, ignorados, tiram a cláusula de uma faceta (`hora_de`/`hora_ate` são a mesma cláusula `hora`). */
export const CLAUSULA_DE: Record<string, string> = { hora_de: "hora", hora_ate: "hora" };

/** A linha passa em todas as cláusulas menos nas de `ignorar`. */
export function passador(cl: Map<string, Clausula>, ignorar: readonly string[] = []): Clausula {
  const ativas = [...cl].filter(([k]) => !ignorar.includes(k)).map(([, c]) => c);
  return ativas.length ? (i) => ativas.every((c) => c(i)) : TODOS;
}

/** As linhas que passam, na ordem da tabela. */
export function linhasDoFiltro(cl: Map<string, Clausula>, n: number): number[] {
  const passa = passador(cl);
  const r: number[] = [];
  for (let i = 0; i < n; i++) if (passa(i)) r.push(i);
  return r;
}
