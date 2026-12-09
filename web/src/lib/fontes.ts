import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";

export interface FonteCurta {
  id: number;
  rotulo: string | null;
  /** O nome na interface: primeiro o que distingue (conta, Apple ID, aparelho); o resto vai em ``rotulo_detalhe``. */
  rotulo_curto?: string;
  rotulo_detalhe?: string | null;
  tipo: string;
  caminho: string;
  /** Fonte deixada fora do caso pelo analista (não entra em telas, contagens e relatórios). */
  fora_em?: string | null;
}

/** Nome curto da fonte, o mesmo no seletor, nos chips, nos selos e na Central ("Google · conta@…", "Celular 2"). */
export const nomeFonte = (f: FonteCurta | undefined, id: number) => f?.rotulo_curto || f?.rotulo || `fonte #${id}`;

/** O que fica em segundo plano: o resto do rótulo (o protocolo da entrega, o aparelho) e o arquivo. */
export const detalheFonte = (f: FonteCurta | undefined) => f?.rotulo_detalhe ?? null;

/** Retorno da Apple ou do Google é uma conta, não um aparelho apreendido. */
export const fonteDeConta = (f: FonteCurta | undefined) => f?.tipo === "apple_telematico" || f?.tipo === "google_telematico";

/** Fontes ativas do caso (a mesma consulta da página Fontes) e se o caso tem mais de uma. ``porId`` tem todas,
 * inclusive as deixadas fora do caso (``fora``), para dar nome aos selos. */
export function useFontes() {
  const q = useQuery({ queryKey: ["fontes"], queryFn: () => api.get<FonteCurta[]>("/fontes"), staleTime: 60_000 });
  const todas = q.data ?? [];
  const lista = todas.filter((f) => !f.fora_em);
  const porId = new Map(todas.map((f) => [f.id, f]));
  return { lista, porId, varias: lista.length > 1, fora: todas.filter((f) => f.fora_em) };
}
