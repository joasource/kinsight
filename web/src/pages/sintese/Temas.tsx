import clsx from "clsx";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Pencil } from "lucide-react";
import { useState } from "react";
import { api } from "@/api/client";
import type { Tema, TemaDetalhe } from "@/api/types";
import { Carregando, Erro, RelBadge, useToast, Vazio } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { data, num } from "@/lib/format";
import { useDetalheCelular, VoltarCelular } from "@/lib/celular";
import { msgErro, useInvalidar } from "./comum";

// ─── Temas ───────────────────────────────────────────────────────────────────

function DetalheTema({ id, onAudio }: { id: number; onAudio: (id: number) => void }) {
  const { podeEditar } = useAuth();
  const toast = useToast();
  const invalidar = useInvalidar();
  const q = useQuery({ queryKey: ["sintese-tema", id], queryFn: () => api.get<TemaDetalhe>(`/sintese/temas/${id}`) });
  const [edit, setEdit] = useState<{ nome: string; descricao: string } | null>(null);
  const salvar = useMutation({
    mutationFn: () => api.patch(`/sintese/temas/${id}`, { nome: edit!.nome, descricao: edit!.descricao || null }),
    onSuccess: () => {
      invalidar();
      setEdit(null);
    },
    onError: (e) => toast(msgErro(e), "erro"),
  });
  if (q.isLoading) return <Carregando />;
  if (q.error) return <Erro erro={q.error} />;
  const t = q.data!;
  return (
    <div className="fade-in px-6 py-4">
      {edit ? (
        <div className="space-y-2">
          <input className="input w-full font-semibold" value={edit.nome} maxLength={80} onChange={(e) => setEdit({ ...edit, nome: e.target.value })} />
          <textarea className="input w-full text-sm" maxLength={400} value={edit.descricao} onChange={(e) => setEdit({ ...edit, descricao: e.target.value })} />
          <div className="flex gap-2">
            <button className="btn btn-primary px-3 py-1 text-xs" disabled={!edit.nome.trim() || salvar.isPending} onClick={() => salvar.mutate()}>
              Salvar
            </button>
            <button className="btn px-3 py-1 text-xs" onClick={() => setEdit(null)}>
              Cancelar
            </button>
          </div>
        </div>
      ) : (
        <div className="flex items-start justify-between gap-3">
          <div>
            <div className="text-lg font-semibold">{t.nome}</div>
            {t.descricao && <div className="text-sm text-muted">{t.descricao}</div>}
            <div className="mt-1 text-xs text-faint">
              {t.nome_origem === "llm" ? "Nome sugerido pela IA" : t.nome_origem === "analista" ? "Nome dado pelo analista" : "Grupo automático"} ·{" "}
              {num(t.n_audios)} áudios · {num(t.conversas)} conversas · {data(t.inicio)} – {data(t.fim)}
            </div>
          </div>
          {podeEditar && (
            <button className="btn px-2.5 py-1 text-xs" onClick={() => setEdit({ nome: t.nome, descricao: t.descricao ?? "" })}>
              <Pencil className="size-3.5" /> Renomear
            </button>
          )}
        </div>
      )}
      <div className="mt-4 divide-y divide-border">
        {t.audios.map((a) => (
          <button key={a.id} onClick={() => onAudio(a.id)} className="flex w-full gap-3 py-2 text-left text-sm hover:bg-surface-2">
            <span className="w-24 shrink-0 font-mono text-xs text-faint">{data(a.ts_local)}</span>
            <RelBadge n={a.relevancia} compacto />
            <span className="min-w-0 flex-1">
              {a.resumo || <span className="text-faint">(sem resumo)</span>}
              <span className="ml-2 text-xs text-faint">{a.conversa}</span>
            </span>
            <span className="shrink-0 font-mono text-[0.625rem] text-faint" title="Proximidade ao centro do tema">
              {a.similaridade.toFixed(2)}
            </span>
          </button>
        ))}
      </div>
    </div>
  );
}

export function AbaTemas({ sel, setSel, onAudio }: { sel: number | null; setSel: (id: number) => void; onAudio: (id: number) => void }) {
  const q = useQuery({ queryKey: ["sintese-temas"], queryFn: () => api.get<{ itens: Tema[] }>("/sintese/temas") });
  const cel = useDetalheCelular();
  if (q.isLoading) return <Carregando />;
  if (q.error) return <Erro erro={q.error} />;
  if (!q.data?.itens.length) return <Vazio titulo="Nenhum tema">Gere a síntese com “Temas” (precisa do índice da busca semântica).</Vazio>;
  const maior = Math.max(...q.data.itens.map((t) => t.n_audios));
  const atual = sel ?? q.data.itens[0].id;
  return (
    <div className="k-md flex min-h-0 flex-1" data-detalhe={cel.detalhe}>
      <div className="k-md-lista w-96 shrink-0 overflow-y-auto border-r border-border">
        {q.data.itens.map((t) => (
          <button
            key={t.id}
            onClick={() => {
              setSel(t.id);
              cel.abrir();
            }}
            className={clsx("block w-full border-b border-border px-4 py-2.5 text-left hover:bg-surface-2", atual === t.id && "bg-accent-soft/40")}
          >
            <div className="flex items-center justify-between gap-2">
              <span className={clsx("truncate text-sm font-medium", t.nome_origem === "sistema" && "text-muted")}>{t.nome}</span>
              <span className="shrink-0 text-xs text-muted">{num(t.n_audios)}</span>
            </div>
            <div className="mt-1 h-1 rounded-full bg-surface-3">
              <div className="h-1 rounded-full bg-accent" style={{ width: `${(t.n_audios / maior) * 100}%` }} />
            </div>
            {t.descricao && <div className="mt-1 line-clamp-2 text-xs text-muted">{t.descricao}</div>}
          </button>
        ))}
      </div>
      <div className="k-md-detalhe min-w-0 flex-1 overflow-y-auto">
        <div className="k-voltar-faixa hidden">
          <VoltarCelular rotulo="Temas" onClick={cel.voltar} />
        </div>
        <DetalheTema key={atual} id={atual} onAudio={onAudio} />
      </div>
    </div>
  );
}
