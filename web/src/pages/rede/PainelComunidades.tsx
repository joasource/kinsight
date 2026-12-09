import type { ComunidadeRede } from "@/api/types";
import { num } from "@/lib/format";
import { Gaveta, corComunidade } from "./comum";

export function PainelComunidades({
  comunidades,
  visiveis,
  membroLigado,
  onLigarMembro,
  nome,
  destaque,
  onDestacar,
  onNo,
  onFechar,
}: {
  comunidades: ComunidadeRede[];
  visiveis: Map<number, number>;
  membroLigado: boolean;
  onLigarMembro: () => void;
  nome: (id: string) => string;
  destaque: number | null;
  onDestacar: (id: number | null) => void;
  onNo: (id: string) => void;
  onFechar: () => void;
}) {
  return (
    <Gaveta onFechar={onFechar}>
      <div className="label">Análise</div>
      <div className="mt-1 pr-6 text-lg font-semibold">Comunidades</div>
      <p className="mt-2 text-xs text-faint">
        Pessoas e grupos que conversam mais entre si do que com o resto (método de Louvain, sempre o mesmo resultado para o mesmo recorte). Contam só o
        observado nas conversas: conversa direta, mensagens e respostas em grupo e participação em grupo. Os titulares dos aparelhos ficam de fora — eles ligam
        todo mundo —, e quem só fala com o titular fica sem comunidade.
      </p>
      {comunidades.length === 0 && <div className="mt-4 text-sm text-muted">Nenhuma comunidade com 3 ou mais membros no recorte.</div>}
      <div className="mt-3 space-y-2">
        {comunidades.map((k) => (
          <div key={k.id} className={`rounded-lg border p-2.5 text-sm ${destaque === k.id ? "border-accent bg-surface-2" : "border-border"}`}>
            <button type="button" className="flex w-full items-center gap-2 text-left" onClick={() => onDestacar(destaque === k.id ? null : k.id)}>
              <span className="size-3 shrink-0 rounded-full" style={{ background: corComunidade(k.id) }} />
              <span className="font-semibold">Comunidade {k.id}</span>
              <span className="ml-auto text-[0.6875rem] text-faint">{destaque === k.id ? "mostrar tudo" : "destacar"}</span>
            </button>
            <div className="mt-1 text-xs text-muted">
              {num(k.pessoas)} {k.pessoas === 1 ? "pessoa" : "pessoas"}
              {k.grupos > 0 && ` · ${num(k.grupos)} ${k.grupos === 1 ? "grupo" : "grupos"}`} · {num(k.itens)} itens entre membros
            </div>
            <div
              className="mt-0.5 text-[0.6875rem] text-faint"
              title="Média, entre os membros, de quanto ficam com os mesmos colegas quando o método roda com outras sementes."
            >
              Coesão {Math.round(k.coesao * 100)}%
            </div>
            {(visiveis.get(k.id) ?? 0) < k.membros && (
              <div className="mt-1 text-[0.6875rem] text-faint">
                {num(visiveis.get(k.id) ?? 0)} de {num(k.membros)} membros visíveis com as camadas e o mínimo atuais.{" "}
                {!membroLigado && (
                  <button type="button" className="text-accent hover:underline" onClick={onLigarMembro}>
                    Mostrar membros sem mensagens
                  </button>
                )}
              </div>
            )}
            <div className="mt-1.5 flex flex-wrap gap-1">
              {k.principais.map((m) => (
                <button type="button" key={m.no} className="chip hover:border-accent" onClick={() => onNo(m.no)}>
                  {m.label}
                </button>
              ))}
            </div>
            {k.pontes.length > 0 && (
              <div className="mt-2">
                <div className="label mb-0.5">Pontes para outras comunidades</div>
                {k.pontes.map((p) => (
                  <button
                    type="button"
                    key={p.no}
                    className="flex w-full items-center gap-1.5 rounded px-1 py-0.5 text-left text-xs hover:bg-surface-2"
                    onClick={() => onNo(p.no)}
                  >
                    <span className="flex-1 truncate">{p.label}</span>
                    {p.comunidades.map((c) => (
                      <span key={c} className="size-2 rounded-full" style={{ background: corComunidade(c) }} title={`Comunidade ${c}`} />
                    ))}
                  </button>
                ))}
              </div>
            )}
            {k.fronteira.length > 0 && (
              <div className="mt-2">
                <div className="label mb-0.5" title="Mudam de comunidade conforme a rodada do método: a comunidade deles é incerta.">
                  Na fronteira (comunidade incerta)
                </div>
                {k.fronteira.map((m) => (
                  <button
                    type="button"
                    key={m.no}
                    className="flex w-full items-center gap-1.5 rounded px-1 py-0.5 text-left text-xs hover:bg-surface-2"
                    onClick={() => onNo(m.no)}
                  >
                    <span className="flex-1 truncate">{m.label}</span>
                    <span className="text-faint">{Math.round(m.estabilidade * 100)}%</span>
                  </button>
                ))}
              </div>
            )}
            {k.titulares.length > 0 && <div className="mt-1.5 text-[0.6875rem] text-faint">Fala com o titular: {k.titulares.map(nome).join(", ")}</div>}
          </div>
        ))}
      </div>
    </Gaveta>
  );
}
