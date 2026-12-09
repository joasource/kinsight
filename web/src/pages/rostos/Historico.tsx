import clsx from "clsx";
import { useQuery } from "@tanstack/react-query";
import { Images } from "lucide-react";
import { useSearchParams } from "react-router-dom";
import { api, urlBuscaRosto, urlRosto } from "@/api/client";
import { type GrupoOpcao } from "@/components/Rostos";
import { Carregando, Erro, Vazio } from "@/components/ui";
import { VoltarCelular } from "@/lib/celular";
import { dataHora, num } from "@/lib/format";
import { type BuscaDetalhe, type BuscaResumo } from "./comum";
import { Resultado } from "./Busca";

// ─── Aba Histórico ───────────────────────────────────────────────────────────

export function Historico({ grupos }: { grupos: GrupoOpcao[] }) {
  const [sp, setSp] = useSearchParams();
  const sel = sp.get("busca") ? Number(sp.get("busca")) : null;
  const q = useQuery({ queryKey: ["rosto-buscas"], queryFn: () => api.get<{ itens: BuscaResumo[] }>("/rostos/buscas") });
  const d = useQuery({ queryKey: ["rosto-busca", sel], queryFn: () => api.get<BuscaDetalhe>(`/rostos/buscas/${sel}`), enabled: sel != null });
  const abrir = (id: number | null) =>
    setSp(
      (p) => {
        const n = new URLSearchParams(p);
        if (id == null) n.delete("busca");
        else n.set("busca", String(id));
        return n;
      },
      { replace: true },
    );
  if (q.isLoading) return <Carregando />;
  if (q.error) return <Erro erro={q.error} />;
  const itens = q.data!.itens;
  if (!itens.length) return <Vazio titulo="Nenhuma busca feita ainda">As buscas por foto, rosto ou grupo ficam registradas aqui.</Vazio>;
  return (
    <div className="k-md flex min-h-0 flex-1" data-detalhe={sel != null}>
      <div className="k-md-lista w-96 shrink-0 overflow-y-auto border-r border-border">
        {itens.map((b) => (
          <button
            key={b.id}
            onClick={() => abrir(b.id)}
            className={clsx(
              "flex w-full items-center gap-3 border-b border-border px-3 py-2 text-left hover:bg-surface-2",
              sel === b.id && "bg-accent-soft/40",
            )}
          >
            {b.origem === "foto" && b.tem_foto ? (
              <img src={urlBuscaRosto(b.id, "recorte")} alt="" className="size-10 shrink-0 rounded object-cover" loading="lazy" />
            ) : b.origem === "rosto" && b.rosto_id ? (
              <img src={urlRosto(b.rosto_id)} alt="" className="size-10 shrink-0 rounded object-cover" loading="lazy" />
            ) : (
              <Images className="size-10 shrink-0 p-2 text-faint" />
            )}
            <div className="min-w-0 flex-1">
              <div className="flex justify-between gap-2 text-sm">
                <span className="truncate font-medium">
                  #{b.id} · {b.origem === "foto" ? (b.nome_arquivo ?? "foto") : b.descricao}
                </span>
                <span className="shrink-0 text-xs text-muted">{num(b.n_resultados)}</span>
              </div>
              <div className="truncate text-xs text-muted">
                {dataHora(b.criado_em)} · {b.usuario ?? "—"}
                {b.motivo ? ` · ${b.motivo}` : ""}
              </div>
            </div>
          </button>
        ))}
      </div>
      <div className="k-md-detalhe min-w-0 flex-1 overflow-y-auto p-6">
        <div className="k-voltar-faixa hidden">
          <VoltarCelular rotulo="Buscas" onClick={() => abrir(null)} />
        </div>
        {sel == null ? (
          <div className="text-sm text-muted">Escolha uma busca para ver o resultado registrado (rostos e semelhanças daquele momento).</div>
        ) : d.isLoading ? (
          <Carregando />
        ) : d.error ? (
          <Erro erro={d.error} />
        ) : (
          <Resultado key={sel} b={d.data!} grupos={grupos} />
        )}
      </div>
    </div>
  );
}
