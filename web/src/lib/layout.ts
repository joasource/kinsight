import { usePreferencia, type ModoLayout } from "@/lib/preferencias";

export type { ModoLayout };

// Layout da interface: "classico" = barra lateral com tudo; "abas" = grupos no topo, sub-abas embaixo e menos
// informação na tela. Preferência por aparelho (PC e celular separados).
export function useLayout() {
  const [modo, trocar] = usePreferencia("navegacao.layout");
  return { modo, trocar };
}
