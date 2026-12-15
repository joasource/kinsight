import clsx from "clsx";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Check, CircleSlash, Combine, EyeOff, FileSearch, Pencil, Search, ShieldAlert, Split, Undo2, UserPlus, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, urlRosto } from "@/api/client";
import type { EntidadeResumo } from "@/api/types";
import { FAIXA, type GrupoOpcao, Miniatura, msgErro, type Rosto, RostoModal, sim2, useInvalidarRostos } from "@/components/Rostos";
import { Carregando, Erro, Modal, useToast } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { data, num } from "@/lib/format";
import { semBuscaDeRosto } from "@/lib/pacote";
import { DocumentoDaSugestaoAberto } from "./Documento";
import { type GrupoDetalhe, type SugestaoRosto, TIPO_SUG, nomeGrupo, tituloSugestao } from "./comum";

// ─── Identidade do grupo ─────────────────────────────────────────────────────

function Identidade({ g }: { g: GrupoDetalhe }) {
  const { podeEditar } = useAuth();
  const toast = useToast();
  const invalidar = useInvalidarRostos();
  const [nova, setNova] = useState<{ sugestao?: SugestaoRosto; nome: string } | null>(null);
  const [outra, setOutra] = useState<number | null>(null);
  const [vendo, setVendo] = useState<SugestaoRosto | null>(null);
  const pessoas = useQuery({
    queryKey: ["entidades", "com-sugeridas"],
    queryFn: () => api.get<{ itens: EntidadeResumo[] }>("/entidades", { sugeridas: "true" }),
    enabled: podeEditar,
  });
  const identificar = useMutation({
    mutationFn: (b: { entidade_id?: number | null; sugestao_id?: number; nova_pessoa?: string }) => api.post(`/rostos/grupos/${g.id}/identificar`, b),
    onSuccess: () => {
      invalidar();
      setNova(null);
      setOutra(null);
      toast("Identidade do rosto confirmada");
    },
    onError: (e) => toast(msgErro(e), "erro"),
  });
  const desfazer = useMutation({
    mutationFn: () => api.post(`/rostos/grupos/${g.id}/desfazer`),
    onSuccess: invalidar,
    onError: (e) => toast(msgErro(e), "erro"),
  });
  const rejeitar = useMutation({
    mutationFn: (id: number) => api.post(`/rostos/sugestoes/${id}/rejeitar`),
    onSuccess: invalidar,
    onError: (e) => toast(msgErro(e), "erro"),
  });
  const aceitar = (s: SugestaoRosto) =>
    s.entidade_id
      ? identificar.mutate({ entidade_id: s.entidade_id, sugestao_id: s.id })
      : setNova({ sugestao: s, nome: s.nome_sugerido ?? (s.telefone_fmt ? `Pessoa ${s.telefone_fmt}` : "") });
  const pendentes = g.sugestoes.filter((s) => s.estado === "sugerida");
  const apoios = g.estado === "confirmada" ? g.sugestoes.filter((s) => s.estado === "aceita") : [];
  return (
    <section className="border-t border-border px-6 py-4">
      <div className="label mb-2">Identidade</div>
      {g.estado === "confirmada" ? (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <Check className="size-4 text-ok" />
          <Link to={`/pessoas?id=${g.entidade_id}`} className="font-medium text-accent hover:underline">
            {g.entidade}
          </Link>
          <span className="text-xs text-muted">confirmada por {g.decidido_por}</span>
          {podeEditar && (
            <button className="btn ml-auto px-2 py-0.5 text-xs" onClick={() => desfazer.mutate()}>
              <Undo2 className="size-3" /> Desfazer
            </button>
          )}
        </div>
      ) : (
        <div className="text-sm text-muted">Sem identidade confirmada: este grupo não é usado fora desta página.</div>
      )}
      {apoios.length > 0 && (
        <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs text-muted">
          Apoiam a identificação:
          {apoios.map((s) => (
            <span key={s.id} className="chip py-0 text-[0.625rem]" title={s.justificativa}>
              {TIPO_SUG[s.tipo].rotulo}
              {s.tipo === "documento" ? `: ${s.nome_sugerido ?? "nome não lido"}` : s.telefone_fmt ? `: ${s.telefone_fmt}` : ""}
              {s.documento && (
                <button className="ml-1 text-accent hover:underline" onClick={() => setVendo(s)}>
                  ver
                </button>
              )}
            </span>
          ))}
        </div>
      )}
      {pendentes.length > 0 && (
        <div className="mt-3 space-y-2">
          {pendentes.map((s) => (
            <div
              key={s.id}
              className={clsx("flex gap-3 rounded-lg border p-3 text-sm", s.relacao === "conflita" ? "border-danger/60 bg-danger/5" : "border-border")}
            >
              {s.rosto_id != null &&
                (s.documento ? (
                  <button className="shrink-0 self-start" onClick={() => setVendo(s)} title="Ver o documento" aria-label="Abrir o documento">
                    <img src={urlRosto(s.rosto_id)} alt="" className="size-14 rounded object-cover" loading="lazy" />
                  </button>
                ) : (
                  <img src={urlRosto(s.rosto_id)} alt="" className="size-14 shrink-0 rounded object-cover" loading="lazy" />
                ))}
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="chip py-0 text-[0.625rem] text-accent" title={TIPO_SUG[s.tipo].titulo}>
                    {TIPO_SUG[s.tipo].rotulo}
                  </span>
                  <b className="font-medium">{tituloSugestao(s)}</b>
                  {s.telefone_fmt && (s.entidade || s.nome || s.nome_sugerido) && <span className="text-xs text-faint">{s.telefone_fmt}</span>}
                  {s.relacao === "conflita" && (
                    <span className="chip py-0 text-[0.625rem] text-danger" title="A sugestão aponta para outra pessoa: confira os rostos e decida">
                      <ShieldAlert className="size-3" /> conflita com {g.entidade}
                    </span>
                  )}
                </div>
                <div className="mt-1 text-xs text-muted">{s.justificativa}</div>
                {s.documento && <OrigemDocumento s={s} onVer={() => setVendo(s)} />}
                {podeEditar && (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {!s.entidade_id && s.candidata && (
                      <button className="btn px-2 py-0.5 text-xs" onClick={() => identificar.mutate({ entidade_id: s.candidata!.id, sugestao_id: s.id })}>
                        <Check className="size-3.5 text-ok" /> É {s.candidata.nome}
                      </button>
                    )}
                    <button className="btn px-2 py-0.5 text-xs" onClick={() => aceitar(s)}>
                      {s.entidade_id ? <Check className="size-3.5 text-ok" /> : <UserPlus className="size-3.5" />}{" "}
                      {s.entidade_id ? "Confirmar" : s.candidata ? "Cadastrar outra pessoa" : "Cadastrar e confirmar"}
                    </button>
                    <button className="btn px-2 py-0.5 text-xs" onClick={() => rejeitar.mutate(s.id)}>
                      <CircleSlash className="size-3.5 text-danger" /> Rejeitar
                    </button>
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
      {podeEditar && g.estado !== "confirmada" && (
        <div className="mt-3 flex items-center gap-2">
          <select className="input min-w-0 flex-1 py-1 text-sm" value={outra ?? ""} onChange={(e) => setOutra(e.target.value ? Number(e.target.value) : null)}>
            <option value="">Associar a uma pessoa cadastrada…</option>
            {pessoas.data?.itens
              .filter((e) => e.tipo === "pessoa")
              .map((e) => (
                <option key={e.id} value={e.id}>
                  {e.alvo ? "● " : ""}
                  {e.nome}
                  {e.estado === "sugerida" ? " (sugerida)" : ""}
                </option>
              ))}
          </select>
          <button className="btn px-2 py-1 text-xs" disabled={outra == null} onClick={() => identificar.mutate({ entidade_id: outra })}>
            <Check className="size-3.5" /> Associar
          </button>
          <button className="btn px-2 py-1 text-xs" onClick={() => setNova({ nome: "" })}>
            <UserPlus className="size-3.5" /> Nova pessoa
          </button>
        </div>
      )}
      <div className="mt-3 flex items-start gap-1.5 text-xs text-faint">
        <ShieldAlert className="mt-0.5 size-3.5 shrink-0" /> Confira os rostos antes de confirmar: fotos de perfil e documentos podem ser de outra pessoa.
      </div>
      {vendo?.documento && <DocumentoDaSugestaoAberto doc={vendo.documento} nome={vendo.nome_sugerido} onClose={() => setVendo(null)} />}
      {nova && (
        <Modal titulo="Cadastrar pessoa e confirmar o rosto" onClose={() => setNova(null)}>
          <label className="text-sm">
            <div className="mb-1 font-medium">Nome</div>
            <input className="input w-full" value={nova.nome} maxLength={200} onChange={(e) => setNova({ ...nova, nome: e.target.value })} />
          </label>
          {nova.sugestao?.telefone_fmt && <div className="mt-2 text-xs text-muted">Telefone: {nova.sugestao.telefone_fmt} (fica no cadastro)</div>}
          <div className="mt-4 flex justify-end gap-2">
            <button className="btn" onClick={() => setNova(null)}>
              Cancelar
            </button>
            <button
              className="btn btn-primary"
              disabled={!nova.nome.trim() || identificar.isPending}
              onClick={() => identificar.mutate({ sugestao_id: nova.sugestao?.id, nova_pessoa: nova.nome.trim() })}
            >
              <UserPlus className="size-4" /> Cadastrar
            </button>
          </div>
        </Modal>
      )}
    </section>
  );
}

/** De onde veio o documento da sugestão, com o botão que o abre aqui mesmo. */
function OrigemDocumento({ s, onVer }: { s: SugestaoRosto; onVer: () => void }) {
  const d = s.documento!;
  return (
    <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted">
      <button className="btn px-2 py-0.5 text-xs" onClick={onVer}>
        <FileSearch className="size-3.5" /> Ver documento
      </button>
      <Link className="text-accent hover:underline" to={d.conversa_id ? `/conversas/${d.conversa_id}?audio=${d.audio_id}` : `/analise?audio=${d.audio_id}`}>
        item #{d.audio_id}
        {d.conversa ? ` · ${d.conversa}` : ""}
        {d.ts_local ? ` · ${data(d.ts_local)}` : ""}
      </Link>
      {!s.nome && d.nome_lido && <span>{d.nome_lido_de === "ocr" ? "nome lido no texto" : "nome pela descrição da IA"}</span>}
      {s.nome && d.nome_lido_de === "descricao" && <span>nome pela descrição da IA</span>}
      {!s.nome && !d.nome_lido && <span className="text-warn">confira o nome no documento</span>}
    </div>
  );
}

// ─── Parecidos e fundidos ────────────────────────────────────────────────────

function MesmaPessoa({ g }: { g: GrupoDetalhe }) {
  const { podeEditar } = useAuth();
  const toast = useToast();
  const invalidar = useInvalidarRostos();
  const fundir = useMutation({
    mutationFn: (origem: number) => api.post(`/rostos/grupos/${g.id}/fundir`, { origem }),
    onSuccess: () => {
      invalidar();
      toast("Grupos fundidos; a fusão vale também nos próximos agrupamentos.");
    },
    onError: (e) => toast(msgErro(e), "erro"),
  });
  const separar = useMutation({
    mutationFn: (origem: number) => api.post(`/rostos/grupos/${origem}/separar`),
    onSuccess: () => {
      invalidar();
      toast("Grupos separados; não serão fundidos de novo.");
    },
    onError: (e) => toast(msgErro(e), "erro"),
  });
  if (!g.parecidos.length && !g.fundidos.length) return null;
  return (
    <section className="border-t border-border px-6 py-4">
      {g.fundidos.length > 0 && (
        <div className="mb-4">
          <div className="label mb-2">Grupos fundidos neste ({g.fundidos.length})</div>
          {g.fundidos.map((f) => (
            <div key={f.id} className="flex items-center justify-between gap-3 py-0.5 text-sm">
              <span>
                <Combine className="mr-1.5 inline size-3.5 text-faint" />
                {f.rotulo}
                <span className="text-xs text-faint">
                  {" "}
                  · por {f.decidido_por ?? "—"} em {data(f.decidido_em)}
                </span>
              </span>
              {podeEditar && (
                <button className="btn px-2 py-0.5 text-xs" disabled={separar.isPending} onClick={() => separar.mutate(f.id)}>
                  <Split className="size-3.5" /> Separar
                </button>
              )}
            </div>
          ))}
        </div>
      )}
      {g.parecidos.length > 0 && (
        <>
          <div className="label mb-1">Parece a mesma pessoa?</div>
          <p className="mb-2 text-xs text-muted">Grupos de rosto parecido que não foram juntados automaticamente. Compare as fotos antes de fundir.</p>
          <div className="space-y-2">
            {g.parecidos.map((p) => (
              <div key={p.id} className="flex items-center gap-3 rounded-lg border border-border p-2">
                {p.capa_id != null && <img src={urlRosto(p.capa_id)} alt="" className="size-12 rounded object-cover" loading="lazy" />}
                <div className="min-w-0 flex-1 text-sm">
                  <Link to={`/rostos?grupo=${p.id}`} className="font-medium hover:text-accent hover:underline">
                    {nomeGrupo(p)}
                  </Link>
                  <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted">
                    {num(p.n_rostos)} rostos · {num(p.n_arquivos)} arquivos
                    {p.faixa && (
                      <span className={clsx("chip py-0 text-[0.625rem]", FAIXA[p.faixa].cor)} title={FAIXA[p.faixa].titulo}>
                        {sim2(p.similaridade)} · {FAIXA[p.faixa].rotulo}
                      </span>
                    )}
                    {p.separado && <span className="chip py-0 text-[0.625rem]">separado por você</span>}
                  </div>
                </div>
                {podeEditar && !p.separado && (
                  <button
                    className="btn px-2 py-0.5 text-xs"
                    disabled={fundir.isPending}
                    onClick={() => fundir.mutate(p.id)}
                    title={`Juntar ${p.rotulo} neste grupo`}
                  >
                    <Combine className="size-3.5" /> Fundir neste
                  </button>
                )}
              </div>
            ))}
          </div>
        </>
      )}
    </section>
  );
}

// ─── Detalhe do grupo ────────────────────────────────────────────────────────

export function Detalhe({
  id,
  grupos,
  onBuscarGrupo,
  onBuscarRosto,
}: {
  id: number;
  grupos: GrupoOpcao[];
  onBuscarGrupo: (id: number) => void;
  onBuscarRosto: (id: number) => void;
}) {
  const { podeEditar } = useAuth();
  const toast = useToast();
  const invalidar = useInvalidarRostos();
  const q = useQuery({ queryKey: ["rosto-grupo", id], queryFn: () => api.get<GrupoDetalhe>(`/rostos/grupos/${id}`) });
  const [rotulo, setRotulo] = useState<string | null>(null);
  const [aberto, setAberto] = useState<Rosto | null>(null);
  const [irrelevante, setIrrelevante] = useState(false);
  const renomear = useMutation({
    mutationFn: () => api.patch(`/rostos/grupos/${id}`, { rotulo }),
    onSuccess: () => {
      invalidar();
      setRotulo(null);
    },
    onError: (e) => toast(msgErro(e), "erro"),
  });
  const marcar = useMutation({
    mutationFn: () => api.post<{ marcados: number }>(`/rostos/grupos/${id}/marcar`, { marca: "irrelevante" }),
    onSuccess: (r) => {
      invalidar();
      setIrrelevante(false);
      toast(`${num(r.marcados)} rostos marcados como irrelevantes`);
    },
    onError: (e) => toast(msgErro(e), "erro"),
  });
  if (q.isLoading) return <Carregando />;
  if (q.error) return <Erro erro={q.error} />;
  const g = q.data!;
  const porQualidade = { boa: 0, media: 0, ruim: 0 };
  for (const r of g.rostos) porQualidade[r.qualidade]++;
  return (
    <div className="fade-in">
      <div className="flex flex-wrap items-start gap-4 px-6 pb-3 pt-5">
        {g.capa_id != null && <img src={urlRosto(g.capa_id)} alt="" className="size-24 rounded-xl object-cover" />}
        <div className="min-w-0 flex-1">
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
            <div className="text-lg font-semibold">
              {nomeGrupo(g)}
              {g.estado === "confirmada" && <span className="ml-2 text-sm font-normal text-muted">{g.rotulo}</span>}
              {podeEditar && (
                <button className="btn btn-ghost ml-1 p-1" title="Renomear" onClick={() => setRotulo(g.rotulo)}>
                  <Pencil className="size-3.5" />
                </button>
              )}
            </div>
          )}
          <div className="text-xs text-muted">
            {num(g.n_rostos)} rostos em {num(g.n_arquivos)} arquivos · {num(g.n_conversas)} conversas · coesão {sim2(g.coesao)}
            {porQualidade.ruim > 0 && ` · ${num(porQualidade.ruim)} de qualidade ruim (postos por você)`}
          </div>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {!semBuscaDeRosto() && (
              <button
                className="btn px-2 py-1 text-xs"
                onClick={() => onBuscarGrupo(g.id)}
                title="Procura no caso todo rostos parecidos que ainda não estão neste grupo (também os de qualidade ruim)"
              >
                <Search className="size-3.5" /> Buscar mais desta pessoa
              </button>
            )}
            {podeEditar && (
              <button className="btn px-2 py-1 text-xs" onClick={() => setIrrelevante(true)} title="Artista, vídeo da internet…: os rostos saem do agrupamento">
                <EyeOff className="size-3.5" /> Grupo irrelevante…
              </button>
            )}
          </div>
        </div>
      </div>
      <Identidade g={g} />
      <MesmaPessoa g={g} />
      {g.conversas.length > 0 && (
        <section className="border-t border-border px-6 py-4">
          <div className="label mb-2">Conversas</div>
          <div className="flex flex-wrap gap-1.5">
            {g.conversas.slice(0, 40).map((c) => (
              <Link key={c.conversa_id} to={`/conversas/${c.conversa_id}`} className="chip hover:border-accent">
                {c.conversa ?? `#${c.conversa_id}`} <span className="text-faint">{c.rostos}</span>
              </Link>
            ))}
            {g.conversas.length > 40 && <span className="text-xs text-faint">+{g.conversas.length - 40}</span>}
          </div>
        </section>
      )}
      <section className="border-t border-border px-6 py-4">
        <div className="label mb-2">Rostos ({num(g.rostos.length)})</div>
        <div className="flex flex-wrap gap-2">
          {g.rostos.map((r) => (
            <Miniatura
              key={r.id}
              r={r}
              onClick={() => setAberto({ ...r, grupo_id: g.id, grupo: g.rotulo, pessoa: g.estado === "confirmada" ? g.entidade : null })}
              rodape={
                r.fixo ? (
                  <span className="text-muted">analista</span>
                ) : (
                  <span className={r.faixa ? FAIXA[r.faixa].cor : "text-faint"}>{sim2(r.similaridade)}</span>
                )
              }
            />
          ))}
        </div>
      </section>
      {aberto && (
        <RostoModal
          r={aberto}
          grupos={grupos}
          onClose={() => setAberto(null)}
          onBuscar={
            semBuscaDeRosto()
              ? undefined
              : (rid) => {
                  setAberto(null);
                  onBuscarRosto(rid);
                }
          }
        />
      )}
      {irrelevante && (
        <Modal titulo="Marcar o grupo como irrelevante" onClose={() => setIrrelevante(false)}>
          <p className="text-sm text-muted">
            Os {num(g.n_rostos)} rostos deste grupo ficam marcados como <b>irrelevantes</b> (artista, vídeo da internet, figurante…) e saem do agrupamento. A
            marca pode ser tirada rosto a rosto, e fica na auditoria.
          </p>
          <div className="mt-4 flex justify-end gap-2">
            <button className="btn" onClick={() => setIrrelevante(false)}>
              Cancelar
            </button>
            <button className="btn btn-primary" disabled={marcar.isPending} onClick={() => marcar.mutate()}>
              <EyeOff className="size-4" /> Marcar
            </button>
          </div>
        </Modal>
      )}
    </div>
  );
}
