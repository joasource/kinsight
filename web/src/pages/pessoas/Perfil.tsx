import clsx from "clsx";
import { useMutation, useQuery } from "@tanstack/react-query";
import { AudioLines, Check, GitMerge, Plus, Target, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import type { EntidadePerfil, TipoIdentificador } from "@/api/types";
import { Carregando, Erro, RelBadge, useToast } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { data, dataHora, num } from "@/lib/format";
import { AlvoChip, ORIGEM, Secao, SeletorEntidade, TIPOS, TIPOS_ID, useInvalidar } from "./comum";

export function Perfil({ id, onAudio, onSel }: { id: number; onAudio: (id: number, conversa?: number | null) => void; onSel: (id: number) => void }) {
  const { podeEditar } = useAuth();
  const toast = useToast();
  const invalidar = useInvalidar();
  const {
    data: p,
    error,
    isLoading,
  } = useQuery({
    queryKey: ["entidade", id],
    queryFn: () => api.get<EntidadePerfil>(`/entidades/${id}`),
  });
  const [novoTipo, setNovoTipo] = useState<TipoIdentificador>("apelido");
  const [novoValor, setNovoValor] = useState("");
  const [mesclar, setMesclar] = useState<number | null>(null);
  const [desc, setDesc] = useState<string | null>(null);
  useEffect(() => setDesc(null), [id]);

  const erro = (e: unknown) => toast(e instanceof Error ? e.message : "Erro", "erro");
  const editar = useMutation({
    mutationFn: (body: Record<string, unknown>) => api.patch<EntidadePerfil>(`/entidades/${id}`, body),
    onSuccess: invalidar,
    onError: erro,
  });
  const addId = useMutation({
    mutationFn: () => api.post(`/entidades/${id}/ids`, { tipo: novoTipo, valor: novoValor }),
    onSuccess: () => {
      setNovoValor("");
      invalidar();
    },
    onError: erro,
  });
  const remId = useMutation({ mutationFn: (i: number) => api.delete(`/entidades/ids/${i}`), onSuccess: invalidar, onError: erro });
  const decidir = useMutation({
    mutationFn: (itens: { objeto: string; id: number; decisao: string }[]) => api.post("/entidades/decidir", { itens }),
    onSuccess: invalidar,
    onError: erro,
  });
  const fundir = useMutation({
    mutationFn: (outra: number) => api.post(`/entidades/${id}/mesclar`, { outra }),
    onSuccess: () => {
      setMesclar(null);
      toast("Cadastros mesclados.");
      invalidar();
    },
    onError: erro,
  });

  if (isLoading) return <Carregando />;
  if (error || !p)
    return (
      <div className="p-6">
        <Erro erro={error} />
      </div>
    );

  return (
    <div className="pb-8">
      <div className="px-6 pb-4 pt-5">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-lg font-semibold">{p.nome}</h2>
          {p.alvo && <AlvoChip />}
          <span className="chip py-0 text-[0.625rem]">{TIPOS[p.tipo]}</span>
          {p.estado !== "ativa" && <span className="chip py-0 text-[0.625rem] text-warn">{p.estado}</span>}
        </div>
        <div className="mt-1 text-xs text-faint">
          Cadastrado por {ORIGEM[p.origem] ?? p.origem}
          {p.criado_por ? ` · ${p.criado_por}` : ""} · {dataHora(p.criado_em)}
        </div>
        {podeEditar ? (
          <textarea
            className="input mt-3 min-h-14 w-full text-sm"
            placeholder="Descrição / papel no caso"
            value={desc ?? p.descricao ?? ""}
            onChange={(e) => setDesc(e.target.value)}
            onBlur={() => desc != null && desc !== (p.descricao ?? "") && editar.mutate({ descricao: desc || null })}
          />
        ) : (
          p.descricao && <p className="mt-2 text-sm text-muted">{p.descricao}</p>
        )}
        {p.justificativa && <p className="mt-2 text-xs italic text-faint">Motivo da sugestão: {p.justificativa}</p>}
        <div className="mt-3 flex flex-wrap gap-2">
          <Link to={`/explorar?entidade=${p.id}`} className="btn text-xs">
            <AudioLines className="size-3.5" /> Ver áudios no Explorador
          </Link>
          {podeEditar && (
            <>
              <button className="btn text-xs" onClick={() => editar.mutate({ alvo: !p.alvo })}>
                <Target className="size-3.5" /> {p.alvo ? "Não é alvo" : "Marcar como alvo"}
              </button>
              <button
                className="btn text-xs"
                onClick={() => {
                  const n = prompt("Nome:", p.nome);
                  if (n?.trim() && n.trim() !== p.nome) editar.mutate({ nome: n.trim() });
                }}
              >
                Renomear
              </button>
            </>
          )}
        </div>
      </div>

      <Secao titulo="Identificadores">
        <div className="flex flex-wrap gap-1.5">
          {p.ids.map((i) => (
            <span
              key={i.id}
              className={clsx("chip", i.estado === "sugerido" && "border-dashed text-warn")}
              title={`Origem: ${ORIGEM[i.origem] ?? i.origem}${i.estado === "sugerido" ? " · sugerido" : ""}`}
            >
              <span className="text-faint">{TIPOS_ID[i.tipo]}:</span> {i.exibicao}
              {podeEditar && i.estado === "sugerido" && (
                <button className="ml-0.5 text-ok" title="Confirmar" onClick={() => decidir.mutate([{ objeto: "id", id: i.id, decisao: "confirmar" }])}>
                  <Check className="size-3" />
                </button>
              )}
              {podeEditar && (
                <button className="ml-0.5 text-faint hover:text-danger" title="Remover" onClick={() => remId.mutate(i.id)}>
                  <X className="size-3" />
                </button>
              )}
            </span>
          ))}
        </div>
        {podeEditar && (
          <div className="mt-2 flex gap-1.5">
            <select className="input w-32 py-1 text-xs" value={novoTipo} onChange={(e) => setNovoTipo(e.target.value as TipoIdentificador)}>
              {Object.entries(TIPOS_ID).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
            <input
              className="input flex-1 py-1 text-xs"
              value={novoValor}
              onChange={(e) => setNovoValor(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && novoValor.trim() && addId.mutate()}
              placeholder="Acrescentar identificador"
            />
            <button className="btn px-2 py-1 text-xs" disabled={!novoValor.trim()} onClick={() => addId.mutate()}>
              <Plus className="size-3.5" />
            </button>
          </div>
        )}
      </Secao>

      {(p.contas.length > 0 || p.conversas.length > 0) && (
        <Secao titulo="Participação direta (pelo telefone)">
          {p.contas.map((c) => (
            <div key={c.id} className="text-sm">
              Titular da conta apreendida <b>{c.rotulo || c.telefone}</b>
              {c.email && <span className="text-faint"> · {c.email}</span>}
            </div>
          ))}
          {p.conversas.map((c) => (
            <Link key={c.id} to={`/conversas/${c.id}`} className="flex items-center justify-between rounded-lg px-2 py-1.5 text-sm hover:bg-surface-2">
              <span>
                Interlocutor em <b>{c.nome}</b>
              </span>
              <span className="text-xs text-faint">
                {num(c.n)} áudios · {data(c.inicio)} a {data(c.fim)}
              </span>
            </Link>
          ))}
        </Secao>
      )}

      <Secao titulo="Citado como">
        {p.resolucoes.length === 0 ? (
          <p className="text-sm text-faint">Nenhuma menção ligada a este cadastro. Use as abas Sugestões ou Não identificados.</p>
        ) : (
          <div className="space-y-1">
            {p.resolucoes.map((r) => (
              <div key={r.id} className="flex items-center gap-2 text-sm">
                <span className={clsx("font-medium", r.estado === "sugerido" && "text-warn")}>“{r.valor}”</span>
                <span className="text-faint">{r.conversa ? `em ${r.conversa}` : "em todas as conversas"}</span>
                <span className="text-xs text-faint">· {num(r.n)} citações</span>
                {r.estado === "sugerido" ? (
                  <span className="chip py-0 text-[0.625rem] text-warn">sugerido ({ORIGEM[r.origem] ?? r.origem})</span>
                ) : (
                  <span className="text-[0.625rem] text-faint">confirmado por {r.decidido_por}</span>
                )}
              </div>
            ))}
          </div>
        )}
      </Secao>

      <Secao titulo={`Áudios em que é citado (${p.citacoes.length})`}>
        {p.citacoes.length === 0 ? (
          <p className="text-sm text-faint">Só contam as identificações confirmadas.</p>
        ) : (
          <div className="max-h-96 space-y-0.5 overflow-y-auto">
            {p.citacoes.map((c) => (
              <button
                key={c.id}
                onClick={() => onAudio(c.id, c.conversa_id)}
                className="flex w-full gap-3 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-surface-2"
              >
                <span className="w-20 shrink-0 font-mono text-xs text-faint">{data(c.ts_local)}</span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-xs text-faint">
                    {c.conversa} · como “{c.como}”
                  </span>
                  <span className="line-clamp-2 text-muted">{c.resumo || "—"}</span>
                </span>
                <RelBadge n={c.relevancia} compacto />
              </button>
            ))}
          </div>
        )}
      </Secao>

      {p.coocorrencias.length > 0 && (
        <Secao titulo="Aparece junto com">
          <div className="flex flex-wrap gap-1.5">
            {p.coocorrencias.map((c) => (
              <button key={c.id} className="chip hover:border-accent" onClick={() => onSel(c.id)}>
                {c.nome} <span className="text-faint">· {c.n}</span>
                {c.alvo && <Target className="size-2.5 text-danger" />}
              </button>
            ))}
          </div>
        </Secao>
      )}

      {podeEditar && (
        <Secao titulo="Mesmo indivíduo cadastrado duas vezes?">
          <div className="flex gap-2">
            <div className="flex-1">
              <SeletorEntidade valor={mesclar} onChange={setMesclar} excluir={p.id} placeholder="Trazer para este cadastro…" />
            </div>
            <button
              className="btn"
              disabled={mesclar == null || fundir.isPending}
              onClick={() => mesclar != null && confirm("Juntar os dois cadastros neste? Identificadores e citações serão unidos.") && fundir.mutate(mesclar)}
            >
              <GitMerge className="size-4" /> Mesclar
            </button>
          </div>
          {p.mesclou.length > 0 && <p className="mt-2 text-xs text-faint">Já incorporou: {p.mesclou.map((m) => m.nome).join(", ")}</p>}
        </Secao>
      )}
    </div>
  );
}
