import { Banknote, CalendarClock, FileSearch, LayoutDashboard, ListChecks, MessagesSquare, ShieldCheck, Star, Users } from "lucide-react";
import { MINHA, ordenar } from "@/lib/painel";
import type { Valores } from "@/lib/preferencias";
import { BLOCOS_ANDAMENTO } from "./Andamento";
import type { Aba, BlocoAba } from "./comum";
import { BLOCOS_COMUNICACAO } from "./Comunicacao";
import { BLOCOS_CONTEUDO } from "./Conteudo";
import { BLOCOS_CUSTODIA } from "./Custodia";
import { BLOCOS_DINHEIRO } from "./Dinheiro";
import { BLOCOS_PESSOAS } from "./Pessoas";
import { BLOCOS_TEMPO } from "./Tempo";
import { BLOCOS_VISAO } from "./Visao";

// Registro das abas do Painel e dos blocos de cada uma, na ordem padrão. A pessoa muda ordem, largura e o que
// aparece (lib/painel.ts, chaves painel.*); a "Minha aba" junta blocos de abas diferentes.

export type IdAba = Aba | typeof MINHA;
export type AbaPainel = { id: IdAba; rotulo: string; icone: typeof Users; blocos: BlocoAba[] };

export const ABAS_PAINEL: AbaPainel[] = [
  { id: "visao", rotulo: "Visão geral", icone: LayoutDashboard, blocos: BLOCOS_VISAO },
  { id: "pessoas", rotulo: "Pessoas e alvos", icone: Users, blocos: BLOCOS_PESSOAS },
  { id: "conteudo", rotulo: "Conteúdo e achados", icone: FileSearch, blocos: BLOCOS_CONTEUDO },
  { id: "tempo", rotulo: "Tempo e comportamento", icone: CalendarClock, blocos: BLOCOS_TEMPO },
  { id: "dinheiro", rotulo: "Dinheiro", icone: Banknote, blocos: BLOCOS_DINHEIRO },
  { id: "comunicacao", rotulo: "Comunicação", icone: MessagesSquare, blocos: BLOCOS_COMUNICACAO },
  { id: "andamento", rotulo: "Andamento", icone: ListChecks, blocos: BLOCOS_ANDAMENTO },
  { id: "custodia", rotulo: "Integridade e custódia", icone: ShieldCheck, blocos: BLOCOS_CUSTODIA },
];

export const TODOS_BLOCOS: BlocoAba[] = ABAS_PAINEL.flatMap((a) => a.blocos);
export const ROTULO_ABA = Object.fromEntries(ABAS_PAINEL.map((a) => [a.id, a.rotulo])) as Record<Aba, string>;

/** No layout em abas, sem ordem própria, o Painel mostra só estas; as outras ficam em "Mais". */
const PRINCIPAIS: IdAba[] = [MINHA, "visao", "pessoas", "andamento"];

/** Abas na ordem da pessoa, com a "Minha aba" (só existe com algum bloco escolhido) primeiro por padrão. */
export function abasPainel(v: Valores) {
  const minha: AbaPainel = {
    id: MINHA,
    rotulo: v["painel.minha.nome"],
    icone: Star,
    blocos: v["painel.minha.blocos"].map((id) => TODOS_BLOCOS.find((b) => b.id === id)).filter((b): b is BlocoAba => !!b),
  };
  const todas = ordenar(minha.blocos.length ? [minha, ...ABAS_PAINEL] : ABAS_PAINEL, v["painel.abas.ordem"]);
  const ocultas = v["painel.abas.ocultas"];
  const visiveis = todas.filter((a) => !ocultas.includes(a.id));
  // Esconder todas não deixa o Painel vazio: a primeira continua.
  const lista = visiveis.length ? visiveis : todas.slice(0, 1);
  const inicio = lista.find((a) => a.id === v["painel.inicio"]) ?? lista[0];
  const principais = v["painel.abas.ordem"].length ? lista.slice(0, 3).map((a) => a.id) : PRINCIPAIS;
  return { todas, visiveis: lista, inicio, principais, minha };
}
