// Identificadores citados no texto (página Identificadores, aba "Mesmo identificador" da Análise).
import { APARELHO } from "@/lib/preferencias";

export const ROTULO_TIPO: Record<string, string> = {
  telefone: "Telefone",
  cpf: "CPF",
  cnpj: "CNPJ",
  chave_aleatoria: "Chave PIX aleatória",
  email: "E-mail",
  placa: "Placa",
  rastreio: "Código de rastreio",
  link: "Link",
  imei: "IMEI",
};

/** O valor normalizado na forma de ler (a mesma do servidor, identificadores/extrair.py ``exibir``). */
export function exibirIdentificador(tipo: string, v: string): string {
  if (tipo === "telefone" && /^55\d{10,11}$/.test(v)) {
    const ddd = v.slice(2, 4);
    // a chave guarda os 8 últimos dígitos (casa com e sem o nono dígito); celular volta com o 9
    const n = v.length === 12 && "6789".includes(v[4]) ? "9" + v.slice(4) : v.slice(4);
    return `+55 (${ddd}) ${n.slice(0, n.length - 4)}-${n.slice(-4)}`;
  }
  if (tipo === "cpf" && v.length === 11) return `${v.slice(0, 3)}.${v.slice(3, 6)}.${v.slice(6, 9)}-${v.slice(9)}`;
  if (tipo === "cnpj" && v.length === 14) return `${v.slice(0, 2)}.${v.slice(2, 5)}.${v.slice(5, 8)}/${v.slice(8, 12)}-${v.slice(12)}`;
  if (tipo === "placa" && v.length === 7 && /\d/.test(v[4])) return `${v.slice(0, 3)}-${v.slice(3)}`;
  return v;
}

/** Valor do filtro ``identificador`` (tipo:valor) para o chip: "CPF 529.982.247-25". */
export function identificadorLegivel(filtro: string): string {
  const i = filtro.indexOf(":");
  if (i < 0) return filtro;
  const tipo = filtro.slice(0, i);
  return `${ROTULO_TIPO[tipo] ?? tipo} ${exibirIdentificador(tipo, filtro.slice(i + 1))}`;
}

export const filtroIdentificador = (tipo: string, valor: string) => `${tipo}:${valor}`;

/** Onde os itens que citam o identificador abrem: a Análise no PC, o Explorador no celular. */
export const urlItens = (i: { tipo: string; valor_norm: string }) =>
  `${APARELHO === "celular" ? "/explorar" : "/analise"}?identificador=${encodeURIComponent(filtroIdentificador(i.tipo, i.valor_norm))}`;
