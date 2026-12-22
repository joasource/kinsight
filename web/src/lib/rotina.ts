import { DIAS_CURTOS } from "@/lib/format";

// Recortes do mapa da Rotina: o filtro `rotina` guarda vários retângulos dia × hora ("6,0:22-5;1:8-10" = sábado e
// domingo das 22h às 5h59, ou segunda das 8h às 10h59); dias vazios = todos os dias, faixa vazia = todas as horas.
// O filtro é a união dos retângulos. Mesmo formato do servidor (`query.rotina_recortes`).

export type RetanguloRotina = { dias: number[]; de: number | null; ate: number | null };

const HORA = "(?:[01]?\\d|2[0-3])";
const RECORTE = `(?:[0-6](?:,[0-6])*)?:(?:${HORA}-${HORA})?`;
const FORMATO = new RegExp(`^${RECORTE}(?:;${RECORTE}){0,29}$`);

/** `rotina` em retângulos; texto fora do formato não filtra nada (como no servidor). */
export function lerRotina(s?: string | null): RetanguloRotina[] {
  if (!s || !FORMATO.test(s)) return [];
  const saida: RetanguloRotina[] = [];
  for (const parte of s.split(";")) {
    const [diasTxt, faixa] = parte.split(":");
    const dias = [...new Set(diasTxt.split(",").filter(Boolean).map(Number))].sort((a, b) => a - b);
    const [de, ate] = faixa ? faixa.split("-").map(Number) : [null, null];
    if (dias.length || de != null) saida.push({ dias, de, ate });
  }
  return saida;
}

/** Retângulos em `rotina` (undefined se não sobra nenhum). */
export function escreverRotina(rs: RetanguloRotina[]): string | undefined {
  const t = rs.map((r) => `${r.dias.join(",")}:${r.de != null && r.ate != null ? `${r.de}-${r.ate}` : ""}`).join(";");
  return t || undefined;
}

/** Retângulo dos filtros simples de dia e hora, ou null se não há nenhum. */
export function retanguloDoRecorte(f: { dia_semana?: string; hora_de?: string; hora_ate?: string }): RetanguloRotina | null {
  const dias = f.dia_semana ? [...new Set(f.dia_semana.split(",").map(Number))].sort((a, b) => a - b) : [];
  const de = f.hora_de || f.hora_ate ? Number(f.hora_de ?? 0) : null;
  const ate = f.hora_de || f.hora_ate ? Number(f.hora_ate ?? 23) : null;
  return dias.length || de != null ? { dias, de, ate } : null;
}

export const mesmoRetangulo = (a: RetanguloRotina, b: RetanguloRotina) => a.dias.join() === b.dias.join() && a.de === b.de && a.ate === b.ate;

/** A hora `h` está na faixa de/até? De 22 a 5 vira a meia-noite. */
const horaNaFaixa = (h: number, de: number | null, ate: number | null) =>
  de == null || ate == null ? true : de > ate ? h >= de || h <= ate : h >= de && h <= ate;

/** A célula (dia da semana `d`, hora `h`) está em algum dos retângulos? Sem retângulos, true. */
export function celulaNaRotina(d: number, h: number, rs: RetanguloRotina[]): boolean {
  return rs.length === 0 || rs.some((r) => (r.dias.length === 0 || r.dias.includes(d)) && horaNaFaixa(h, r.de, r.ate));
}

/** Rótulo de um retângulo ("Dom, Sáb · 22h a 5h"). */
export function rotuloRetangulo(r: RetanguloRotina): string {
  const partes: string[] = [];
  if (r.dias.length) partes.push(r.dias.map((d) => DIAS_CURTOS[d]).join(", "));
  if (r.de != null && r.ate != null) partes.push(r.de === r.ate ? `${r.de}h` : `${r.de}h a ${r.ate}h`);
  return partes.join(" · ");
}
