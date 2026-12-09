import clsx from "clsx";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Check, CircleSlash, Quote, RotateCcw, Search } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import type { EstadoFato, Fato, TipoFato } from "@/api/types";
import { Carregando, Erro, Segmentado, useToast, Vazio } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { data, dataHora, num } from "@/lib/format";
import { Pessoa, Refs, TIPOS_FATO, TipoChip, brl, msgErro, useInvalidar } from "./comum";

// ─── Fatos ───────────────────────────────────────────────────────────────────

function AcoesFato({ f }: { f: Fato }) {
  const toast = useToast();
  const invalidar = useInvalidar();
  const decidir = useMutation({
    mutationFn: (estado: EstadoFato) => api.post(`/sintese/fatos/${f.id}`, { estado, nota: f.nota }),
    onSuccess: invalidar,
    onError: (e) => toast(msgErro(e), "erro"),
  });
  if (f.estado !== "sugerido")
    return (
      <button
        className="btn btn-ghost px-1.5 py-0.5 text-[0.6875rem]"
        title={`${f.estado === "confirmado" ? "Confirmado" : "Descartado"} por ${f.decidido_por ?? "?"} em ${dataHora(f.decidido_em)} — desfazer`}
        onClick={() => decidir.mutate("sugerido")}
      >
        <RotateCcw className="size-3" />
      </button>
    );
  return (
    <span className="flex gap-1">
      <button className="btn px-1.5 py-0.5 text-[0.6875rem]" title="Confirmar (conferi no áudio)" onClick={() => decidir.mutate("confirmado")}>
        <Check className="size-3.5 text-ok" />
      </button>
      <button className="btn px-1.5 py-0.5 text-[0.6875rem]" title="Descartar" onClick={() => decidir.mutate("descartado")}>
        <CircleSlash className="size-3.5 text-danger" />
      </button>
    </span>
  );
}

export function ListaFatos({ fatos, onAudio, compacta }: { fatos: Fato[]; onAudio: (id: number) => void; compacta?: boolean }) {
  const { podeEditar } = useAuth();
  return (
    <div className="divide-y divide-border">
      {fatos.map((f) => (
        <div key={f.id} className={clsx("flex gap-3 py-2.5", f.estado === "descartado" && "opacity-50")}>
          <div className="w-24 shrink-0 text-xs">
            <div className="font-mono text-faint">{data(f.data_audio)}</div>
            <div className="mt-1">
              <TipoChip t={f.tipo} />
            </div>
          </div>
          <div className="min-w-0 flex-1 text-sm">
            <div className="leading-5">
              {f.estado === "confirmado" && <Check className="mr-1 inline size-3.5 text-ok" />}
              {f.descricao}
              <Refs ids={[f.audio_id]} onAudio={onAudio} />
            </div>
            <div className="mt-0.5 flex flex-wrap gap-x-3 text-xs text-muted">
              {f.valor && (
                <span>
                  <b className="font-medium text-text">{f.valor}</b>
                  {f.valor_num != null && f.valor_num.toString() !== f.valor && <span className="text-faint"> ({brl.format(f.valor_num)})</span>}
                </span>
              )}
              {f.quando && <span>quando: {f.quando}</span>}
              {!!f.partes.length && (
                <span>
                  partes:{" "}
                  {f.partes.map((p, i) => (
                    <span key={i}>
                      {i > 0 && ", "}
                      <Pessoa p={p} />
                    </span>
                  ))}
                </span>
              )}
              {!compacta && f.conversa && (
                <Link to={`/sintese?conversa=${f.conversa.id}`} className="text-accent hover:underline">
                  {f.conversa.nome}
                </Link>
              )}
            </div>
            {f.trecho && (
              <div className={clsx("mt-1 text-xs italic", f.trecho_confere ? "text-muted" : "text-warn")}>
                <Quote className="mr-1 inline size-3" />“{f.trecho}”{!f.trecho_confere && <span className="not-italic"> — não confere com a transcrição</span>}
                {f.trecho_llm && (
                  <span className="not-italic text-faint" title={`Redação da IA: “${f.trecho_llm}”`}>
                    {" "}
                    (ajustada)
                  </span>
                )}
              </div>
            )}
          </div>
          {podeEditar && (
            <div className="shrink-0">
              <AcoesFato f={f} />
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

export function AbaFatos({ onAudio }: { onAudio: (id: number) => void }) {
  const [tipo, setTipo] = useState<TipoFato | "">("");
  const [estado, setEstado] = useState<EstadoFato | "">("");
  const [busca, setBusca] = useState("");
  const q = useQuery({
    queryKey: ["sintese-fatos", tipo, estado, busca],
    queryFn: () => api.get<{ itens: Fato[]; total: number; soma_valores: number | null }>("/sintese/fatos", { tipo, estado, busca }),
  });
  return (
    <div className="px-6 py-4">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Segmentado
          valor={tipo}
          onChange={setTipo}
          opcoes={[{ valor: "" as const, rotulo: "Todos" }, ...Object.entries(TIPOS_FATO).map(([v, r]) => ({ valor: v as TipoFato, rotulo: r }))]}
        />
        <select className="input w-auto py-1 text-sm" value={estado} onChange={(e) => setEstado(e.target.value as EstadoFato | "")}>
          <option value="">Sugeridos e confirmados</option>
          <option value="sugerido">Só a revisar</option>
          <option value="confirmado">Só confirmados</option>
          <option value="descartado">Descartados</option>
        </select>
        <div className="relative">
          <Search className="absolute left-2 top-1/2 size-3.5 -translate-y-1/2 text-faint" />
          <input className="input w-56 py-1 pl-7 text-sm" placeholder="Descrição, parte, valor…" value={busca} onChange={(e) => setBusca(e.target.value)} />
        </div>
        {q.data && (
          <span className="ml-auto text-xs text-muted">
            {num(q.data.total)} fatos
            {q.data.soma_valores ? (
              <>
                {" "}
                · soma dos valores interpretados: <b className="text-text">{brl.format(q.data.soma_valores)}</b>
              </>
            ) : null}
          </span>
        )}
      </div>
      {q.isLoading ? (
        <Carregando />
      ) : q.error ? (
        <Erro erro={q.error} />
      ) : !q.data?.itens.length ? (
        <Vazio titulo="Nenhum fato">Gere a síntese para extrair fatos dos áudios relevantes.</Vazio>
      ) : (
        <>
          <ListaFatos fatos={q.data.itens} onAudio={onAudio} />
          {q.data.total > q.data.itens.length && (
            <div className="py-3 text-center text-xs text-muted">Mostrando {num(q.data.itens.length)}; use os filtros para refinar.</div>
          )}
        </>
      )}
    </div>
  );
}
