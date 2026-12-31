import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import type { ComparacaoEntregas, DiferencaEntrega } from "@/api/types";
import { num } from "@/lib/format";

const PASSO = 50;

type Categoria = DiferencaEntrega["categoria"];

const CATEGORIAS: { c: Categoria; rotulo: string }[] = [
  { c: "estado", rotulo: "Mudou de estado" },
  { c: "conteudo", rotulo: "Mudou o conteúdo" },
  { c: "so_nova", rotulo: "Só nesta entrega" },
  { c: "so_antiga", rotulo: "Só na anterior" },
];

const link = (id: number, texto: string) => (
  <Link to={`/explorar?audio=${id}`} className="shrink-0 text-accent hover:underline">
    {texto}
  </Link>
);

function Diferencas({ fonte, categoria, anterior }: { fonte: number; categoria: Categoria; anterior: number }) {
  const [limite, setLimite] = useState(PASSO);
  const { data } = useQuery({
    queryKey: ["entregas", fonte, categoria, limite],
    queryFn: () => api.get<ComparacaoEntregas>(`/fontes/${fonte}/entregas?categoria=${categoria}&limite=${limite}`),
    placeholderData: (antes) => antes,
  });
  if (!data) return <div className="text-xs text-muted">Carregando…</div>;
  return (
    <div className="space-y-1">
      {categoria === "so_antiga" && (
        <div className="text-xs text-warn">
          Não constar numa entrega não prova que foi apagado: pode ser outro período, serviço não pedido ou um grupo deixado para depois.
        </div>
      )}
      <ul className="divide-y divide-border">
        {data.linhas.map((x) => (
          <li key={`${x.item_anterior}-${x.item}`} className="flex flex-wrap items-baseline gap-x-3 py-1 text-sm">
            <span className="chip">{x.grupo}</span>
            <span className="min-w-0 flex-1 truncate" title={x.titulo}>
              {x.titulo}
            </span>
            {x.categoria === "estado" && (
              <span className="text-xs text-muted">
                {x.estado_antes} → {x.estado_depois}
              </span>
            )}
            {x.item_anterior != null && link(x.item_anterior, `#${x.item_anterior} (fonte ${anterior})`)}
            {x.item != null && link(x.item, `#${x.item}`)}
          </li>
        ))}
      </ul>
      {data.total > data.linhas.length && limite < 200 && (
        <button className="btn" onClick={() => setLimite(limite + PASSO)}>
          Ver mais ({num(data.total - data.linhas.length)})
        </button>
      )}
      {data.total > 200 && limite >= 200 && <div className="text-xs text-muted">Mostrando 200 de {num(data.total)}.</div>}
    </div>
  );
}

/** O que mudou desta entrega da conta do Google em relação à anterior. */
export function Entregas({ fonte, n }: { fonte: number; n: number }) {
  const [aberto, setAberto] = useState(false);
  const [categoria, setCategoria] = useState<Categoria | null>(null);
  const { data, error } = useQuery({
    queryKey: ["entregas", fonte],
    queryFn: () => api.get<ComparacaoEntregas>(`/fontes/${fonte}/entregas?limite=1`),
    enabled: aberto,
  });
  return (
    <div className="space-y-2 border-t border-border pt-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="label">{n}ª entrega desta conta</span>
        <button className="btn" onClick={() => setAberto(!aberto)}>
          {aberto ? "Fechar a comparação" : "Comparar com a entrega anterior"}
        </button>
      </div>
      {aberto && error && <div className="text-sm text-warn">{error.message}</div>}
      {aberto && data && (
        <>
          <div className="overflow-x-auto">
            <table className="w-full text-sm tabular-nums">
              <thead>
                <tr className="text-left text-xs text-muted">
                  <th className="py-1 pr-3 font-medium">Serviço</th>
                  <th className="pr-3 font-medium">Antes</th>
                  <th className="pr-3 font-medium">Agora</th>
                  <th className="pr-3 font-medium">Iguais</th>
                </tr>
              </thead>
              <tbody>
                {data.resumo.map((r) => (
                  <tr key={r.grupo}>
                    <td className="py-0.5 pr-3">{r.grupo}</td>
                    <td className="pr-3">{num(r.antes)}</td>
                    <td className="pr-3">{num(r.depois)}</td>
                    <td className="pr-3">{num(r.iguais)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex flex-wrap gap-2">
            {CATEGORIAS.map(({ c, rotulo }) => {
              const total = data.resumo.reduce((s, r) => s + r[c], 0);
              return (
                <button
                  key={c}
                  className={categoria === c ? "btn btn-primary" : "btn"}
                  disabled={!total}
                  onClick={() => setCategoria(categoria === c ? null : c)}
                >
                  {rotulo} ({num(total)})
                </button>
              );
            })}
          </div>
          {categoria && <Diferencas key={categoria} fonte={fonte} categoria={categoria} anterior={data.anterior} />}
        </>
      )}
    </div>
  );
}
