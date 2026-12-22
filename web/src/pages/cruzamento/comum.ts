// O que os blocos do Cruzamento de fontes dividem.
import type { Dialogo, FonteCruzada } from "@/api/types";

export type Fontes = Map<number, FonteCruzada>;

export const nomeF = (f: FonteCruzada | undefined, id: number) => (f ? f.rotulo || f.modelo || f.aparelho || `fonte #${id}` : `fonte #${id}`);

/** A mesma regra do servidor: o IMEI ou, sem ele, a própria fonte. */
export const chaveAparelho = (fontes: Fontes, id: number) => fontes.get(id)?.imei || `fonte ${id}`;

export const nomeDialogo = (d: Dialogo) => d.nome ?? d.lados.map((l) => l.conta_nome ?? l.conta_telefone).join(" ↔ ");

/** Rola até um bloco da página. Sem ``href="#…"``: no Caso portátil o hash é a rota. */
export function irPara(id: string) {
  const reduzido = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  document.getElementById(id)?.scrollIntoView({ behavior: reduzido ? "auto" : "smooth", block: "start" });
}
