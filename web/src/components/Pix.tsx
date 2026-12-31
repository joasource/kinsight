// Consultas PIX: importação cumulativa de CSVs, resumo por número e histórico da chave.

import { invalidarTudo } from "@/lib/invalidar";
import clsx from "clsx";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleCheck, FileUp, History, Landmark, TriangleAlert, UserCheck, X } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { api } from "@/api/client";
import type { Participante, PixAlerta, PixDetalhe, PixEscolha, PixImportacao, PixResumo } from "@/api/types";
import { Carregando, Erro, Modal, useToast } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { data, dataHora, num } from "@/lib/format";

export const ALERTA_PIX: Record<PixAlerta, { rotulo: string; desc: string }> = {
  outro_titular_no_periodo: {
    rotulo: "outro titular no período",
    desc: "No período dos áudios a chave esteve registrada para outro CPF/CNPJ",
  },
  sem_titular: { rotulo: "sem titular atual", desc: "A consulta não mostra titular atual para a chave" },
  sem_chave_no_periodo: { rotulo: "chave inexistente no período", desc: "A chave não estava registrada no período dos áudios" },
};

export function documento(d: string | null | undefined): string {
  const s = (d ?? "").replace(/\D/g, "");
  if (s.length === 11) return `${s.slice(0, 3)}.${s.slice(3, 6)}.${s.slice(6, 9)}-${s.slice(9)}`;
  if (s.length === 14) return `${s.slice(0, 2)}.${s.slice(2, 5)}.${s.slice(5, 8)}/${s.slice(8, 12)}-${s.slice(12)}`;
  return d ?? "—";
}

const legivel = (s: string | null | undefined) => (s ? s.replace(/_/g, " ").toLowerCase() : "—");

/** Painel do botão "Importar PIX": escolher o CSV, resultado e importações anteriores. */
export function ImportarPix({ onFechar }: { onFechar: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const qc = useQueryClient();
  const toast = useToast();
  const { data: imps } = useQuery({ queryKey: ["pix-importacoes"], queryFn: () => api.get<PixImportacao[]>("/pix/importacoes") });
  const m = useMutation({
    mutationFn: (f: File) => api.enviar<{ repetido: boolean; importacao: PixImportacao }>("/pix/importar", f, { arquivo: f.name }),
    onSuccess: (r) => {
      invalidarTudo(qc);
      toast(r.repetido ? `Este arquivo já foi importado em ${dataHora(r.importacao.importado_em)}.` : "Consulta PIX importada.");
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
    onSettled: () => {
      if (input.current) input.current.value = "";
    },
  });
  const r = m.data;
  return (
    <div className="card fade-in mb-5 p-4">
      <div className="mb-3 flex items-start justify-between gap-3">
        <div className="text-sm">
          <div className="font-medium">Consultas PIX</div>
          <p className="text-muted">
            Importe o CSV exportado da consulta de chaves quantas vezes precisar: cada arquivo complementa os anteriores, sem apagar nada. Os titulares viram
            sugestões na tela Pessoas.
          </p>
        </div>
        <button className="btn btn-ghost p-1" onClick={onFechar} title="Fechar">
          <X className="size-4" />
        </button>
      </div>
      <input ref={input} type="file" accept=".csv,text/csv" className="hidden" onChange={(e) => e.target.files?.[0] && m.mutate(e.target.files[0])} />
      <button className="btn btn-primary" disabled={m.isPending} onClick={() => input.current?.click()}>
        <FileUp className="size-4" /> {m.isPending ? "Importando…" : "Escolher CSV…"}
      </button>

      {r && !r.repetido && (
        <div className="mt-3 flex flex-wrap gap-1.5 text-xs">
          <span className="chip">{num(r.importacao.registros)} chaves</span>
          <span className="chip text-ok">{num(r.importacao.novas)} novas</span>
          <span className="chip">{num(r.importacao.atualizadas)} atualizadas</span>
          <span className="chip">{num(r.importacao.sem_mudanca)} sem mudança</span>
          {r.importacao.fora_do_caso > 0 && <span className="chip text-warn">{num(r.importacao.fora_do_caso)} fora do caso</span>}
          <span className="chip text-accent">{num(r.importacao.sugestoes)} sugestões em Pessoas</span>
        </div>
      )}
      {r?.repetido && (
        <p className="mt-3 text-sm text-warn">
          Arquivo idêntico ao importado em {dataHora(r.importacao.importado_em)} ({r.importacao.arquivo}); nada foi alterado.
        </p>
      )}

      {!!imps?.length && (
        <div className="mt-4">
          <div className="label mb-1.5 flex items-center gap-1.5">
            <History className="size-3.5" /> Importações ({imps.length})
          </div>
          <table className="w-full text-xs">
            <tbody>
              {imps.map((i) => (
                <tr key={i.id} className="border-t border-border/60 [&>td]:py-1.5 [&>td]:pr-3">
                  <td className="whitespace-nowrap text-muted">{dataHora(i.importado_em)}</td>
                  <td className="font-medium">{i.arquivo}</td>
                  <td className="text-muted">{i.importado_por}</td>
                  <td>
                    {num(i.registros)} chaves · {num(i.novas)} novas · {num(i.atualizadas)} atualizadas
                  </td>
                  <td className="font-mono text-faint" title={`SHA-256 ${i.sha256}`}>
                    {i.sha256.slice(0, 12)}…
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

/** Célula "PIX" da tabela de participantes: titular atual (sugestão) ou o escolhido pelo analista. */
export function PixCelula({
  pix,
  onAbrir,
  onEscolher,
  onDesfazer,
}: {
  pix?: PixResumo | null;
  onAbrir: () => void;
  onEscolher: () => void;
  onDesfazer: () => void;
}) {
  const { podeEditar } = useAuth();
  if (!pix) return <span className="text-faint">—</span>;
  const esc = pix.escolhido;
  return (
    <div>
      <button className="group block text-left" onClick={onAbrir} title={`Chave ${pix.chave} · consultada em ${data(pix.consultado_em)}`}>
        {esc ? (
          <div
            className="flex items-center gap-1 font-medium group-hover:text-accent group-hover:underline"
            title={`Escolhido por ${esc.escolhido_por ?? "—"} em ${dataHora(esc.escolhido_em)}`}
          >
            <CircleCheck className="size-3.5 shrink-0 text-ok" />
            {esc.nome ?? <span className="italic text-muted">nome desconhecido</span>}
          </div>
        ) : pix.nome ? (
          <div className="font-medium group-hover:text-accent group-hover:underline">
            {pix.nome}
            {pix.nome_fantasia && <span className="text-muted"> ({pix.nome_fantasia})</span>}
          </div>
        ) : (
          <div className="italic text-faint group-hover:underline">sem titular</div>
        )}
        {(esc?.cpf_cnpj ?? pix.cpf_cnpj) && <div className="font-mono text-[0.6875rem] text-muted">{documento(esc?.cpf_cnpj ?? pix.cpf_cnpj)}</div>}
      </button>
      {pix.alertas.length > 0 && (
        <div className="mt-1 flex flex-wrap gap-1">
          {pix.alertas.map((a) => (
            <span key={a} className="chip py-0 text-[0.625rem] text-warn" title={ALERTA_PIX[a].desc}>
              <TriangleAlert className="size-3" /> {ALERTA_PIX[a].rotulo}
            </span>
          ))}
        </div>
      )}
      {esc && esc.cpf_cnpj !== pix.cpf_cnpj && <div className="mt-0.5 text-[0.6875rem] text-faint">atual na chave: {pix.nome ?? "sem titular"}</div>}
      {podeEditar && esc && (
        <div className="mt-0.5 text-[0.6875rem]">
          <button className="text-accent hover:underline" onClick={onEscolher}>
            alterar
          </button>
          <span className="text-faint"> · </span>
          <button className="text-muted hover:underline" onClick={onDesfazer}>
            desfazer
          </button>
        </div>
      )}
      {podeEditar && !esc && pix.alertas.length > 0 && (
        <button className="mt-0.5 text-[0.6875rem] text-accent hover:underline" onClick={onEscolher}>
          escolher titular ▾
        </button>
      )}
    </div>
  );
}

/** Desfaz a escolha do titular (Pessoas volta ao estado anterior). */
export function useDesfazerTitular() {
  const qc = useQueryClient();
  const toast = useToast();
  return useMutation({
    mutationFn: (numero: string) => api.delete(`/pix/numero/${numero}/titular`),
    onSuccess: () => {
      invalidarTudo(qc);
      toast("Escolha desfeita; volta a valer o titular atual da chave.");
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
}

/** Escolha do titular do número entre os CPF/CNPJ que as consultas PIX mostram. */
export function EscolherTitular({ p, cpfInicial, onFechar }: { p: Participante; cpfInicial?: string | null; onFechar: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { data: d, isLoading, error } = useQuery({ queryKey: ["pix", p.numero], queryFn: () => api.get<PixDetalhe>(`/pix/numero/${p.numero}`) });
  const opcoes = useMemo(() => {
    const m = new Map<
      string,
      { cpf: string; nome: string | null; periodos: { inicio: string | null; fim: string | null }[]; noPeriodo: boolean; atual: boolean }
    >();
    for (const c of d?.chaves ?? [])
      for (const t of c.titularidades) {
        if (!t.cpf_cnpj) continue;
        const o = m.get(t.cpf_cnpj) ?? { cpf: t.cpf_cnpj, nome: t.nome, periodos: [], noPeriodo: false, atual: false };
        o.periodos.push({ inicio: t.inicio, fim: t.fim });
        o.noPeriodo ||= t.no_periodo;
        o.atual ||= t.fim === null && t.cpf_cnpj === c.cpf_cnpj;
        o.nome ??= t.nome;
        m.set(t.cpf_cnpj, o);
      }
    return [...m.values()].sort(
      (a, b) => Number(b.noPeriodo) - Number(a.noPeriodo) || (b.periodos[0]?.inicio ?? "").localeCompare(a.periodos[0]?.inicio ?? ""),
    );
  }, [d]);
  const [cpf, setCpf] = useState<string | null>(cpfInicial ?? null);
  const [nome, setNome] = useState("");
  const [obs, setObs] = useState("");
  const atual = cpf ?? d?.escolhido?.cpf_cnpj ?? null;
  const sel = opcoes.find((o) => o.cpf === atual);
  const m = useMutation({
    mutationFn: () => api.put<PixEscolha>(`/pix/numero/${p.numero}/titular`, { cpf_cnpj: atual, nome: nome.trim() || null, observacao: obs.trim() || null }),
    onSuccess: () => {
      invalidarTudo(qc);
      toast("Titular escolhido e confirmado em Pessoas.");
      onFechar();
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  return (
    <Modal titulo={`Titular do número ${p.telefone}`} onClose={onFechar} largura="max-w-xl">
      {isLoading ? (
        <Carregando />
      ) : error ? (
        <Erro erro={error} />
      ) : (
        <div className="space-y-4 text-sm">
          <p className="text-muted">
            Áudios deste número: <b className="text-text">{d?.inicio ? `${data(d.inicio)} a ${data(d.fim)}` : "sem áudios"}</b>. A escolha substitui a sugestão
            (titular atual da chave) e é confirmada em Pessoas; o alerta do período continua visível.
          </p>
          <div className="space-y-1.5">
            {opcoes.map((o) => (
              <label key={o.cpf} className={clsx("card flex cursor-pointer items-start gap-3 p-3", atual === o.cpf && "border-accent")}>
                <input type="radio" className="mt-1" checked={atual === o.cpf} onChange={() => setCpf(o.cpf)} />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-mono text-xs">{documento(o.cpf)}</span>
                    <span className={clsx(!o.nome && "italic text-faint")}>{o.nome ?? "nome desconhecido"}</span>
                    {o.noPeriodo && <span className="chip py-0 text-[0.625rem] text-warn">no período dos áudios</span>}
                    {o.atual && <span className="chip py-0 text-[0.625rem]">titular atual</span>}
                    {d?.escolhido?.cpf_cnpj === o.cpf && <span className="chip py-0 text-[0.625rem] text-ok">escolhido</span>}
                  </div>
                  <div className="mt-0.5 text-xs text-muted">
                    {o.periodos.map((q, i) => (
                      <span key={i}>
                        {i > 0 && " · "}
                        {data(q.inicio)} → {q.fim ? data(q.fim) : "atual"}
                      </span>
                    ))}
                  </div>
                </div>
              </label>
            ))}
          </div>
          {sel && !sel.nome && (
            <label className="block">
              <span className="label">Nome (opcional — o histórico só traz o CPF/CNPJ)</span>
              <input className="input mt-1 w-full" value={nome} onChange={(e) => setNome(e.target.value)} placeholder="Nome, se souber por outra fonte" />
            </label>
          )}
          <label className="block">
            <span className="label">Observação (opcional)</span>
            <textarea
              className="input mt-1 w-full"
              rows={2}
              value={obs}
              onChange={(e) => setObs(e.target.value)}
              placeholder="Por que este é o titular (vai para a auditoria)"
            />
          </label>
          <div className="flex justify-end gap-2">
            <button className="btn" onClick={onFechar}>
              Cancelar
            </button>
            <button className="btn btn-primary" disabled={!sel || m.isPending} onClick={() => m.mutate()}>
              <UserCheck className="size-4" /> {m.isPending ? "Gravando…" : "Escolher"}
            </button>
          </div>
        </div>
      )}
    </Modal>
  );
}

/** Histórico completo da(s) chave(s) de um número, com o período dos áudios marcado. */
export function DetalhePix({ p, onFechar, onEscolher }: { p: Participante; onFechar: () => void; onEscolher: (cpf: string) => void }) {
  const { podeEditar } = useAuth();
  const { data: d, isLoading, error } = useQuery({ queryKey: ["pix", p.numero], queryFn: () => api.get<PixDetalhe>(`/pix/numero/${p.numero}`) });
  return (
    <Modal titulo={`PIX · ${p.telefone}${p.rotulo ? ` · ${p.rotulo}` : ""}`} onClose={onFechar} largura="max-w-4xl">
      {isLoading ? (
        <Carregando />
      ) : error ? (
        <Erro erro={error} />
      ) : (
        <div className="max-h-[75vh] space-y-6 overflow-y-auto pr-1 text-sm">
          <p className="text-muted">
            Áudios deste número: <b className="text-text">{d?.inicio ? `${data(d.inicio)} a ${data(d.fim)}` : "sem áudios"}</b>. Linhas destacadas caem nesse
            período.
          </p>
          {d?.escolhido && (
            <p className="flex items-center gap-1.5 text-ok">
              <CircleCheck className="size-4" /> Titular escolhido: {d.escolhido.nome ?? "nome desconhecido"} ({documento(d.escolhido.cpf_cnpj)}), por{" "}
              {d.escolhido.escolhido_por ?? "—"} em {dataHora(d.escolhido.escolhido_em)}
              {d.escolhido.observacao && <span className="text-muted"> — {d.escolhido.observacao}</span>}
            </p>
          )}
          {d?.chaves.map((c) => (
            <div key={c.chave} className="space-y-4">
              <div className="grid gap-x-6 gap-y-1.5 sm:grid-cols-2">
                <Campo rotulo="Chave" valor={c.chave} mono />
                <Campo rotulo="Situação" valor={c.status ?? "sem titular atual"} />
                <Campo rotulo="Titular atual" valor={c.nome ? `${c.nome}${c.nome_fantasia ? ` (${c.nome_fantasia})` : ""}` : "—"} />
                <Campo rotulo="CPF/CNPJ" valor={documento(c.cpf_cnpj)} mono />
                <Campo rotulo="Instituição (CNPJ)" valor={c.instituicao ?? "—"} mono />
                <Campo rotulo="Agência / conta" valor={c.conta ? `${c.agencia ?? "—"} / ${c.conta} · ${legivel(c.tipo_conta)}` : "—"} />
                <Campo rotulo="Titular da chave desde" valor={dataHora(c.dono_desde)} />
                <Campo rotulo="Abertura da conta" valor={dataHora(c.abertura_conta)} />
                <Campo rotulo="Consultado em" valor={`${dataHora(c.consultado_em)} (${c.arquivo})`} />
              </div>
              {c.alertas.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {c.alertas.map((a) => (
                    <span key={a} className="chip text-warn">
                      <TriangleAlert className="size-3.5" /> {ALERTA_PIX[a].desc}
                    </span>
                  ))}
                </div>
              )}

              <div>
                <div className="label mb-1.5 flex items-center gap-1.5">
                  <Landmark className="size-3.5" /> Titulares ao longo do tempo
                </div>
                <table className="w-full text-xs">
                  <thead className="text-left text-faint">
                    <tr className="[&>th]:pb-1 [&>th]:pr-3 [&>th]:font-normal">
                      <th>De</th>
                      <th>Até</th>
                      <th>CPF/CNPJ</th>
                      <th>Nome (se conhecido)</th>
                      <th>Instituição · conta</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {c.titularidades.map((t, i) => (
                      <tr key={i} className={clsx("border-t border-border/60 [&>td]:py-1.5 [&>td]:pr-3", t.no_periodo && "bg-warn/10")}>
                        <td className="whitespace-nowrap">{dataHora(t.inicio)}</td>
                        <td className="whitespace-nowrap">{t.fim ? dataHora(t.fim) : "atual"}</td>
                        <td className={clsx("font-mono", t.cpf_cnpj !== c.cpf_cnpj && "text-warn")}>{documento(t.cpf_cnpj)}</td>
                        <td>{t.nome ?? <span className="text-faint">—</span>}</td>
                        <td className="font-mono text-muted">
                          {t.instituicao ?? "—"} · {t.conta ?? "—"}
                        </td>
                        <td className="text-right">
                          {d?.escolhido?.cpf_cnpj === t.cpf_cnpj ? (
                            <span className="chip py-0 text-[0.625rem] text-ok">
                              <CircleCheck className="size-3" /> escolhido
                            </span>
                          ) : (
                            podeEditar &&
                            t.cpf_cnpj && (
                              <button className="btn px-2 py-0.5 text-[0.6875rem]" onClick={() => onEscolher(t.cpf_cnpj!)}>
                                Escolher
                              </button>
                            )
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div>
                <div className="label mb-1.5">Eventos da chave ({c.eventos.length})</div>
                <table className="w-full text-xs">
                  <thead className="text-left text-faint">
                    <tr className="[&>th]:pb-1 [&>th]:pr-3 [&>th]:font-normal">
                      <th>Data</th>
                      <th>Evento</th>
                      <th>Motivo</th>
                      <th>CPF/CNPJ</th>
                      <th>Instituição · agência · conta</th>
                    </tr>
                  </thead>
                  <tbody>
                    {c.eventos.map((e, i) => (
                      <tr key={i} className={clsx("border-t border-border/60 [&>td]:py-1.5 [&>td]:pr-3", e.no_periodo && "bg-warn/10")}>
                        <td className="whitespace-nowrap">{dataHora(e.data, true)}</td>
                        <td className="font-medium">{legivel(e.tipo)}</td>
                        <td className="text-muted">{legivel(e.motivo)}</td>
                        <td className={clsx("font-mono", e.cpf_cnpj !== c.cpf_cnpj && "text-warn")}>{documento(e.cpf_cnpj)}</td>
                        <td className="font-mono text-muted">
                          {e.instituicao ?? "—"} · {e.agencia ?? "—"} · {e.conta ?? "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {c.consultas.length > 1 && (
                <div>
                  <div className="label mb-1.5">Consultas desta chave ({c.consultas.length})</div>
                  <ul className="space-y-0.5 text-xs text-muted">
                    {c.consultas.map((q) => (
                      <li key={q.importacao_id}>
                        {dataHora(q.consultado_em)} · {q.arquivo} · {q.nome ?? "sem titular"} {q.cpf_cnpj && `(${documento(q.cpf_cnpj)})`}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          ))}
          <p className="text-xs text-faint">
            O histórico traz o CPF/CNPJ de titulares anteriores, mas não o nome; o nome aparece quando o mesmo documento é titular atual de alguma chave
            consultada.
          </p>
        </div>
      )}
    </Modal>
  );
}

function Campo({ rotulo, valor, mono }: { rotulo: string; valor: string; mono?: boolean }) {
  return (
    <div>
      <div className="label">{rotulo}</div>
      <div className={clsx(mono && "font-mono text-xs")}>{valor}</div>
    </div>
  );
}

/** Nome que "usar PIX" aplica: o do titular escolhido, ou o do titular atual quando não há advertência. */
export function nomeUsavel(p: Participante): string | null {
  const px = p.pix;
  if (!px) return null;
  if (px.escolhido) return px.escolhido.nome;
  return px.alertas.length === 0 && px.cpf_cnpj ? px.nome : null;
}

/** Linhas elegíveis ao "Usar PIX" em lote: ainda há rótulo a aplicar ou titular a confirmar. */
export function elegiveisUsarPix(ps: Participante[]): Participante[] {
  return ps.filter((p) => {
    const nome = nomeUsavel(p);
    return !!nome && (p.rotulo !== nome || !p.pix?.escolhido);
  });
}

/** "Usar PIX" em lote: rótulo = nome do titular e titular confirmado em Pessoas, nas linhas marcadas. */
export function UsarPix({ ps, onFechar }: { ps: Participante[]; onFechar: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const linhas = useMemo(() => elegiveisUsarPix(ps), [ps]);
  const semRotulo = (p: Participante) => !p.rotulo || p.rotulo === nomeUsavel(p);
  const [marcados, setMarcados] = useState<Set<string>>(() => new Set(linhas.filter(semRotulo).map((p) => p.numero)));
  const alternar = (n: string) =>
    setMarcados((s) => {
      const t = new Set(s);
      if (t.has(n)) t.delete(n);
      else t.add(n);
      return t;
    });
  const m = useMutation({
    mutationFn: () => api.post<{ rotulados: number; titulares_confirmados: number; ignorados: string[] }>("/pix/usar", { numeros: [...marcados] }),
    onSuccess: (r) => {
      invalidarTudo(qc);
      toast(
        `${num(r.rotulados)} número(s) rotulado(s), ${num(r.titulares_confirmados)} titular(es) confirmado(s) em Pessoas` +
          (r.ignorados.length ? ` · ${r.ignorados.length} ignorado(s)` : "") +
          ".",
      );
      onFechar();
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  return (
    <Modal titulo="Usar PIX nos números confirmados pelo período" onClose={onFechar} largura="max-w-3xl">
      <div className="space-y-3 text-sm">
        <p className="text-muted">
          Números cujo titular atual da chave foi o mesmo durante todo o período dos áudios (sem advertência), ou com titular já escolhido por você. Nos
          marcados, o nome do titular vira o rótulo e o titular é confirmado em Pessoas (dá para desfazer em cada linha). Linhas que já têm um rótulo seu
          diferente vêm desmarcadas.
        </p>
        {linhas.length === 0 ? (
          <p className="text-faint">Nenhum número pendente.</p>
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <label className="flex cursor-pointer items-center gap-1.5 font-medium">
                <input
                  type="checkbox"
                  checked={marcados.size === linhas.length}
                  ref={(el) => {
                    if (el) el.indeterminate = marcados.size > 0 && marcados.size < linhas.length;
                  }}
                  onChange={(e) => setMarcados(new Set(e.target.checked ? linhas.map((p) => p.numero) : []))}
                />
                Todos ({linhas.length})
              </label>
              <span className="flex-1" />
              <button className="btn px-2 py-1 text-xs" onClick={() => setMarcados(new Set())}>
                Nenhum
              </button>
              <button className="btn px-2 py-1 text-xs" onClick={() => setMarcados(new Set(linhas.filter(semRotulo).map((p) => p.numero)))}>
                Só sem rótulo
              </button>
            </div>
            <div className="max-h-[55vh] overflow-y-auto rounded-lg border border-border">
              <table className="w-full text-xs">
                <thead className="sticky top-0 bg-surface-2 text-left text-faint">
                  <tr className="[&>th]:px-3 [&>th]:py-1.5 [&>th]:font-normal">
                    <th />
                    <th>Número</th>
                    <th>Rótulo atual</th>
                    <th>Titular (PIX)</th>
                    <th>CPF/CNPJ</th>
                  </tr>
                </thead>
                <tbody>
                  {linhas.map((p) => {
                    const nome = nomeUsavel(p)!;
                    const sobrescreve = !!p.rotulo && p.rotulo !== nome;
                    return (
                      <tr
                        key={p.numero}
                        className="cursor-pointer border-t border-border/60 hover:bg-surface-2/40 [&>td]:px-3 [&>td]:py-1.5"
                        onClick={() => alternar(p.numero)}
                      >
                        <td>
                          <input type="checkbox" checked={marcados.has(p.numero)} onChange={() => alternar(p.numero)} onClick={(e) => e.stopPropagation()} />
                        </td>
                        <td className="whitespace-nowrap font-mono">{p.telefone}</td>
                        <td
                          className={clsx(!p.rotulo && "italic text-faint", sobrescreve && "text-warn")}
                          title={sobrescreve ? "Será substituído pelo nome do titular" : undefined}
                        >
                          {p.rotulo || "sem rótulo"}
                        </td>
                        <td className="font-medium">
                          {p.pix?.escolhido && <CircleCheck className="mr-1 inline size-3 text-ok" />}
                          {nome}
                        </td>
                        <td className="font-mono text-muted">{documento(p.pix?.escolhido?.cpf_cnpj ?? p.pix?.cpf_cnpj)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </>
        )}
        <div className="flex justify-end gap-2">
          <button className="btn" onClick={onFechar}>
            Cancelar
          </button>
          <button className="btn btn-primary" disabled={!marcados.size || m.isPending} onClick={() => m.mutate()}>
            <UserCheck className="size-4" /> {m.isPending ? "Aplicando…" : `Aplicar em ${num(marcados.size)} número(s)`}
          </button>
        </div>
      </div>
    </Modal>
  );
}
