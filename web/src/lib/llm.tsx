import { useQuery } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { api } from "@/api/client";
import type { Caso, ConfigCaso, TriagemEstado } from "@/api/types";
import { RELEVANCIA } from "./format";

export const TRIAGEM: Record<TriagemEstado | "pendente", string> = {
  pendente: "Pendente",
  confirmado: "Confirmado",
  ajustado: "Ajustado",
  descartado: "Descartado",
};

export const TIPO_ENTIDADE: Record<string, string> = {
  pessoa: "Pessoa",
  telefone: "Telefone",
  valor: "Valor",
  local: "Local",
  veiculo: "Veículo",
  empresa: "Empresa",
  conta_financeira: "Conta",
  outro: "Outro",
};

/** Nome das categorias padrão (as chaves não têm acento); espelha ROTULO_CATEGORIA em casos.py. */
const ROTULO_CATEGORIA: Record<string, string> = {
  dinheiro_especie: "Dinheiro em espécie",
  movimentacao_financeira: "Movimentação financeira",
  patrimonio: "Patrimônio",
  ocultacao: "Ocultação",
  drogas: "Drogas",
  armas: "Armas",
  violencia_ameaca: "Violência e ameaça",
  logistica: "Logística",
  organizacao: "Organização",
  contravigilancia: "Contravigilância",
  justica_prisao: "Justiça e prisão",
};

/** "movimentacao_financeira" → "Movimentação financeira" (quando a descrição não estiver disponível). */
export function rotuloChave(chave: string): string {
  if (ROTULO_CATEGORIA[chave]) return ROTULO_CATEGORIA[chave];
  const s = chave.replace(/_/g, " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
}

/** Configuração do caso (briefing, categorias, perfil). */
export function useConfigCaso() {
  return useQuery({
    queryKey: ["caso-config"],
    queryFn: () => api.get<Caso & { config: ConfigCaso }>("/caso"),
    staleTime: 60_000,
  });
}

export function useCategorias() {
  const { data } = useConfigCaso();
  const lista = data?.config.categorias ?? [];
  const descricao = (k: string) => lista.find((c) => c.chave === k)?.descricao;
  return { lista, descricao };
}

/** Selo da relevância atribuída pelo modelo (distinto da relevância do analista). */
export function IaBadge({ n, triagem }: { n: number | null | undefined; triagem?: TriagemEstado | null }) {
  if (n == null) return null;
  return (
    <span
      className="chip"
      style={{
        color: `var(--rel-${n})`,
        borderStyle: triagem ? "solid" : "dashed",
        borderColor: `color-mix(in srgb, var(--rel-${n}) 55%, transparent)`,
      }}
      title={`Relevância sugerida pela IA: ${RELEVANCIA[n]}${triagem ? ` · triagem: ${TRIAGEM[triagem]}` : " · triagem pendente"}`}
    >
      <Sparkles className="size-3" />
      {n}
    </span>
  );
}
