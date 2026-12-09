import clsx from "clsx";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Check, Eye, Search, Sparkles, Undo2 } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import type { DossieDetalhe, DossieResumo, EntradaDossie } from "@/api/types";
import { Carregando, Erro, useToast, Vazio } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { data, dataHora, num, TIPO_CONVERSA } from "@/lib/format";
import { useDetalheCelular, VoltarCelular } from "@/lib/celular";
import { ESTADO_FIO, Pessoa, Refs, Secao, SemFonte, msgErro, useInvalidar } from "./comum";
import { ListaFatos } from "./Fatos";

// ─── Dossiês ─────────────────────────────────────────────────────────────────

function SituacaoDossie({ d }: { d: DossieResumo }) {
  if (!d.gerado_em) return <span className="chip py-0 text-[0.625rem] text-faint">sem dossiê</span>;
  if (d.desatualizado)
    return (
      <span className="chip border-warn/50 py-0 text-[0.625rem] text-warn" title="A triagem desta conversa mudou depois que o dossiê foi redigido">
        desatualizado
      </span>
    );
  if (d.revisado_por)
    return (
      <span className="chip border-ok/50 py-0 text-[0.625rem] text-ok" title={`Revisado por ${d.revisado_por}`}>
        <Check className="size-2.5" /> revisado
      </span>
    );
  return <span className="chip py-0 text-[0.625rem] text-muted">a revisar</span>;
}

function Dossie({ conversa, onAudio, onGerar }: { conversa: number; onAudio: (id: number) => void; onGerar: () => void }) {
  const { podeEditar } = useAuth();
  const toast = useToast();
  const invalidar = useInvalidar();
  const q = useQuery({
    queryKey: ["sintese-dossie", conversa],
    queryFn: () => api.get<DossieDetalhe>(`/sintese/dossies/${conversa}`),
  });
  const [nota, setNota] = useState<string | null>(null);
  const revisar = useMutation({
    mutationFn: (revisado: boolean) => api.post(`/sintese/dossies/${conversa}/revisao`, { revisado, nota: nota ?? q.data?.nota ?? null }),
    onSuccess: () => {
      invalidar();
      setNota(null);
      toast("Revisão registrada");
    },
    onError: (e) => toast(msgErro(e), "erro"),
  });
  if (q.isLoading) return <Carregando />;
  if (q.error) return <Erro erro={q.error} />;
  const r = q.data!;
  const aud = r.audios;
  const titulo = (
    <div className="flex flex-wrap items-start justify-between gap-3 px-6 pb-3 pt-5">
      <div>
        <div className="text-lg font-semibold">{r.conversa.nome ?? `Conversa #${r.conversa.id}`}</div>
        <div className="text-xs text-muted">
          {TIPO_CONVERSA[r.conversa.tipo] ?? r.conversa.tipo}
          {r.dossie && (
            <>
              {" "}
              · {r.dossie.periodo} · {num(r.itens)} áudios relevantes · redigido em {dataHora(r.gerado_em)} ({r.modelo})
            </>
          )}
        </div>
      </div>
      <div className="flex items-center gap-2">
        <Link to={`/conversas/${conversa}`} className="btn px-2.5 py-1 text-xs">
          <Eye className="size-3.5" /> Conversa
        </Link>
        {podeEditar && (
          <button className="btn px-2.5 py-1 text-xs" onClick={onGerar}>
            <Sparkles className="size-3.5" /> {r.dossie ? "Atualizar" : "Redigir"}
          </button>
        )}
      </div>
    </div>
  );
  if (!r.dossie)
    return (
      <div>
        {titulo}
        <Vazio titulo="Esta conversa ainda não tem dossiê">Use “Redigir” ou gere a síntese do caso.</Vazio>
      </div>
    );
  const d = r.dossie;
  const entradas = (lista: EntradaDossie[], comData = false) => (
    <ul className="space-y-2 text-sm">
      {lista.map((e, i) => (
        <li key={i} className="flex gap-3">
          {comData && <span className="w-20 shrink-0 font-mono text-xs leading-5 text-faint">{e.data ? data(e.data) : "—"}</span>}
          <span className="leading-5">
            {e.texto}
            <Refs ids={e.audios} audios={aud} onAudio={onAudio} />
            {e.sem_fonte && <SemFonte />}
          </span>
        </li>
      ))}
    </ul>
  );
  return (
    <div className="fade-in">
      {titulo}
      <div className="mx-6 mb-4 flex flex-wrap items-center gap-2 rounded-lg border border-border bg-surface-2 px-3 py-2 text-xs text-muted">
        <Sparkles className="size-3.5 text-accent" />
        Redigido pela IA a partir da triagem: confira nos áudios citados antes de usar.
        {r.desatualizado && <span className="text-warn">A triagem mudou depois da redação: atualize o dossiê.</span>}
        {!!r.refs_fora?.length && (
          <span className="text-warn">{r.refs_fora.length} item(ns) citado(s) são de fonte deixada fora do caso: refaça o dossiê.</span>
        )}
        {!!r.refs_invalidas && <span>{r.refs_invalidas} referência(s) a áudios inexistentes foram removidas.</span>}
      </div>
      <Secao titulo="Síntese">
        <div className="space-y-2.5 text-sm leading-6">
          {d.sintese.map((e, i) => (
            <p key={i}>
              {e.texto}
              <Refs ids={e.audios} audios={aud} onAudio={onAudio} />
              {e.sem_fonte && <SemFonte />}
            </p>
          ))}
        </div>
      </Secao>
      {!!d.pessoas.length && (
        <Secao titulo="Pessoas e papéis" n={d.pessoas.length}>
          <ul className="grid gap-x-6 gap-y-2 text-sm md:grid-cols-2">
            {d.pessoas.map((p, i) => (
              <li key={i} className="leading-5">
                <b className="font-medium">
                  <Pessoa p={p.identificacao} />
                </b>
                <span className="text-muted"> — {p.papel}</span>
                <Refs ids={p.audios} audios={aud} onAudio={onAudio} />
              </li>
            ))}
          </ul>
        </Secao>
      )}
      {!!d.cronologia.length && (
        <Secao titulo="Cronologia" n={d.cronologia.length}>
          {entradas(d.cronologia, true)}
        </Secao>
      )}
      {!!d.pontos_atencao.length && (
        <Secao titulo="Pontos de atenção" n={d.pontos_atencao.length}>
          {entradas(d.pontos_atencao)}
        </Secao>
      )}
      {!!r.fatos?.length && (
        <Secao titulo="Fatos extraídos" n={r.fatos.length}>
          <ListaFatos fatos={r.fatos} onAudio={onAudio} compacta />
        </Secao>
      )}
      {!!r.fios?.length && (
        <Secao titulo="Fios da conversa" n={r.fios.length}>
          <ul className="space-y-1.5 text-sm">
            {r.fios.map((f) => (
              <li key={f.id} className={clsx("flex gap-2", f.situacao === "encerrado" && "text-faint")}>
                <span className={clsx("mt-1.5 size-1.5 shrink-0 rounded-full", f.situacao === "aberto" ? "bg-warn" : "bg-border-strong")} />
                <span>
                  {f.texto}
                  {f.estado !== "pendente" && <span className="ml-1 text-xs text-muted">({ESTADO_FIO[f.estado].toLowerCase()})</span>}
                  {f.audio_inicio && <Refs ids={[f.audio_inicio]} audios={aud} onAudio={onAudio} />}
                </span>
              </li>
            ))}
          </ul>
        </Secao>
      )}
      <Secao titulo="Revisão do analista">
        {r.revisado_por ? (
          <div className="mb-2 text-sm">
            <Check className="mr-1 inline size-4 text-ok" />
            Revisado por <b>{r.revisado_por}</b> em {dataHora(r.revisado_em)}
          </div>
        ) : (
          <div className="mb-2 text-sm text-muted">Ainda não revisado.</div>
        )}
        {podeEditar && (
          <>
            <textarea
              className="input min-h-20 w-full text-sm"
              placeholder="Nota do analista sobre este dossiê (opcional)"
              value={nota ?? r.nota ?? ""}
              onChange={(e) => setNota(e.target.value)}
            />
            <div className="mt-2 flex gap-2">
              <button className="btn btn-primary px-3 py-1 text-xs" disabled={revisar.isPending} onClick={() => revisar.mutate(true)}>
                <Check className="size-3.5" /> {r.revisado_por ? "Salvar nota" : "Marcar como revisado"}
              </button>
              {r.revisado_por && (
                <button className="btn px-3 py-1 text-xs" disabled={revisar.isPending} onClick={() => revisar.mutate(false)}>
                  <Undo2 className="size-3.5" /> Desfazer revisão
                </button>
              )}
            </div>
          </>
        )}
      </Secao>
    </div>
  );
}

export function AbaDossies({
  sel,
  setSel,
  onAudio,
  onGerar,
}: {
  sel: number | null;
  setSel: (id: number) => void;
  onAudio: (id: number) => void;
  onGerar: (c?: number) => void;
}) {
  const q = useQuery({ queryKey: ["sintese-dossies"], queryFn: () => api.get<{ itens: DossieResumo[] }>("/sintese/dossies") });
  const [busca, setBusca] = useState("");
  const itens = useMemo(() => (q.data?.itens ?? []).filter((d) => !busca || (d.nome ?? "").toLowerCase().includes(busca.toLowerCase())), [q.data, busca]);
  const cel = useDetalheCelular();
  if (q.isLoading) return <Carregando />;
  if (q.error) return <Erro erro={q.error} />;
  if (!q.data?.itens.length) return <Vazio titulo="Nenhuma conversa com áudios relevantes">Rode a análise por LLM (Triagem por IA) antes da síntese.</Vazio>;
  const atual = sel ?? itens[0]?.conversa_id ?? null;
  return (
    <div className="k-md flex min-h-0 flex-1" data-detalhe={cel.detalhe}>
      <div className="k-md-lista flex w-80 shrink-0 flex-col border-r border-border">
        <div className="relative border-b border-border p-2">
          <Search className="absolute left-4 top-1/2 size-3.5 -translate-y-1/2 text-faint" />
          <input className="input w-full py-1 pl-7 text-sm" placeholder="Filtrar conversas" value={busca} onChange={(e) => setBusca(e.target.value)} />
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto">
          {itens.map((d) => (
            <button
              key={d.conversa_id}
              onClick={() => {
                setSel(d.conversa_id);
                cel.abrir();
              }}
              className={clsx("block w-full border-b border-border px-3 py-2.5 text-left hover:bg-surface-2", atual === d.conversa_id && "bg-accent-soft/40")}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="truncate text-sm font-medium">{d.nome ?? `Conversa #${d.conversa_id}`}</span>
                <SituacaoDossie d={d} />
              </div>
              <div className="mt-0.5 text-xs text-muted">
                {num(d.relevantes)} relevantes{d.rel3 ? <span className="text-danger"> · {num(d.rel3)} muito</span> : null}
                {d.fatos ? ` · ${num(d.fatos)} fatos` : ""}
                {d.fios_abertos ? <span className="text-warn"> · {num(d.fios_abertos)} fios abertos</span> : null}
              </div>
              <div className="text-[0.6875rem] text-faint">
                {data(d.inicio)} – {data(d.fim)}
              </div>
            </button>
          ))}
        </div>
      </div>
      <div className="k-md-detalhe min-w-0 flex-1 overflow-y-auto">
        <div className="k-voltar-faixa hidden">
          <VoltarCelular rotulo="Dossiês" onClick={cel.voltar} />
        </div>
        {atual != null && <Dossie key={atual} conversa={atual} onAudio={onAudio} onGerar={() => onGerar(atual)} />}
      </div>
    </div>
  );
}
