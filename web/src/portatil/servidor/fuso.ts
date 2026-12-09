// Horário local do caso ↔ instante (epoch). O pacote grava as datas já no fuso do caso ("2024-03-10 09:00:00"); o servidor as trata
// como instantes (`ts_epoch`). O fuso do caso ainda não vai no manifesto (etapa 8): vale o padrão do kinsight.

export const FUSO_PADRAO = "America/Sao_Paulo";

/** O fuso do caso: o que o manifesto grava ou, em pacote anterior, o padrão do kinsight. */
export function fusoDoPacote(): string {
  return (window.K?.dados?.["/portatil/manifesto"] as { fuso?: string } | undefined)?.fuso || FUSO_PADRAO;
}

const RE = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?/;

/** O horário local como se fosse UTC, em segundos: serve para contar e ordenar no calendário local, sem fuso. */
export function ingenuo(local: string): number | null {
  const m = RE.exec(local);
  return m ? Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +(m[6] ?? 0)) / 1000 : null;
}

export function localDeIngenuo(s: number): string {
  const d = new Date(s * 1000);
  const p = (n: number, w = 2) => String(n).padStart(w, "0");
  return `${p(d.getUTCFullYear(), 4)}-${p(d.getUTCMonth() + 1)}-${p(d.getUTCDate())} ${p(d.getUTCHours())}:${p(d.getUTCMinutes())}:${p(d.getUTCSeconds())}`;
}

const formatadores = new Map<string, Intl.DateTimeFormat>();
function formatador(tz: string): Intl.DateTimeFormat {
  let f = formatadores.get(tz);
  if (!f) {
    f = new Intl.DateTimeFormat("en-US", {
      timeZone: tz,
      hourCycle: "h23",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
    formatadores.set(tz, f);
  }
  return f;
}

/** Quanto o fuso está à frente de UTC no instante `epoch` (segundos, negativo a oeste). */
function deslocamento(tz: string, epoch: number): number {
  const v: Record<string, number> = {};
  for (const p of formatador(tz).formatToParts(new Date(epoch * 1000))) if (p.type !== "literal") v[p.type] = +p.value;
  return Date.UTC(v.year, v.month - 1, v.day, v.hour, v.minute, v.second) / 1000 - epoch;
}

/** O instante (epoch, segundos) do horário local no fuso; null se o texto não é uma data. No horário que o relógio repete ou pula,
 * vale o primeiro, como o `zoneinfo` do servidor (fold=0). */
export function epochDeLocal(local: string, tz: string = FUSO_PADRAO): number | null {
  const s = ingenuo(local);
  if (s === null) return null;
  let e = s - deslocamento(tz, s);
  e = s - deslocamento(tz, e);
  return e;
}
