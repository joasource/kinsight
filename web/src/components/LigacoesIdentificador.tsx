// A que um identificador (telefone, e-mail, IMEI…) se liga no caso: conta e aparelho extraídos, conversa, membro,
// agenda, chave PIX, conta Google, pessoa (src/kinsight/identificadores, ``ligacoes``). Usado em Identificadores e na
// aba Conta das fontes do Google.
import { Link } from "react-router-dom";
import type { LigacaoIdentificador } from "@/api/types";
import { num } from "@/lib/format";
import { filtroIdentificador } from "@/lib/identificadores";
import { APARELHO } from "@/lib/preferencias";

/** Onde os itens que citam o identificador abrem: a Análise no PC, o Explorador no celular. */
export const urlItens = (i: { tipo: string; valor_norm: string }) =>
  `${APARELHO === "celular" ? "/explorar" : "/analise"}?identificador=${encodeURIComponent(filtroIdentificador(i.tipo, i.valor_norm))}`;

/** A que o identificador se liga no caso. ``tipo``: o do identificador (o IMEI consultado abre Retornos do Google). */
export function Ligacoes({ lista, total, tipo }: { lista: LigacaoIdentificador[]; total: number; tipo?: string }) {
  if (!lista.length) return <span className="text-xs text-faint">—</span>;
  return (
    <ul className="space-y-0.5 text-xs">
      {lista.map((l, k) => (
        <li key={k} className="truncate" title={l.rotulo}>
          {l.conversa_id != null ? (
            <Link className="text-accent hover:underline" to={`/conversas/${l.conversa_id}`}>
              {l.rotulo}
            </Link>
          ) : l.entidade_id != null ? (
            <Link className="text-accent hover:underline" to={`/pessoas?id=${l.entidade_id}`}>
              Pessoa: {l.rotulo}
            </Link>
          ) : l.tipo === "google" && tipo === "imei" ? (
            <Link className="text-accent hover:underline" to="/fontes/retornos-google">
              {l.rotulo}
            </Link>
          ) : (
            l.rotulo
          )}
        </li>
      ))}
      {total > lista.length && <li className="text-muted">e mais {num(total - lista.length)}</li>}
    </ul>
  );
}
