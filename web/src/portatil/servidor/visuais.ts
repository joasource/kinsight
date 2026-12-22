// `/audios/rotina`, `/audios/linha-tempo` e `/momento` sobre a tabela do pacote (`rotina`, `linha_tempo` e `em_volta` do servidor).
// O dia e a hora vêm das colunas da tabela (`dsem`, `hora`, calculadas do horário local gravado); os intervalos da linha do tempo
// são contados no calendário local, com o mesmo corte do servidor (a semana começa na segunda-feira).

import { api } from "@/api/client";
import type { Momento } from "@/api/types";
import { LIMITE } from "../momento";
import type { MetaExplorador, TabelaExplorador } from "../listas";
import { type DadosMomento, emVolta, indiceDoItem, somarSegundos } from "../momento";
import { epochDeLocal, ingenuo, localDeIngenuo } from "./fuso";
import { clausulas, passador } from "./filtros";
import { itemDaLinha } from "./itens";
import { idDaFonte } from "./ids";

type Grade = number[][];
const vazia = (): Grade => Array.from({ length: 7 }, () => Array<number>(24).fill(0));

/** Itens por dia da semana (0 = domingo) e hora, no total e por fonte, sem os filtros de dia e hora. */
export function rotinaDoFiltro(t: TabelaExplorador, meta: MetaExplorador, q: URLSearchParams) {
  const passa = passador(clausulas(q, t, meta), ["dia_semana", "hora", "rotina"]);
  const grade = vazia();
  const porFonte = new Map<number, Grade>();
  let semData = 0;
  for (let i = 0; i < t.n; i++) {
    if (!passa(i)) continue;
    if (t.dsem[i] < 0 || t.hora[i] < 0) {
      semData++;
      continue;
    }
    grade[t.dsem[i]][t.hora[i]]++;
    const f = idDaFonte(meta, t.fonte[i]);
    if (!porFonte.has(f)) porFonte.set(f, vazia());
    porFonte.get(f)![t.dsem[i]][t.hora[i]]++;
  }
  return {
    grade,
    fontes: [...porFonte].sort((a, b) => a[0] - b[0]).map(([fonte, g]) => ({ fonte, grade: g })),
    total: grade.reduce((s, l) => s + l.reduce((a, b) => a + b, 0), 0),
    sem_data: semData,
    sem_busca: false,
  };
}

type Gran = "hora" | "dia" | "semana" | "mes";
const GRANULARIDADES: Gran[] = ["hora", "dia", "semana", "mes"];
const LIMITE_INTERVALOS = 3000;
const DIA = 86400;

const granularidadeAuto = (tmin: number, tmax: number): Gran => {
  const dias = (tmax - tmin) / DIA;
  return dias <= 3 ? "hora" : dias <= 120 ? "dia" : dias <= 730 ? "semana" : "mes";
};

/** Começo de cada intervalo (calendário local, em segundos "ingênuos") e o primeiro e o último dia que ele cobre. */
function intervalos(tmin: number, tmax: number, gran: Gran): { ini: number; de: string; ate: string }[] {
  const d0 = new Date(tmin * 1000);
  let ini = Date.UTC(d0.getUTCFullYear(), d0.getUTCMonth(), d0.getUTCDate(), gran === "hora" ? d0.getUTCHours() : 0) / 1000;
  if (gran === "semana")
    ini -= ((new Date(ini * 1000).getUTCDay() + 6) % 7) * DIA; // a semana começa na segunda
  else if (gran === "mes") ini = Date.UTC(d0.getUTCFullYear(), d0.getUTCMonth(), 1) / 1000;
  const dia = (s: number) => localDeIngenuo(s).slice(0, 10);
  const saida: { ini: number; de: string; ate: string }[] = [];
  while (ini <= tmax) {
    let prox: number;
    if (gran === "hora") {
      prox = ini + 3600;
      saida.push({ ini, de: dia(ini), ate: dia(ini) });
    } else {
      if (gran === "mes") {
        const m = new Date((ini + 32 * DIA) * 1000);
        prox = Date.UTC(m.getUTCFullYear(), m.getUTCMonth(), 1) / 1000;
      } else prox = ini + (gran === "semana" ? 7 : 1) * DIA;
      saida.push({ ini, de: dia(ini), ate: dia(prox - DIA) });
    }
    ini = prox;
  }
  return saida;
}

/** Itens por intervalo de tempo (sem o filtro de período), por tipo de item ou por fonte; os intervalos vão do primeiro ao último item. */
export function linhaDoTempoDoFiltro(t: TabelaExplorador, meta: MetaExplorador, q: URLSearchParams, tz: string) {
  const passa = passador(clausulas(q, t, meta), ["de", "ate"]);
  const serie = q.get("serie") === "fonte" ? "fonte" : "tipo";
  const pedida = q.get("granularidade") ?? "auto";
  const datados: { s: number; k: string }[] = [];
  let semData = 0;
  for (let i = 0; i < t.n; i++) {
    if (!passa(i)) continue;
    const s = t.ts[i] ? ingenuo(t.ts[i]) : null;
    if (s === null) {
      semData++;
      continue;
    }
    datados.push({ s, k: serie === "fonte" ? String(idDaFonte(meta, t.fonte[i])) : t.tipo[i] == null ? "outro" : meta.tipos[t.tipo[i] as number] });
  }
  const base = { serie, total: datados.length, sem_data: semData, sem_busca: false };
  if (!datados.length) return { ...base, intervalos: [], granularidade: (pedida === "auto" ? "dia" : pedida) as Gran };
  const tmin = Math.min(...datados.map((d) => d.s));
  const tmax = Math.max(...datados.map((d) => d.s));
  let gran: Gran = GRANULARIDADES.includes(pedida as Gran) ? (pedida as Gran) : granularidadeAuto(tmin, tmax);
  let blocos = intervalos(tmin, tmax, gran);
  while (blocos.length > LIMITE_INTERVALOS && gran !== "mes") {
    gran = GRANULARIDADES[GRANULARIDADES.indexOf(gran) + 1];
    blocos = intervalos(tmin, tmax, gran);
  }
  const series = blocos.map(() => new Map<string, number>());
  const bordas = blocos.map((b) => b.ini);
  for (const { s, k } of datados) {
    let a = 0;
    let b = bordas.length;
    while (a < b) {
      const m = (a + b) >> 1;
      if (bordas[m] <= s) a = m + 1;
      else b = m;
    }
    series[a - 1].set(k, (series[a - 1].get(k) ?? 0) + 1);
  }
  return {
    ...base,
    granularidade: gran,
    intervalos: blocos.map((b, i) => {
      const local = localDeIngenuo(b.ini);
      return {
        inicio: `${local.slice(0, 10)}T${local.slice(11, 16)}`,
        t: epochDeLocal(local, tz) as number,
        de: b.de,
        ate: b.ate,
        n: [...series[i].values()].reduce((x, y) => x + y, 0),
        series: Object.fromEntries(series[i]),
      };
    }),
  };
}

/** `/portatil/acessos` (export/portatil/cruzamento.py): os acessos em ordem de horário e id, com o instante à parte. */
interface DadosAcessos {
  ep: number[];
  linhas: Momento["acessos"];
}

/** Os acessos às contas dentro do intervalo (as duas pontas inclusive, como no servidor). Pacote sem eles: nenhum. */
async function acessosNoIntervalo(de: number | null, ate: number | null): Promise<Pick<Momento, "acessos" | "total_acessos">> {
  const nada = { acessos: [], total_acessos: 0 };
  // Só pede o que o pacote traz: o pedido de uma chave ausente é registrado como dado faltando.
  const k = (window as { K?: { dados: object; carga?: Record<string, string> } }).K;
  if (de === null || ate === null || (k && !("/portatil/acessos" in k.dados) && !k.carga?.["/portatil/acessos"])) return nada;
  const d = await api.get<DadosAcessos>("/portatil/acessos").catch(() => null);
  if (!d) return nada;
  const dentro = d.linhas.filter((_, k) => d.ep[k] >= de && d.ep[k] <= ate);
  return { acessos: dentro.slice(0, LIMITE), total_acessos: dentro.length };
}

/** `GET /momento`: o que aconteceu em volta do item, em todas as fontes, pela lista por item do módulo Cruzamento. Sem ela o pacote
 * não tem como responder (404, a tela mostra o aviso). */
export async function momentoDoItem(t: TabelaExplorador, meta: MetaExplorador, q: URLSearchParams): Promise<{ corpo: unknown; status?: number }> {
  const item = q.get("item");
  if (item === null || !/^\d+$/.test(item)) return { corpo: { detail: "Informe o item." }, status: 422 };
  let d: DadosMomento;
  try {
    d = await api.get<DadosMomento>("/portatil/momento");
  } catch {
    return { corpo: { detail: "Este pacote não leva o módulo Cruzamento (no mesmo momento)." }, status: 404 };
  }
  const id = Number(item);
  const linha = t.id.indexOf(id);
  if (linha < 0) return { corpo: { detail: "Item não encontrado." }, status: 404 };
  const minutos = (nome: string) => Math.max(0, Math.min(Number(q.get(nome) ?? 15) || 0, 24 * 60));
  const antes = minutos("antes");
  const depois = minutos("depois");
  const aproximados = q.get("aproximados") === "true";
  const m = emVolta(d, indiceDoItem(d, id), antes, depois, aproximados);
  const centroLocal = t.ts[linha] || null;
  const itens = m.linhas.flatMap((k, n) => {
    const i = t.id.indexOf(d.id[k]);
    return i < 0 ? [] : [{ ...itemDaLinha(t, meta, i), delta: m.deltas[n], horario_aproximado: m.aproximados.has(d.id[k]) }];
  });
  const corpo: Momento = {
    centro_id: m.centroTs === null ? null : id,
    centro_ts: m.centroTs,
    centro_local: m.centroTs === null ? null : centroLocal,
    centro_aproximado: m.centroAproximado,
    de_local: centroLocal && m.de !== null ? somarSegundos(centroLocal, -antes * 60) : null,
    ate_local: centroLocal && m.ate !== null ? somarSegundos(centroLocal, depois * 60) : null,
    antes,
    depois,
    aproximados,
    total: m.total,
    cortado: m.cortado,
    resumo: m.resumo,
    itens,
    ...(await acessosNoIntervalo(m.de, m.ate)),
    // os últimos acessos do cadastro da conta Google (sem IP) não vão ao pacote: nenhum, no mesmo formato do servidor
    logins_google: [],
  };
  return { corpo };
}
