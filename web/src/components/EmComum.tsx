import { ArrowLeftRight, Files, Hash, MessagesSquare, Smartphone, Users } from "lucide-react";
import type { Sobreposicao } from "@/api/types";
import { Kpi } from "@/components/ui";
import { num } from "@/lib/format";

function nomeFonte(f: Sobreposicao["fontes"][number]) {
  return `#${f.id} ${f.rotulo ?? f.modelo ?? f.aparelho ?? f.tipo}`;
}

function resumo(p: { individual: number; grupos: number; ligacoes?: number | null; itens?: number | null; contato?: boolean | null }) {
  return (
    [
      p.individual ? `${num(p.individual)} conversa${p.individual > 1 ? "s" : ""}` : null,
      p.grupos ? `${num(p.grupos)} grupo${p.grupos > 1 ? "s" : ""}` : null,
      p.ligacoes ? `${num(p.ligacoes)} ligaç${p.ligacoes > 1 ? "ões" : "ão"}` : null,
      p.itens ? `${num(p.itens)} itens` : null,
      p.contato ? "na agenda" : null,
    ]
      .filter(Boolean)
      .join(" · ") || "—"
  );
}

/** O que a fonte nova tem em comum com as fontes que já estão no caso (pré-visualização da importação). */
export function EmComum({ s }: { s: Sobreposicao | null | undefined }) {
  if (!s?.fontes.length) return null;
  const entre = s.entre_aparelhos ?? [];
  const grupos = s.grupos_em_comum ?? [];
  const numeros = s.numeros ?? [];
  return (
    <div className="card space-y-4 p-4">
      <div>
        <div className="flex items-center gap-2 text-base font-semibold">
          <ArrowLeftRight className="size-4 text-accent" /> Em comum com o caso
        </div>
        <div className="text-xs text-muted">
          Comparado com {s.fontes.length === 1 ? "a fonte" : `as ${s.fontes.length} fontes`} já no caso: {s.fontes.map(nomeFonte).join("; ")}. Nada foi gravado.
        </div>
      </div>
      {!!s.mesmo_aparelho?.length && (
        <div className="rounded-lg border border-warn/40 bg-warn/5 p-3 text-sm">
          <Smartphone className="mr-1.5 inline size-4 text-warn" />
          Mesmo aparelho (IMEI {s.mesmo_aparelho[0].imei}) de {s.mesmo_aparelho.map(nomeFonte).join(", ")}: parece uma nova extração. As duas fontes ficam no
          caso, cada uma com a sua origem.
        </div>
      )}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi
          rotulo="Números em comum"
          valor={num(s.numeros_em_comum ?? 0)}
          detalhe={`${num(s.numeros_com_conversa ?? 0)} com conversa direta`}
          icone={<Users />}
        />
        <Kpi
          rotulo="Grupos em comum"
          valor={num(grupos.length)}
          detalhe={s.conversas_em_comum ? `${num(s.conversas_em_comum)} conversas da mesma conta` : "mesmo identificador do grupo"}
          icone={<MessagesSquare />}
          tom="accent-2"
        />
        <Kpi
          rotulo="Mensagens já no caso"
          valor={num(s.mensagens_em_comum ?? 0)}
          detalhe={s.mensagens ? `de ${num(s.mensagens)} (mesmo identificador)` : "a fonte não traz identificador"}
          icone={<Hash />}
          tom={s.mensagens_em_comum ? "warn" : "accent"}
        />
        <Kpi rotulo="Arquivos já no caso" valor={num(s.arquivos_em_comum ?? 0)} detalhe={`de ${num(s.arquivos ?? 0)} (mesmo SHA-256)`} icone={<Files />} />
      </div>
      {(!!entre.length || !!s.contas_em_comum?.length) && (
        <div>
          <div className="label mb-1.5">Entre os aparelhos</div>
          <ul className="space-y-1 text-sm">
            {s.contas_em_comum?.map((c) => (
              <li key={c.numero}>
                <span className="font-mono">{c.telefone}</span> <span className="text-muted">— mesma conta já está no caso</span>
              </li>
            ))}
            {entre.map((e) => (
              <li key={e.sentido + e.telefone}>
                <span className="font-mono">{e.telefone}</span>{" "}
                <span className="text-muted">
                  — {e.sentido === "titular_novo_no_caso" ? "titular desta fonte já aparece no caso" : "titular do caso aparece nesta fonte"}
                  {e.nomes.length ? ` como “${e.nomes.slice(0, 2).join("”, “")}”` : ""} ({resumo(e)})
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {!!grupos.length && (
        <div>
          <div className="label mb-1.5">Grupos em comum</div>
          <div className="flex flex-wrap gap-1.5">
            {grupos.slice(0, 30).map((g) => (
              <span key={g.jid} className="chip" title={g.jid}>
                {g.nome ?? g.jid} <span className="text-faint">· {num(g.itens_no_caso)} itens no caso</span>
              </span>
            ))}
            {grupos.length > 30 && <span className="text-xs text-muted">e mais {grupos.length - 30}</span>}
          </div>
        </div>
      )}
      {!!numeros.length && (
        <div>
          <div className="label mb-1.5">
            Números em comum{" "}
            {(s.numeros_em_comum ?? 0) > numeros.length && <span className="normal-case text-faint">(os {numeros.length} mais relevantes)</span>}
          </div>
          <div className="max-h-80 overflow-auto rounded-lg border border-border">
            <table className="w-full text-sm">
              <thead className="sticky top-0 bg-surface text-left text-xs text-muted">
                <tr>
                  <th className="px-3 py-1.5">Número</th>
                  <th className="px-3 py-1.5">Nesta fonte</th>
                  <th className="px-3 py-1.5">No caso</th>
                </tr>
              </thead>
              <tbody>
                {numeros.map((n) => (
                  <tr key={n.telefone} className="border-t border-border align-top">
                    <td className="whitespace-nowrap px-3 py-1.5 font-mono text-xs">{n.telefone}</td>
                    <td className="px-3 py-1.5">
                      <div>{n.nomes_fonte.join(", ") || <span className="text-faint">sem nome</span>}</div>
                      <div className="text-xs text-muted">{resumo(n.fonte)}</div>
                    </td>
                    <td className="px-3 py-1.5">
                      <div>{n.nomes_caso.join(", ") || <span className="text-faint">sem nome</span>}</div>
                      <div className="text-xs text-muted">{resumo(n.caso)}</div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
