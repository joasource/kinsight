import clsx from "clsx";
import { useMutation, useQuery } from "@tanstack/react-query";
import { AudioWaveform, CheckCheck, Combine, Mic, Pause, Pencil, Play, ShieldAlert, Split, TriangleAlert, Undo2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, previaDe, urlArquivo } from "@/api/client";
import type { Tarefa, VozDetalhe, VozesFortes, VozesSituacao } from "@/api/types";
import AudioDrawer from "@/components/AudioDrawer";
import { Cabecalho } from "@/components/Layout";
import Player from "@/components/Player";
import VozIdentidade, { msgErro, TIPO_SUGESTAO, useInvalidarVozes } from "@/components/VozIdentidade";
import { Carregando, Erro, Modal, RelBadge, useToast, Vazio } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { data, dataHora, dur, num } from "@/lib/format";
import { VoltarCelular } from "@/lib/celular";

const pct = (x: number | null) => (x == null ? "—" : `${Math.round(x * 100)}%`);

function Agrupar({ onClose }: { onClose: () => void }) {
  const nav = useNavigate();
  const toast = useToast();
  const [limiar, setLimiar] = useState("");
  const [soAgrupar, setSoAgrupar] = useState(false);
  const params = { limiar: limiar ? Number(limiar.replace(",", ".")) : null, so_agrupar: soAgrupar };
  const previa = useQuery({
    queryKey: ["previa-vozes", params],
    queryFn: () => previaDe("agrupar_vozes", params),
  });
  const criar = useMutation({
    mutationFn: () => api.post<Tarefa>("/tarefas", { operacao: "agrupar_vozes", parametros: params }),
    onSuccess: (t) => nav(`/tarefas/${t.id}`),
    onError: (e) => toast(msgErro(e), "erro"),
  });
  return (
    <Modal titulo="Agrupar vozes" onClose={onClose}>
      <p className="text-sm text-muted">
        Calcula a impressão de voz de cada áudio (local, na GPU), agrupa os áudios pela voz e sugere quais vozes são dos titulares das contas e dos contatos.
        Identidades confirmadas e ajustes que você fez são mantidos.
      </p>
      <div className="mt-4 space-y-3 text-sm">
        <label className="flex items-center gap-2">
          Limiar de semelhança
          <input
            className="input w-20 py-1"
            placeholder={previa.data ? String(previa.data.limiar) : "0.5"}
            value={limiar}
            onChange={(e) => setLimiar(e.target.value)}
          />
          <span className="text-xs text-faint">maior = vozes mais estritas, mais áudios sem voz definida</span>
        </label>
        <label className="flex items-center gap-2">
          <input type="checkbox" className="accent-[var(--accent)]" checked={soAgrupar} onChange={(e) => setSoAgrupar(e.target.checked)} />
          Só reagrupar (sem calcular impressões de voz novas)
        </label>
        <div className="rounded-lg bg-surface-2 p-3">
          {previa.data ? (
            <>
              {num(previa.data.pendentes)} áudios a processar ({String(previa.data.horas_audio).replace(".", ",")} h, ~
              {Math.max(1, Math.round(previa.data.segundos / 60))} min) · {num(previa.data.com_vetor)} já com impressão de voz
            </>
          ) : previa.error ? (
            <Erro erro={previa.error} />
          ) : (
            "Calculando…"
          )}
        </div>
      </div>
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn" onClick={onClose}>
          Cancelar
        </button>
        <button className="btn btn-primary" disabled={!previa.data || criar.isPending} onClick={() => criar.mutate()}>
          <AudioWaveform className="size-4" /> Iniciar
        </button>
      </div>
    </Modal>
  );
}

/** Aceite em lote das sugestões "voz do remetente" fortes (regra, não IA): prévia com escolha, cada uma auditada. */
function AceitarFortes({ onClose }: { onClose: () => void }) {
  const toast = useToast();
  const invalidar = useInvalidarVozes();
  const q = useQuery({ queryKey: ["vozes", "fortes"], queryFn: () => api.get<VozesFortes>("/vozes/fortes") });
  const [fora, setFora] = useState<Set<number>>(new Set());
  const itens = q.data?.itens ?? [];
  const escolhidas = itens.filter((f) => !fora.has(f.sugestao_id));
  const aceitar = useMutation({
    mutationFn: () => api.post<{ aceitas: number }>("/vozes/fortes/aceitar", { ids: escolhidas.map((f) => f.sugestao_id) }),
    onSuccess: (r) => {
      invalidar();
      toast(`${num(r.aceitas)} vozes identificadas pelo remetente`);
      onClose();
    },
    onError: (e) => toast(msgErro(e), "erro"),
  });
  return (
    <Modal titulo="Aceitar sugestões fortes por remetente" onClose={onClose} largura="max-w-2xl">
      <p className="text-sm text-muted">
        Vozes em que quase todos os áudios originais (não encaminhados) vêm de um mesmo número, segundo a base de mensagens. Cada voz é associada à pessoa com
        esse telefone ou a uma pessoa nova. Cada identificação fica na auditoria e pode ser desfeita em Vozes.
      </p>
      {q.isLoading ? (
        <Carregando />
      ) : q.error ? (
        <Erro erro={q.error} />
      ) : !itens.length ? (
        <div className="mt-4 text-sm text-muted">Nenhuma sugestão forte pendente.</div>
      ) : (
        <div className="mt-3 max-h-96 divide-y divide-border overflow-y-auto rounded-lg border border-border">
          {itens.map((f) => (
            <label key={f.sugestao_id} className="flex cursor-pointer items-center gap-3 px-3 py-2 text-sm hover:bg-surface-2">
              <input
                type="checkbox"
                className="accent-[var(--accent)]"
                checked={!fora.has(f.sugestao_id)}
                onChange={() =>
                  setFora((s) => {
                    const n = new Set(s);
                    if (n.has(f.sugestao_id)) n.delete(f.sugestao_id);
                    else n.add(f.sugestao_id);
                    return n;
                  })
                }
              />
              <span className="w-20 shrink-0 font-medium">{f.voz}</span>
              <span className="min-w-0 flex-1 truncate">
                {f.acao === "cadastrar" ? "cadastrar " : "= "}
                <b>{f.pessoa}</b> <span className="text-xs text-faint">{f.telefone_fmt}</span>
              </span>
              <span className="shrink-0 font-mono text-xs text-muted" title="Áudios originais do remetente nesta voz / com voz definida">
                {f.apoio}/{f.total}
              </span>
            </label>
          ))}
        </div>
      )}
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn" onClick={onClose}>
          Cancelar
        </button>
        <button className="btn btn-primary" disabled={!escolhidas.length || aceitar.isPending} onClick={() => aceitar.mutate()}>
          <CheckCheck className="size-4" /> Aceitar {num(escolhidas.length)}
        </button>
      </div>
    </Modal>
  );
}

/** Quem enviou os áudios desta voz, segundo a fonte: originais e de terceiros (encaminhados e cópias). */
function Remetentes({ v }: { v: VozDetalhe }) {
  if (!v.remetentes.length) return null;
  return (
    <section className="border-t border-border px-6 py-4">
      <div className="label mb-1">Remetentes desta voz (segundo a base de mensagens)</div>
      <p className="mb-2 text-xs text-muted">
        Originais: áudios enviados pelo próprio número. De terceiros: encaminhados ou cópias de áudio enviado antes por outra pessoa — não dizem quem fala.
        {v.divergentes > 0 && (
          <span className="text-warn"> {num(v.divergentes)} áudios desta voz vêm de um remetente cuja voz é outra (no topo da lista de áudios).</span>
        )}
      </p>
      <div className="space-y-1">
        {v.remetentes.slice(0, 12).map((r) => (
          <div key={r.chave} className="flex items-center gap-3 text-sm">
            <span className="min-w-0 flex-1 truncate">
              {r.nome ? (
                <>
                  {r.nome} <span className="text-xs text-faint">{r.rotulo}</span>
                </>
              ) : (
                r.rotulo
              )}
            </span>
            <span className="shrink-0 font-mono text-xs">{num(r.originais)} originais</span>
            <span className="w-24 shrink-0 text-right font-mono text-xs text-faint">{r.terceiros ? `${num(r.terceiros)} de terceiros` : ""}</span>
          </div>
        ))}
        {v.remetentes.length > 12 && <div className="text-xs text-faint">+{v.remetentes.length - 12} remetentes</div>}
      </div>
    </section>
  );
}

/** Vozes com centro parecido (candidatas ao mesmo falante) e vozes já fundidas nesta. */
function MesmaVoz({ v, onAudio }: { v: VozDetalhe; onAudio: (id: number) => void }) {
  const { podeEditar } = useAuth();
  const toast = useToast();
  const invalidar = useInvalidarVozes();
  const fundir = useMutation({
    mutationFn: (origem: number) => api.post(`/vozes/${v.id}/fundir`, { origem }),
    onSuccess: () => {
      invalidar();
      toast("Vozes fundidas; a fusão vale também nos próximos agrupamentos.");
    },
    onError: (e) => toast(msgErro(e), "erro"),
  });
  const separar = useMutation({
    mutationFn: (origem: number) => api.post(`/vozes/${origem}/separar`, {}),
    onSuccess: () => {
      invalidar();
      toast("Vozes separadas; não serão fundidas de novo.");
    },
    onError: (e) => toast(msgErro(e), "erro"),
  });
  if (!v.parecidas.length && !v.fundidas.length) return null;
  return (
    <section className="border-t border-border px-6 py-4">
      {v.fundidas.length > 0 && (
        <div className="mb-4">
          <div className="label mb-2">Vozes fundidas nesta ({v.fundidas.length})</div>
          <div className="space-y-1.5">
            {v.fundidas.map((f) => (
              <div key={f.id} className="flex items-center justify-between gap-3 text-sm">
                <span>
                  <Combine className="mr-1.5 inline size-3.5 text-faint" />
                  {f.rotulo}
                  <span className="text-xs text-faint">
                    {" "}
                    · por {f.decidido_por ?? "—"} em {data(f.decidido_em)}
                  </span>
                </span>
                {podeEditar && (
                  <button
                    className="btn px-2 py-0.5 text-xs"
                    disabled={separar.isPending}
                    title="A voz volta a existir com os áudios mais parecidos com ela, e as duas não serão fundidas de novo"
                    onClick={() => separar.mutate(f.id)}
                  >
                    <Split className="size-3.5" /> Separar
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
      {v.parecidas.length > 0 && (
        <>
          <div className="label mb-1">Parece a mesma voz?</div>
          <p className="mb-2 text-xs text-muted">Vozes com timbre parecido que não foram juntadas automaticamente. Ouça as amostras antes de fundir.</p>
          <div className="space-y-2">
            {v.parecidas.map((p) => (
              <div key={p.id} className="card p-3">
                <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
                  <span className="flex min-w-0 flex-wrap items-center gap-1.5">
                    <Link to={`/vozes?voz=${p.id}`} className="font-medium hover:text-accent hover:underline">
                      {p.estado === "confirmada" && p.entidade ? p.entidade : p.rotulo}
                    </Link>
                    <span className="text-xs text-muted">
                      {num(p.n_audios)} áudios · {num(p.n_conversas)} conversas
                    </span>
                    <span className={clsx("chip py-0 text-[0.625rem]", p.similaridade >= 0.7 ? "text-warn" : "")} title="Semelhança entre os centros das vozes">
                      semelhança {p.similaridade.toFixed(2)}
                    </span>
                    {p.separada && <span className="chip py-0 text-[0.625rem]">separada por você</span>}
                  </span>
                  {podeEditar && !p.separada && (
                    <button
                      className="btn px-2 py-0.5 text-xs"
                      disabled={fundir.isPending}
                      onClick={() => fundir.mutate(p.id)}
                      title={`Juntar ${p.rotulo} nesta voz`}
                    >
                      <Combine className="size-3.5" /> Fundir nesta voz
                    </button>
                  )}
                </div>
                {p.amostra != null && (
                  <div className="mt-2">
                    <button className="mb-1 font-mono text-[0.6875rem] text-muted hover:text-accent" onClick={() => onAudio(p.amostra!)}>
                      #{p.amostra}
                    </button>
                    <Player id={p.amostra} />
                  </div>
                )}
              </div>
            ))}
          </div>
        </>
      )}
    </section>
  );
}

/** Um tocador só para as listas de áudios: ouvir sem abrir o painel do item; tocar outro interrompe o anterior. */
function useOuvir() {
  const audio = useRef<HTMLAudioElement | null>(null);
  const [tocando, setTocando] = useState<number | null>(null);
  // Trocar de voz (ou sair da página) não pode deixar o som tocando sem botão para parar.
  useEffect(() => () => audio.current?.pause(), []);
  const tocar = (id: number) => {
    if (!audio.current) {
      audio.current = new Audio();
      audio.current.onended = () => setTocando(null);
    }
    if (tocando === id) {
      audio.current.pause();
      setTocando(null);
    } else {
      audio.current.src = urlArquivo(id);
      // Trocar de áudio rejeita o play() anterior: só limpa se o que falhou ainda é o atual.
      audio.current.play().catch(() => setTocando((t) => (t === id ? null : t)));
      setTocando(id);
    }
  };
  return { tocando, tocar };
}

function BotaoOuvir({ tocando, onClick }: { tocando: boolean; onClick: () => void }) {
  const rotulo = tocando ? "Pausar" : "Ouvir";
  return (
    <button
      className="grid size-7 shrink-0 place-items-center rounded-full bg-surface-3 text-accent transition hover:bg-accent hover:text-accent-ink"
      title={rotulo}
      aria-label={rotulo}
      onClick={onClick}
    >
      {tocando ? <Pause className="size-3" /> : <Play className="ml-0.5 size-3" />}
    </button>
  );
}

function Detalhe({ id, amostras, onAudio }: { id: number; amostras: number[]; onAudio: (id: number) => void }) {
  const { podeEditar } = useAuth();
  const toast = useToast();
  const invalidar = useInvalidarVozes();
  const q = useQuery({ queryKey: ["voz", id], queryFn: () => api.get<VozDetalhe>(`/vozes/${id}`) });
  const [rotulo, setRotulo] = useState<string | null>(null);
  const { tocando, tocar } = useOuvir();
  const renomear = useMutation({
    mutationFn: () => api.patch(`/vozes/${id}`, { rotulo }),
    onSuccess: () => {
      invalidar();
      setRotulo(null);
    },
    onError: (e) => toast(msgErro(e), "erro"),
  });
  const devolver = useMutation({
    mutationFn: (audio: number) => api.post(`/vozes/audio/${audio}`, { voz_id: id }),
    onSuccess: () => {
      invalidar();
      toast("Áudio devolvido a esta voz");
    },
    onError: (e) => toast(msgErro(e), "erro"),
  });
  const tirar = useMutation({
    mutationFn: (audio: number) => api.post(`/vozes/audio/${audio}`, {}),
    onSuccess: (_r, audio) => {
      invalidar();
      toast("Áudio retirado desta voz (não volta a ela num novo agrupamento)", "ok", { rotulo: "Desfazer", fazer: () => devolver.mutate(audio) });
    },
    onError: (e) => toast(msgErro(e), "erro"),
  });
  if (q.isLoading) return <Carregando />;
  if (q.error) return <Erro erro={q.error} />;
  const v = q.data!;
  return (
    <div className="fade-in">
      <div className="flex flex-wrap items-start justify-between gap-3 px-6 pb-3 pt-5">
        {rotulo != null ? (
          <div className="flex gap-2">
            <input className="input py-1" value={rotulo} maxLength={80} onChange={(e) => setRotulo(e.target.value)} />
            <button className="btn px-2 py-1 text-xs" disabled={!rotulo.trim()} onClick={() => renomear.mutate()}>
              Salvar
            </button>
            <button className="btn px-2 py-1 text-xs" onClick={() => setRotulo(null)}>
              <X className="size-3.5" />
            </button>
          </div>
        ) : (
          <div>
            <div className="text-lg font-semibold">
              {v.rotulo}
              {podeEditar && (
                <button className="btn btn-ghost ml-1 p-1" title="Renomear" onClick={() => setRotulo(v.rotulo)}>
                  <Pencil className="size-3.5" />
                </button>
              )}
            </div>
            <div className="text-xs text-muted">
              {num(v.n_audios)} áudios · {num(v.n_conversas)} conversas · coesão {v.coesao?.toFixed(2) ?? "—"}
            </div>
          </div>
        )}
      </div>
      {!!amostras.length && (
        <section className="border-t border-border px-6 py-4">
          <div className="label mb-2">Amostras (os áudios mais típicos desta voz)</div>
          <div className="space-y-2">
            {amostras.map((a) => (
              <div key={a}>
                <button className="mb-1 font-mono text-[0.6875rem] text-muted hover:text-accent" onClick={() => onAudio(a)}>
                  #{a}
                </button>
                <Player id={a} />
              </div>
            ))}
          </div>
        </section>
      )}
      <VozIdentidade v={v} />
      <Remetentes v={v} />
      <MesmaVoz v={v} onAudio={onAudio} />
      <section className="border-t border-border px-6 py-4">
        <div className="label mb-2">Conversas</div>
        <div className="flex flex-wrap gap-1.5">
          {v.conversas.slice(0, 40).map((c) => (
            <Link
              key={c.conversa_id}
              to={`/conversas/${c.conversa_id}?voz=${v.id}`}
              title="Abrir a conversa filtrada por esta voz"
              className="chip hover:border-accent"
            >
              {c.conversa ?? `#${c.conversa_id}`} <span className="text-faint">{c.audios}</span>
            </Link>
          ))}
          {v.conversas.length > 40 && <span className="text-xs text-faint">+{v.conversas.length - 40}</span>}
        </div>
      </section>
      <section className="border-t border-border px-6 py-4">
        <div className="label mb-2">Áudios ({num(v.audios.length)})</div>
        <div className="divide-y divide-border">
          {v.audios.map((a) => (
            <div key={a.id} className="flex items-center gap-3 py-1.5 text-sm">
              <BotaoOuvir tocando={tocando === a.id} onClick={() => tocar(a.id)} />
              <button
                className={clsx("flex min-w-0 flex-1 items-center gap-3 text-left hover:text-accent", tocando === a.id && "text-accent")}
                onClick={() => onAudio(a.id)}
              >
                <span className="w-20 shrink-0 font-mono text-xs text-faint">{data(a.ts_local)}</span>
                <RelBadge n={a.relevancia} compacto />
                <span className="w-12 shrink-0 text-xs text-muted">{dur(a.duracao)}</span>
                <span className="min-w-0 flex-1 truncate">{a.resumo || <span className="text-faint">{a.conversa}</span>}</span>
              </button>
              {a.confere_remetente === 0 && (
                <span
                  className="chip shrink-0 py-0 text-[0.625rem] text-warn"
                  title={`Enviado por ${a.remetente ?? "?"}, cuja voz (a da maioria dos áudios originais dele) é outra`}
                >
                  <TriangleAlert className="size-3" /> voz diferente do remetente
                </span>
              )}
              <span className="shrink-0 font-mono text-[0.625rem] text-faint" title={a.fixo ? "posto nesta voz pelo analista" : "semelhança com a voz"}>
                {a.fixo ? "analista" : a.similaridade?.toFixed(2)}
              </span>
              {podeEditar && (
                <button className="btn btn-ghost shrink-0 p-1 text-faint hover:text-danger" title="Não é esta voz" onClick={() => tirar.mutate(a.id)}>
                  <X className="size-3.5" />
                </button>
              )}
            </div>
          ))}
        </div>
      </section>
      {v.retirados.length > 0 && (
        <section className="border-t border-border px-6 py-4" aria-label="Retirados desta voz">
          <div className="label mb-2">Retirados desta voz ({num(v.retirados.length)})</div>
          <div className="divide-y divide-border">
            {v.retirados.map((a) => (
              <div key={a.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-1.5 text-sm">
                <BotaoOuvir tocando={tocando === a.id} onClick={() => tocar(a.id)} />
                <button
                  className={clsx("flex min-w-0 flex-1 basis-64 items-center gap-3 text-left hover:text-accent", tocando === a.id && "text-accent")}
                  onClick={() => onAudio(a.id)}
                >
                  <span className="w-20 shrink-0 font-mono text-xs text-faint">{data(a.ts_local)}</span>
                  <RelBadge n={a.relevancia} compacto />
                  <span className="w-12 shrink-0 text-xs text-muted">{dur(a.duracao)}</span>
                  <span className="min-w-0 flex-1 truncate">{a.resumo || <span className="text-faint">{a.conversa}</span>}</span>
                </button>
                {a.voz_atual_id != null && (
                  <Link to={`/vozes?voz=${a.voz_atual_id}`} className="chip shrink-0 py-0 text-[0.625rem] hover:border-accent">
                    hoje em {a.voz_atual}
                  </Link>
                )}
                <span className="shrink-0 text-xs text-faint">
                  tirado por {a.usuario ?? "—"} em {dataHora(a.criado_em)}
                </span>
                {podeEditar && (
                  <button
                    className="btn shrink-0 px-2 py-0.5 text-xs"
                    disabled={devolver.isPending}
                    title={a.voz_atual_id != null ? `Volta para esta voz e sai de ${a.voz_atual}` : "Volta para esta voz"}
                    onClick={() => devolver.mutate(a.id)}
                  >
                    <Undo2 className="size-3.5" /> Devolver
                  </button>
                )}
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}

export default function Vozes() {
  const { podeEditar } = useAuth();
  const [sp, setSp] = useSearchParams();
  const sel = sp.get("voz") ? Number(sp.get("voz")) : null;
  const audio = sp.get("audio") ? Number(sp.get("audio")) : null;
  const [agrupar, setAgrupar] = useState(false);
  const [fortes, setFortes] = useState(false);
  const q = useQuery({ queryKey: ["vozes"], queryFn: () => api.get<VozesSituacao>("/vozes") });
  const setParam = (k: string, v: string | null) =>
    setSp(
      (p) => {
        const n = new URLSearchParams(p);
        if (v == null) n.delete(k);
        else n.set(k, v);
        return n;
      },
      { replace: true },
    );
  const s = q.data;
  const atual = sel ?? s?.itens[0]?.id ?? null;
  const vozAtual = s?.itens.find((v) => v.id === atual);
  // Conversa sem áudio com impressão de voz não tem o que conferir (só mostrava "—" e empurrava a lista de vozes para baixo).
  const validacao = (s?.validacao ?? []).filter((v) => v.explicado != null);
  return (
    <div className="flex h-full">
      <div className="flex min-w-0 flex-1 flex-col">
        <Cabecalho titulo="Vozes" sub="Áudios agrupados pela voz, com sugestões de quem é cada voz: pista para orientar a análise, não perícia de locutor.">
          {podeEditar && (
            <button className="btn btn-primary" onClick={() => setAgrupar(true)}>
              <AudioWaveform className="size-4" /> Agrupar vozes
            </button>
          )}
        </Cabecalho>
        {q.isLoading ? (
          <Carregando />
        ) : q.error ? (
          <Erro erro={q.error} />
        ) : !s?.itens.length ? (
          <Vazio titulo="Nenhuma voz agrupada ainda">Use “Agrupar vozes” (cerca de 1 hora de GPU para todo o caso).</Vazio>
        ) : (
          <div className="k-md flex min-h-0 flex-1" data-detalhe={sel != null}>
            <div className="k-md-lista flex w-96 shrink-0 flex-col border-r border-border">
              <div className="max-h-[40%] shrink-0 space-y-1 overflow-y-auto border-b border-border p-3 text-xs text-muted">
                <div>
                  {num(s.com_voz)} de {num(s.audios)} áudios com voz · {num(s.vozes)} vozes · {num(s.confirmadas)} identificadas ·{" "}
                  <span className={clsx(s.sugestoes && "text-warn")}>{num(s.sugestoes)} sugestões</span>
                </div>
                <div>
                  {num(s.vetores.pouca_fala ?? 0)} com pouca fala · {num(s.vetores.ilegivel ?? 0)} arquivos ilegíveis
                </div>
                {s.remetentes && (
                  <div title="Nos áudios originais (não encaminhados) de remetentes com voz definida: a voz do áudio é a da maioria dos áudios que o remetente enviou?">
                    Voz × remetente: <b className={clsx((s.remetentes.geral.fracao ?? 0) >= 0.9 ? "text-ok" : "text-warn")}>{pct(s.remetentes.geral.fracao)}</b>{" "}
                    dos {num(s.remetentes.geral.confere + s.remetentes.geral.diverge)} áudios conferem
                    {s.remetentes.geral.diverge > 0 && (
                      <>
                        {" · "}
                        <Link to="/explorar?voz_remetente=diverge" className="text-warn hover:underline">
                          {num(s.remetentes.geral.diverge)} com voz diferente
                        </Link>{" "}
                        em {num(s.remetentes.conversas_com_divergencia)} conversas
                      </>
                    )}
                    <div className="text-faint">
                      {num(s.remetentes.encaminhados)} encaminhados e {num(s.remetentes.copias)} cópias de áudio de outra pessoa ficam fora (voz de terceiro)
                    </div>
                    {s.remetentes.conversas.length > 0 && (
                      <details>
                        <summary className="cursor-pointer text-faint hover:text-accent">Conversas com mais voz diferente</summary>
                        {s.remetentes.conversas.slice(0, 5).map((c) => (
                          <Link key={c.conversa_id} to={`/conversas/${c.conversa_id}?voz=diverge`} className="block truncate hover:text-accent">
                            <TriangleAlert className="mr-1 inline size-3 text-warn" />
                            {c.conversa ?? `#${c.conversa_id}`}: {num(c.diverge)} de {num(c.confere + c.diverge)}
                          </Link>
                        ))}
                      </details>
                    )}
                  </div>
                )}
                {podeEditar && s.fortes > 0 && (
                  <button className="btn mt-1 w-full justify-center py-1 text-xs" onClick={() => setFortes(true)}>
                    <CheckCheck className="size-3.5" /> Aceitar {num(s.fortes)} sugestões fortes por remetente…
                  </button>
                )}
                {validacao.length > 0 && (
                  <details>
                    <summary
                      className="cursor-pointer text-faint hover:text-accent"
                      title="Nas conversas entre duas contas apreendidas, cada áudio só pode ser de um dos dois titulares (salvo encaminhados)"
                    >
                      Conferência entre titulares ({num(validacao.length)} conversas)
                    </summary>
                    {validacao.map((v) => (
                      <div key={v.conversa_id} className="truncate">
                        {v.conversa ?? `#${v.conversa_id}`}: <b className={clsx(v.explicado! >= 0.85 ? "text-ok" : "text-warn")}>{pct(v.explicado)}</b> dos
                        áudios atribuídos a um dos dois titulares
                      </div>
                    ))}
                  </details>
                )}
              </div>
              <div className="min-h-0 flex-1 overflow-y-auto">
                {s.itens.map((v) => {
                  const sug = v.sugestoes.find((x) => x.estado === "sugerida");
                  return (
                    <button
                      key={v.id}
                      onClick={() => setParam("voz", String(v.id))}
                      className={clsx("block w-full border-b border-border px-4 py-2.5 text-left hover:bg-surface-2", atual === v.id && "bg-accent-soft/40")}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="flex min-w-0 items-center gap-1.5 truncate text-sm font-medium">
                          <Mic className={clsx("size-3.5 shrink-0", v.estado === "confirmada" ? "text-ok" : "text-faint")} />
                          {v.estado === "confirmada" ? v.entidade : v.rotulo}
                        </span>
                        <span className="shrink-0 text-xs text-muted">{num(v.n_audios)}</span>
                      </div>
                      <div className="mt-0.5 truncate text-xs text-muted">
                        {v.estado === "confirmada"
                          ? v.rotulo
                          : sug
                            ? `provável ${TIPO_SUGESTAO[sug.tipo].rotulo}: ${sug.entidade ?? sug.nome_sugerido ?? sug.telefone_fmt ?? "?"}`
                            : " "}
                        {" · "}
                        {num(v.n_conversas)} conversas
                      </div>
                      {new Set(v.sugestoes.filter((x) => x.tipo === "titular" && x.estado !== "rejeitada").map((x) => x.conta_id)).size > 1 && (
                        <div className="mt-0.5 truncate text-xs text-warn">
                          <TriangleAlert className="mr-1 inline size-3" />
                          sugerida como titular de mais de uma conta
                        </div>
                      )}
                    </button>
                  );
                })}
              </div>
            </div>
            <div className="k-md-detalhe min-w-0 flex-1 overflow-y-auto">
              <div className="k-voltar-faixa hidden">
                <VoltarCelular rotulo="Vozes" onClick={() => setParam("voz", null)} />
              </div>
              <div className="mx-6 mt-4 flex items-start gap-2 rounded-lg border border-warn/40 bg-surface-2 px-3 py-2 text-xs text-muted">
                <ShieldAlert className="mt-0.5 size-3.5 shrink-0 text-warn" /> {s.aviso}
              </div>
              {atual != null && <Detalhe key={atual} id={atual} amostras={vozAtual?.amostras ?? []} onAudio={(id) => setParam("audio", String(id))} />}
            </div>
          </div>
        )}
      </div>
      {audio != null && <AudioDrawer id={audio} termos={[]} onClose={() => setParam("audio", null)} onSelect={(id) => setParam("audio", String(id))} />}
      {agrupar && <Agrupar onClose={() => setAgrupar(false)} />}
      {fortes && <AceitarFortes onClose={() => setFortes(false)} />}
    </div>
  );
}
