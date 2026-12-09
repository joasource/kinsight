import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import type { ListaMarcadores, Marcador } from "@/api/types";

// Marcadores do caso (src/kinsight/marcadores.py): as etiquetas do analista com cor, comentário e tecla.

/** Cor de quem ainda não tem uma (etiqueta recém-criada antes de a lista voltar), como no IPED. */
export const COR_PADRAO = "#B4B4F0";
/** "[Sem marcador]" nas listas. */
export const COR_SEM = "#DCDCDC";
/** As 18 primeiras da paleta (escuras e saturadas) levam texto branco; as claras, preto. */
const ESCURAS = 18;

/** Texto legível sobre a cor: na paleta, a regra do IPED; fora dela, pela luminância. */
export function corTexto(cor: string, paleta: readonly string[] = []): "#FFFFFF" | "#000000" {
  const i = paleta.findIndex((c) => c.toUpperCase() === cor.toUpperCase());
  if (i >= 0 && i < 36) return i < ESCURAS ? "#FFFFFF" : "#000000";
  const n = parseInt(cor.slice(1), 16);
  if (Number.isNaN(n)) return "#000000";
  const lum = (0.299 * ((n >> 16) & 255) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255)) / 255;
  return lum < 0.6 ? "#FFFFFF" : "#000000";
}

/** Teclas dos marcadores (0 a 9; Alt ou Shift + a tecla tira). */
export const TECLAS_MARCADOR = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0"] as const;

export function useMarcadores() {
  const q = useQuery({ queryKey: ["marcadores"], queryFn: () => api.get<ListaMarcadores>("/marcadores"), staleTime: 30_000 });
  const lista = q.data?.marcadores ?? [];
  const paleta = q.data?.paleta ?? [];
  const porNome = new Map(lista.map((m) => [m.nome, m]));
  const porTecla = new Map(lista.filter((m) => m.tecla).map((m) => [m.tecla!, m]));
  const cor = (nome: string) => porNome.get(nome)?.cor ?? COR_PADRAO;
  return { ...q, lista, paleta, porNome, porTecla, cor, texto: (nome: string) => corTexto(cor(nome), paleta) };
}

/** Itens a que a ação vale: os selecionados, se houver; senão o destacado. */
export function alvoDasAcoes(marcados: ReadonlySet<number>, destacado: number | null): number[] {
  if (marcados.size) return [...marcados];
  return destacado != null ? [destacado] : [];
}

export type { Marcador };
