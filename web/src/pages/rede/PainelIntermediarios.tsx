import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "@/api/client";
import type { CandidatoIntermediario, EstadoIA, IntermediariosRede } from "@/api/types";
import { Carregando, Erro, useToast } from "@/components/ui";
import { num } from "@/lib/format";
import { Gaveta } from "./comum";
import { Revisao } from "./IA";

type Filtro = "abertos" | "confirmados" | "descartados";

export function PainelIntermediarios({
  query,
  maxDireto,
  onNo,
  onFechar,
}: {
  query: string;
  maxDireto: number;
  onNo: (id: string) => void;
  onFechar: () => void;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const [filtro, setFiltro] = useState<Filtro>("abertos");
  const [aberto, setAberto] = useState<string | null>(null);
  const chave = ["rede-intermediarios", query, maxDireto];
  const { data, isLoading, error } = useQuery({
    queryKey: chave,
    queryFn: () => api.get<IntermediariosRede>(`/rede/intermediarios${query}`, { max_direto: maxDireto }),
  });
  const revisar = useMutation({
    mutationFn: (x: { no: string; estado: EstadoIA; nota: string | null }) => api.patch(`/rede/intermediarios${query}`, x),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["rede-intermediarios"] }),
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const estados: Record<Filtro, (x: { estado: EstadoIA }) => boolean> = {
    abertos: (x) => x.estado === "sugestao",
    confirmados: (x) => x.estado === "confirmado",
    descartados: (x) => x.estado === "descartado",
  };
  const itens = (data?.itens ?? []).filter(estados[filtro]);
  const fora = (data?.fora_do_recorte ?? []).filter(estados[filtro]);
  const conta = (f: Filtro) => (data?.itens ?? []).filter(estados[f]).length + (data?.fora_do_recorte ?? []).filter(estados[f]).length;
  return (
    <Gaveta onFechar={onFechar}>
      <div className="label">Análise</div>
      <div className="mt-1 pr-6 text-lg font-semibold">Intermediários</div>
      <p className="mt-2 text-xs text-faint">
        Pessoas que ocupam posição de ligação na rede: ponte entre comunidades, conversa direta com titulares de aparelhos que não se falam, intermediação alta
        com poucos itens, valores em fatos da IA. O programa aponta por regra, com o motivo; <b>a posição na rede não prova conduta</b>. Só as que você confirma
        vão para o relatório Word e para a exportação.
      </p>
      <div className="mt-3 flex flex-wrap gap-1">
        {(["abertos", "confirmados", "descartados"] as const).map((f) => (
          <button key={f} type="button" className={`chip ${filtro === f ? "border-accent text-accent" : ""}`} onClick={() => setFiltro(f)}>
            {f === "abertos" ? "A decidir" : f === "confirmados" ? "Confirmados" : "Descartados"} ({num(conta(f))})
          </button>
        ))}
      </div>
      {isLoading && <Carregando />}
      {error && <Erro erro={error} />}
      {data && itens.length + fora.length === 0 && <div className="mt-4 text-sm text-muted">Nenhum intermediário nesta lista, no recorte atual.</div>}
      <div className="mt-3 space-y-2">
        {itens.map((c) => (
          <Cartao
            key={c.no}
            c={c}
            aberto={aberto === c.no}
            onAbrir={() => {
              setAberto(aberto === c.no ? null : c.no);
              onNo(c.no);
            }}
            onSalvar={(estado, nota) => revisar.mutate({ no: c.no, estado, nota })}
            salvando={revisar.isPending}
          />
        ))}
        {fora.length > 0 && <div className="label pt-2">Decididos, fora do recorte atual</div>}
        {fora.map((c) => (
          <div key={c.no} className="rounded-lg border border-border p-2.5 text-sm">
            <div className="font-semibold">{c.label}</div>
            <div className="text-[0.6875rem] text-faint">Sem os sinais no recorte atual; os vistos ao decidir:</div>
            <ul className="mt-1 list-disc pl-4 text-xs text-muted">
              {c.sinais.map((s) => (
                <li key={s.codigo}>{s.texto}</li>
              ))}
            </ul>
            <Revisao
              key={c.no + c.estado}
              estado={c.estado}
              nota={c.nota}
              revisadoPor={c.revisado_por}
              revisadoEm={c.revisado_em}
              onSalvar={(estado, nota) => revisar.mutate({ no: c.no, estado, nota })}
              salvando={revisar.isPending}
            />
          </div>
        ))}
      </div>
    </Gaveta>
  );
}

function Cartao({
  c,
  aberto,
  onAbrir,
  onSalvar,
  salvando,
}: {
  c: CandidatoIntermediario;
  aberto: boolean;
  onAbrir: () => void;
  onSalvar: (estado: EstadoIA, nota: string | null) => void;
  salvando: boolean;
}) {
  return (
    <div className={`rounded-lg border p-2.5 text-sm ${aberto ? "border-accent" : "border-border"}`}>
      <button type="button" className="flex w-full items-center gap-2 text-left" onClick={onAbrir}>
        <span className="flex-1 truncate font-semibold">{c.label}</span>
        <span className="chip px-1.5 py-0 text-[0.6875rem]" title="Soma dos pesos dos sinais">
          {c.pontos} pts
        </span>
      </button>
      <ul className="mt-1 list-disc space-y-0.5 pl-4 text-xs text-muted">
        {c.sinais.map((s) => (
          <li key={s.codigo}>{s.texto}</li>
        ))}
      </ul>
      {aberto && (
        <>
          <div className="mt-1.5 text-[0.6875rem] text-faint">
            {num(c.grau)} vínculos · {num(c.itens)} itens · intermediação {c.intermediacao.toFixed(2)}
            {c.comunidade != null && ` · comunidade ${c.comunidade}`}
          </div>
          <Revisao
            key={c.no + c.estado}
            estado={c.estado}
            nota={c.nota}
            revisadoPor={c.revisado_por}
            revisadoEm={c.revisado_em}
            onSalvar={onSalvar}
            salvando={salvando}
          />
        </>
      )}
      {!aberto && c.estado !== "sugestao" && <div className="mt-1 text-[0.6875rem] text-faint">{c.estado === "confirmado" ? "Confirmado" : "Descartado"}</div>}
    </div>
  );
}
