import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { api } from "@/api/client";
import type { CasoDoCruzamento, IndexacaoPedida, Tarefa } from "@/api/types";
import { ativa } from "@/components/Tarefas";
import { useToast } from "@/components/ui";
import { dataHora, num } from "@/lib/format";
import { pendencias } from "./comum";

/** Uma tarefa de índice por caso, acompanhadas aqui: a barra lateral só mostra as do caso aberto. */
export function useIndexacao() {
  const qc = useQueryClient();
  const toast = useToast();
  const [pendentes, setPendentes] = useState<{ id: number; caso: string; nome: string }[]>([]);
  const [pedindo, setPedindo] = useState(false);
  const { data } = useQuery({
    queryKey: ["entre-casos-tarefas", pendentes.map((p) => p.id)],
    queryFn: () => Promise.all(pendentes.map((p) => api.doCaso<Tarefa>(p.caso, `/tarefas/${p.id}`))),
    enabled: pendentes.length > 0,
    refetchInterval: 1500,
  });
  useEffect(() => {
    if (!pendentes.length || !data || data.some(ativa)) return;
    const falhas = data.flatMap((t, i) => (t.estado === "concluida" ? [] : [`${pendentes[i].nome}: ${t.erro ?? t.mensagem ?? "não terminou"}`]));
    if (falhas.length) toast(falhas.join("; "), "erro");
    else toast("Índice atualizado.");
    setPendentes([]);
    void qc.invalidateQueries({ queryKey: ["entre-casos-casos"] });
  }, [data, pendentes, qc, toast]);

  async function indexar(casos: CasoDoCruzamento[]) {
    setPedindo(true);
    try {
      const ordenados = [...casos].sort((a, b) => (a.slug < b.slug ? -1 : 1));
      const r = await api.post<IndexacaoPedida>("/entre-casos/indexar", { casos: ordenados.map((c) => c.slug) });
      // As tarefas vêm na ordem dos slugs, sem os casos que deram erro.
      const feitos = ordenados.filter((c) => !r.erros.some((e) => e.caso === c.slug));
      setPendentes(r.tarefas.map((t, i) => ({ id: t.id, caso: feitos[i].slug, nome: feitos[i].nome })));
      if (r.erros.length) toast(r.erros.map((e) => `${e.caso}: ${e.erro}`).join("; "), "erro");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Erro", "erro");
    } finally {
      setPedindo(false);
    }
  }
  return { indexar, pedindo, pendentes };
}

export function Casos({ casos, fora, onFora }: { casos: CasoDoCruzamento[]; fora: string[]; onFora: (fora: string[]) => void }) {
  const { indexar, pedindo, pendentes } = useIndexacao();
  const marcados = casos.filter((c) => !fora.includes(c.slug));
  const indexaveis = marcados.filter((c) => c.nivel === "escrita" && c.situacao !== "indisponivel");
  const andando = pendentes.length > 0 || pedindo;
  // Quem participa vem antes: com muitos casos a lista rola, e os que estão no cruzamento não podem ficar escondidos.
  const ordenados = [...casos].sort((a, b) => Number(b.participa) - Number(a.participa));
  return (
    <section className="card p-3" aria-label="Casos">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold">Casos</h2>
          <p className="text-xs text-muted">Marque os que entram no cruzamento. Só participa quem tem autorização registrada e índice.</p>
        </div>
        <button
          type="button"
          className="btn text-xs"
          disabled={andando || !indexaveis.length}
          onClick={() => void indexar(indexaveis)}
          title="Relê os casos marcados em que você pode alterar e refaz o índice de chaves deles (sem IA; nada sai do caso)"
        >
          <RefreshCw className={andando ? "size-3.5 animate-spin" : "size-3.5"} />
          {andando ? "Atualizando índice…" : `Atualizar índice (${indexaveis.length})`}
        </button>
      </div>
      <ul className="mt-2 max-h-96 divide-y divide-border overflow-y-auto">
        {ordenados.map((c) => {
          const falta = pendencias(c);
          return (
            <li key={c.slug} data-caso={c.slug} className="flex items-start gap-2.5 py-2">
              <input
                type="checkbox"
                id={`cruzar-${c.slug}`}
                className="mt-1"
                checked={!fora.includes(c.slug)}
                onChange={(e) => onFora(e.target.checked ? fora.filter((s) => s !== c.slug) : [...fora, c.slug])}
              />
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <label htmlFor={`cruzar-${c.slug}`} className="text-sm font-medium">
                    {c.nome}
                  </label>
                  {c.participa && <span className="chip border-ok/40 text-ok">participa</span>}
                  {falta.map((f) => (
                    <span key={f} className="chip border-warn/40 text-warn">
                      {f}
                    </span>
                  ))}
                  {c.situacao === "desatualizado" && <span className="chip border-warn/40 text-warn">índice desatualizado</span>}
                  {c.nivel === "leitura" && <span className="chip">só leitura</span>}
                  {pendentes.some((p) => p.caso === c.slug) && <span className="chip border-accent/40 text-accent">atualizando…</span>}
                  {c.autorizado === false && (
                    <a
                      className="text-xs text-accent hover:underline"
                      href={`/caso?caso=${encodeURIComponent(c.slug)}`}
                      target="_blank"
                      rel="noopener"
                      title={`Abre as Configurações de ${c.nome} em outra aba`}
                    >
                      registrar autorização
                    </a>
                  )}
                </div>
                {c.atualizado_em && (
                  <div className="mt-0.5 text-xs text-muted">
                    índice de {dataHora(c.atualizado_em)}
                    {c.chaves != null && ` · ${num(c.chaves)} ${c.chaves === 1 ? "chave" : "chaves"}`}
                  </div>
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
