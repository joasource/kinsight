import { noFuso } from "@/lib/format";

const DIA = 86_400;
const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
/** Quantas marcas cabem no eixo sem os rótulos se atropelarem. */
const MAX_MARCAS = 8;

/** A meia-noite do fuso, para a data dada em UTC. */
function meiaNoite(ano: number, mes: number, dia: number, tz: string): number {
  const utc = Date.UTC(ano, mes, dia) / 1000;
  const local = Date.parse(`${noFuso(new Date(utc * 1000).toISOString(), tz).replace(" ", "T")}Z`) / 1000;
  return utc - (local - utc);
}

/** As marcas do eixo entre ``de`` e ``ate`` (epoch): dias, meses ou anos, conforme a duração. */
export function marcas(de: number, ate: number, tz: string): { t: number; rotulo: string }[] {
  const dias = (ate - de) / DIA;
  const passo = (opcoes: number[], unidade: number) => opcoes.find((p) => dias / (unidade * p) <= MAX_MARCAS) ?? opcoes[opcoes.length - 1];
  const [ano, mes, dia] = noFuso(new Date(de * 1000).toISOString(), tz)
    .slice(0, 10)
    .split("-")
    .map(Number);
  const dois = (n: number) => String(n).padStart(2, "0");
  const marca = (k: number) => {
    if (dias <= 75) {
      const d = new Date(Date.UTC(ano, mes - 1, dia + k * passo([1, 2, 7, 14], 1)));
      const [a, m, x] = [d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()];
      return { t: meiaNoite(a, m, x, tz), rotulo: `${dois(x)}/${dois(m + 1)}/${dois(a % 100)}` };
    }
    if (dias <= 1100) {
      const p = passo([1, 2, 3, 6], 30.44);
      const d = new Date(Date.UTC(ano, mes - 1 - ((mes - 1) % p) + k * p, 1));
      return { t: meiaNoite(d.getUTCFullYear(), d.getUTCMonth(), 1, tz), rotulo: `${MESES[d.getUTCMonth()]}/${d.getUTCFullYear()}` };
    }
    const p = passo([1, 2, 5, 10, 20, 50], 365.25);
    const a = ano - (ano % p) + k * p;
    return { t: meiaNoite(a, 0, 1, tz), rotulo: String(a) };
  };
  const saida = [];
  for (let k = 0; ; k++) {
    const m = marca(k);
    if (m.t > ate) return saida;
    if (m.t >= de) saida.push(m);
  }
}
