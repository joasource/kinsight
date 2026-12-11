// Contas com dias do calendário. O servidor entrega cada dia pronto ("AAAA-MM-DD", no fuso do caso; o dia inteiro nunca
// anda de dia): aqui o dia é só um texto, e toda a aritmética é em UTC, para o fuso do navegador não mexer em nada.

const MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"];
export const DIAS_SEMANA = ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"];

const partes = (dia: string) => dia.split("-").map(Number) as [number, number, number];
const utc = (dia: string) => {
  const [a, m, d] = partes(dia);
  return new Date(Date.UTC(a, m - 1, d));
};
export const textoDoDia = (d: Date) => d.toISOString().slice(0, 10);

/** "ter, 20 de abril de 2021". */
export function diaExtenso(dia: string): string {
  const [a, m, d] = partes(dia);
  return `${DIAS_SEMANA[utc(dia).getUTCDay()]}, ${d} de ${MESES[m - 1]} de ${a}`;
}

/** "abril de 2021" para "2021-04". */
export function mesExtenso(mes: string): string {
  const [a, m] = mes.split("-").map(Number);
  return `${MESES[m - 1]} de ${a}`;
}

/** O mês ("AAAA-MM") de um dia. */
export const mesDoDia = (dia: string) => dia.slice(0, 7);

export function somarMeses(mes: string, n: number): string {
  const [a, m] = mes.split("-").map(Number);
  const d = new Date(Date.UTC(a, m - 1 + n, 1));
  return d.toISOString().slice(0, 7);
}

/** Primeiro e último dia do mês. */
export function limitesDoMes(mes: string): { de: string; ate: string } {
  const [a, m] = mes.split("-").map(Number);
  return { de: `${mes}-01`, ate: textoDoDia(new Date(Date.UTC(a, m, 0))) };
}

/** As semanas do mês (domingo a sábado); ``null`` nas células de fora do mês. */
export function semanasDoMes(mes: string): (string | null)[][] {
  const { de, ate } = limitesDoMes(mes);
  const dias = Number(ate.slice(8));
  const vazios = utc(de).getUTCDay();
  const celulas: (string | null)[] = [...Array<null>(vazios).fill(null), ...Array.from({ length: dias }, (_, i) => `${mes}-${String(i + 1).padStart(2, "0")}`)];
  while (celulas.length % 7) celulas.push(null);
  return Array.from({ length: celulas.length / 7 }, (_, i) => celulas.slice(i * 7, i * 7 + 7));
}
