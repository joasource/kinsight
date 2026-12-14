import { useMutation } from "@tanstack/react-query";
import { ShieldAlert } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { api } from "@/api/client";
import type { SugestaoRosto, Tarefa } from "@/api/types";
import { msgErro } from "@/components/Rostos";
import { useToast } from "@/components/ui";

// ─── Tipos ───────────────────────────────────────────────────────────────────

export type { BuscaDetalhe, BuscaResumo, FotoEnviada, GrupoDetalhe, GruposRostos as Lista, RostosSituacao as Situacao, SugestaoRosto } from "@/api/types";

type TipoSugestao = SugestaoRosto["tipo"];

export const TIPO_SUG: Record<TipoSugestao, { rotulo: string; titulo: string }> = {
  perfil: { rotulo: "foto de perfil", titulo: "O rosto da foto de perfil do número está no grupo ou se parece com ele" },
  documento: { rotulo: "documento", titulo: "O rosto de uma imagem que parece documento de identidade" },
  selfie: { rotulo: "selfies", titulo: "A maioria das fotos com um só rosto, grande, deste grupo foi enviada por este número" },
};

/** O nome que a sugestão propõe; o documento sem nome legível diz isso, para conferir abrindo. */
export const tituloSugestao = (s: SugestaoRosto) =>
  s.entidade ?? s.nome ?? s.nome_sugerido ?? s.telefone_fmt ?? (s.tipo === "documento" ? "nome não lido" : "—");

export const nomeGrupo = (g: { rotulo: string; entidade?: string | null; estado?: string }) =>
  g.estado === "confirmada" && g.entidade ? g.entidade : g.rotulo;

export function Aviso({ texto }: { texto: string }) {
  return (
    <div className="flex items-start gap-2 rounded-lg border border-warn/40 bg-surface-2 px-3 py-2 text-xs text-muted">
      <ShieldAlert className="mt-0.5 size-3.5 shrink-0 text-warn" /> {texto}
    </div>
  );
}

// ─── Agrupar ─────────────────────────────────────────────────────────────────

export function useAgrupar() {
  const nav = useNavigate();
  const toast = useToast();
  return useMutation({
    mutationFn: () => api.post<Tarefa>("/tarefas", { operacao: "agrupar_rostos", parametros: {} }),
    onSuccess: (t) => nav(`/tarefas/${t.id}`),
    onError: (e) => toast(msgErro(e), "erro"),
  });
}
