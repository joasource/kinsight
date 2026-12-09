import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bookmark, Check, Pencil, Trash2, X } from "lucide-react";
import { useState } from "react";
import { api } from "@/api/client";
import type { EstadoVisaoRede, ResumoVisaoRede, VisaoRede } from "@/api/types";
import { Carregando, Erro, useToast } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { type Filtros } from "@/lib/filtros";
import { data as dataCurta, dataHora } from "@/lib/format";
import { Gaveta } from "./comum";

const OUTROS_FILTROS: Partial<Record<keyof Filtros, string>> = { fontes: "fontes", contas: "contas", itens: "tipos de item", q: "busca" };

function resumoEstado(e: EstadoVisaoRede, nome: (id: string) => string): string[] {
  const f = e.filtros as Filtros;
  const r: string[] = [];
  if (f.de || f.ate) r.push(`${f.de ? dataCurta(f.de) : "início"} a ${f.ate ? dataCurta(f.ate) : "fim"}`);
  for (const [k, rot] of Object.entries(OUTROS_FILTROS)) if (f[k as keyof Filtros]) r.push(`filtro de ${rot}`);
  r.push(`${e.camadas.length} ${e.camadas.length === 1 ? "camada" : "camadas"}`);
  if (e.minimo > 1) r.push(`mín. ${e.minimo} itens`);
  if (e.foco) r.push(`rede de ${nome(e.foco.no)} (${e.foco.saltos} ${e.foco.saltos === 1 ? "passo" : "passos"})`);
  if (e.comunidade) r.push(`comunidade ${e.comunidade}`);
  else if (e.cor === "comunidade") r.push("cor por comunidade");
  for (const f of e.juntar ?? []) r.push(`contas de ${nome(`a:${f}`)} juntadas`);
  const escolhidas = Object.values(e.contas ?? {});
  const n = (x: string) => escolhidas.filter((y) => y === x).length;
  if (n("separada")) r.push(`${n("separada")} ${n("separada") === 1 ? "conta separada" : "contas separadas"}`);
  if (n("junta")) r.push(`${n("junta")} ${n("junta") === 1 ? "conta juntada" : "contas juntadas"} à mão`);
  if (n("oculta")) r.push(`${n("oculta")} ${n("oculta") === 1 ? "conta oculta" : "contas ocultas"}`);
  return r;
}

export function PainelVisoes({
  aberta,
  estado,
  posicoes,
  nome: nomeNo,
  onAbrir,
  onSalva,
  onApagada,
  onFechar,
}: {
  aberta: { id: number; nome: string } | null;
  estado: () => EstadoVisaoRede;
  posicoes: () => Record<string, number[]>;
  nome: (id: string) => string;
  onAbrir: (v: VisaoRede) => void;
  onSalva: (v: VisaoRede) => void;
  onApagada: (id: number) => void;
  onFechar: () => void;
}) {
  const { podeEditar } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [nome, setNome] = useState("");
  const [descricao, setDescricao] = useState("");
  const [editando, setEditando] = useState<{ id: number; nome: string } | null>(null);
  const [apagando, setApagando] = useState<number | null>(null);
  const lista = useQuery({ queryKey: ["rede-visoes"], queryFn: () => api.get<ResumoVisaoRede[]>("/rede/visoes") });
  const recarregar = () => qc.invalidateQueries({ queryKey: ["rede-visoes"] });
  const salvar = useMutation({
    mutationFn: () => api.post<VisaoRede>("/rede/visoes", { nome, descricao: descricao || null, estado: estado(), posicoes: posicoes() }),
    onSuccess: (v) => {
      toast(`Visão “${v.nome}” salva.`);
      setNome("");
      setDescricao("");
      onSalva(v);
      recarregar();
    },
  });
  const atualizar = useMutation({
    mutationFn: (id: number) => api.patch<VisaoRede>(`/rede/visoes/${id}`, { estado: estado(), posicoes: posicoes() }),
    onSuccess: (v) => {
      toast(`Visão “${v.nome}” atualizada com a figura atual.`);
      recarregar();
    },
  });
  const renomear = useMutation({
    mutationFn: (x: { id: number; nome: string }) => api.patch<VisaoRede>(`/rede/visoes/${x.id}`, { nome: x.nome }),
    onSuccess: (v) => {
      setEditando(null);
      if (aberta?.id === v.id) onSalva(v);
      recarregar();
    },
  });
  const apagar = useMutation({
    mutationFn: (id: number) => api.delete(`/rede/visoes/${id}`),
    onSuccess: (_r, id) => {
      setApagando(null);
      onApagada(id);
      recarregar();
    },
  });
  const abrir = useMutation({ mutationFn: (id: number) => api.get<VisaoRede>(`/rede/visoes/${id}`), onSuccess: onAbrir });
  const erro = salvar.error ?? atualizar.error ?? renomear.error ?? apagar.error ?? abrir.error;
  return (
    <Gaveta onFechar={onFechar}>
      <div className="label">Análise</div>
      <div className="mt-1 pr-6 text-lg font-semibold">Visões salvas</div>
      <p className="mt-2 text-xs text-faint">
        Uma visão guarda o recorte (filtros, camadas, mínimo de itens, rede de uma pessoa, cor, comunidade destacada, aparelhos com as contas juntadas e contas
        separadas ou ocultas) e a posição de cada nó, para reabrir a mesma figura depois — e servir de base para o anexo do relatório. Vale para todos que abrem
        o caso.
      </p>
      {podeEditar && (
        <form
          className="mt-3 space-y-2 rounded-lg border border-border p-2.5"
          onSubmit={(e) => {
            e.preventDefault();
            if (nome.trim()) salvar.mutate();
          }}
        >
          <div className="label">Salvar a figura atual</div>
          <input className="input w-full" placeholder="Nome da visão" maxLength={120} value={nome} onChange={(e) => setNome(e.target.value)} />
          <textarea
            className="input min-h-14 w-full"
            placeholder="Descrição (opcional)"
            maxLength={2000}
            value={descricao}
            onChange={(e) => setDescricao(e.target.value)}
          />
          <div className="flex gap-2">
            <button type="submit" className="btn btn-primary flex-1 justify-center" disabled={!nome.trim() || salvar.isPending}>
              <Bookmark className="size-4" /> Salvar como nova
            </button>
            {aberta && (
              <button
                type="button"
                className="btn min-w-0 flex-1 justify-center"
                disabled={atualizar.isPending}
                onClick={() => atualizar.mutate(aberta.id)}
                title={`Troca o recorte e as posições de “${aberta.nome}” pelos atuais`}
              >
                <span className="truncate">Atualizar “{aberta.nome}”</span>
              </button>
            )}
          </div>
        </form>
      )}
      {erro && <Erro erro={erro} />}
      {lista.isLoading && <Carregando />}
      {lista.data?.length === 0 && <div className="mt-4 text-sm text-muted">Nenhuma visão salva neste caso.</div>}
      <div className="mt-3 space-y-2">
        {lista.data?.map((v) => (
          <div key={v.id} className={`rounded-lg border p-2.5 text-sm ${aberta?.id === v.id ? "border-accent" : "border-border"}`}>
            {editando?.id === v.id ? (
              <form
                className="flex gap-1"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (editando.nome.trim()) renomear.mutate(editando);
                }}
              >
                <input
                  className="input flex-1"
                  autoFocus
                  maxLength={120}
                  value={editando.nome}
                  onChange={(e) => setEditando({ id: v.id, nome: e.target.value })}
                />
                <button type="submit" className="btn" title="Salvar o nome">
                  <Check className="size-4" />
                </button>
                <button type="button" className="btn" onClick={() => setEditando(null)} title="Cancelar">
                  <X className="size-4" />
                </button>
              </form>
            ) : (
              <div className="flex items-center gap-1">
                <span className="flex-1 truncate font-semibold">{v.nome}</span>
                {podeEditar && (
                  <>
                    <button
                      type="button"
                      className="rounded p-1 text-faint hover:bg-surface-2 hover:text-text"
                      title="Renomear"
                      onClick={() => setEditando({ id: v.id, nome: v.nome })}
                    >
                      <Pencil className="size-3.5" />
                    </button>
                    {apagando === v.id ? (
                      <button
                        type="button"
                        className="chip border-danger px-1.5 py-0 text-danger"
                        onClick={() => apagar.mutate(v.id)}
                        onBlur={() => setApagando(null)}
                      >
                        Apagar?
                      </button>
                    ) : (
                      <button
                        type="button"
                        className="rounded p-1 text-faint hover:bg-surface-2 hover:text-danger"
                        title="Apagar a visão (o material do caso não muda)"
                        onClick={() => setApagando(v.id)}
                      >
                        <Trash2 className="size-3.5" />
                      </button>
                    )}
                  </>
                )}
              </div>
            )}
            {v.descricao && <div className="mt-0.5 text-xs text-muted">{v.descricao}</div>}
            <div className="mt-1 flex flex-wrap gap-1">
              {resumoEstado(v.estado, nomeNo).map((t) => (
                <span key={t} className="chip px-1.5 py-0 text-[0.625rem]">
                  {t}
                </span>
              ))}
            </div>
            <div className="mt-1 text-[0.6875rem] text-faint">
              {v.autor ? `${v.autor} · ` : ""}
              {dataHora(v.alterada_em)}
            </div>
            <button type="button" className="btn mt-2 w-full justify-center" disabled={abrir.isPending} onClick={() => abrir.mutate(v.id)}>
              {aberta?.id === v.id ? "Abrir de novo" : "Abrir"}
            </button>
          </div>
        ))}
      </div>
    </Gaveta>
  );
}
