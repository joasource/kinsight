import clsx from "clsx";
import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Check, Download, FileDown } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, urlLeitor, urlPacoteLeitor, previaDe } from "@/api/client";
import type { Colecao, ConversaLeitor, ModeloRecorte as Modelo, OpcoesLeitor as Opcoes, PacoteLeitor, Remetente, Tarefa } from "@/api/types";
import { usePastaDestino } from "@/components/PastaDestino";
import { Carregando, Erro, Modal, Segmentado, useToast } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { dataHora, num, tamanho } from "@/lib/format";
import { useMarcadores } from "@/lib/marcadores";

// Assistente do pacote do leitor: modelo → o quê → quais mensagens → camadas e mídias. O recorte é aplicado no
// servidor: o que fica de fora não entra no pacote (index.html), não só deixa de aparecer.

/** O que chega do leitor ao vivo (botão Exportar) ou da página Conversas. */
export interface SementeExportacao {
  conversas?: number[];
  colecoes?: string[];
  itens?: number[];
}

/** Lê (e consome) a seleção que o leitor ao vivo deixou para o assistente. */
export function lerSementeDoLeitor(caso: string | null): { semente?: SementeExportacao; erro?: string } {
  let bruto: string | null = null;
  try {
    bruto = localStorage.getItem("kinsight.exportarLeitor");
    localStorage.removeItem("kinsight.exportarLeitor");
  } catch {
    return {};
  }
  if (!bruto) return {};
  try {
    const s = JSON.parse(bruto) as { caso: string | null; itens: number[]; conversa: number | null; colecao: string | null; em: number };
    if (Date.now() - s.em > 6 * 3600e3) return {};
    if (s.caso && caso && s.caso !== caso) return { erro: `A seleção veio do caso “${s.caso}”: abra esse caso e exporte de novo pelo leitor.` };
    return { semente: { itens: s.itens ?? [], conversas: s.conversa ? [s.conversa] : [], colecoes: s.colecao ? [s.colecao] : [] } };
  } catch {
    return {};
  }
}

const PASSOS = ["Modelo", "O quê", "Mensagens", "Camadas e mídias"];
const REL = [
  { valor: "0", rotulo: "Todas" },
  { valor: "1", rotulo: "Baixa+" },
  { valor: "2", rotulo: "Média+" },
  { valor: "3", rotulo: "Alta" },
];

function Caixa({ marcado, onChange, children, titulo }: { marcado: boolean; onChange: (v: boolean) => void; children: React.ReactNode; titulo?: string }) {
  return (
    <label className="flex items-start gap-2 text-sm" title={titulo}>
      <input type="checkbox" className="mt-0.5 accent-[var(--accent)]" checked={marcado} onChange={(e) => onChange(e.target.checked)} />
      <span>{children}</span>
    </label>
  );
}

export default function ExportarLeitor({ onClose, semente }: { onClose: () => void; semente?: SementeExportacao }) {
  const nav = useNavigate();
  const toast = useToast();
  const { podeEditar } = useAuth();
  const [passo, setPasso] = useState(0);
  const [modelo, setModelo] = useState<string | null>(null);
  const [conversas, setConversas] = useState<number[]>(semente?.conversas ?? []);
  const [escolher, setEscolher] = useState(!!semente?.conversas?.length);
  const [filtro, setFiltro] = useState("");
  const [cols, setCols] = useState<string[]>(semente?.colecoes ?? []);
  const [itens, setItens] = useState<number[]>(semente?.itens ?? []);
  const [marcadores, setMarcadores] = useState<string[]>([]);
  const [de, setDe] = useState("");
  const [ate, setAte] = useState("");
  const [relMin, setRelMin] = useState(0);
  const [tipos, setTipos] = useState<string[]>([]);
  const [rems, setRems] = useState<string[]>([]);
  const [contexto, setContexto] = useState(0);
  const [camadas, setCamadas] = useState<string[]>([]);
  const [copiar, setCopiar] = useState(true);
  const [limiteVideo, setLimiteVideo] = useState<number | null>(null);

  const opcoes = useQuery({ queryKey: ["leitor-opcoes"], queryFn: () => api.get<Opcoes>("/leitor/opcoes"), staleTime: Infinity });
  const mk = useMarcadores();
  const comItens = mk.lista.filter((m) => m.n > 0);
  const colecoes = useQuery({ queryKey: ["colecoes"], queryFn: () => api.get<Colecao[]>("/colecoes"), enabled: podeEditar });
  const convs = useQuery({
    queryKey: ["leitor-conversas"],
    queryFn: () => api.get<{ itens: ConversaLeitor[] }>("/leitor/conversas"),
    enabled: escolher || conversas.length > 0,
  });
  const convsRem = escolher ? conversas : [];
  const remetentes = useQuery({
    queryKey: ["leitor-remetentes", convsRem],
    queryFn: () => api.get<Remetente[]>(`/leitor/remetentes?conversas=${convsRem.join(",")}`),
    enabled: convsRem.length > 0 && convsRem.length <= 20,
  });
  const params = {
    modelo,
    conversas: escolher ? conversas : [],
    colecoes: cols,
    itens,
    marcadores,
    de: de || null,
    ate: ate || null,
    relevancia_min: relMin,
    tipos,
    remetentes: convsRem.length ? rems : [],
    contexto,
    camadas,
    copiar_arquivos: copiar,
    video_max_mb: copiar ? limiteVideo : null,
  };
  const faltaMarcador = modelo === "marcados" && !marcadores.length;
  const previa = useQuery({
    queryKey: ["previa-leitor", params],
    queryFn: () => previaDe("leitor", params),
    enabled: podeEditar && !!modelo && !faltaMarcador,
  });
  const lista = useQuery({ queryKey: ["leitor-pacotes"], queryFn: () => api.get<{ itens: PacoteLeitor[] }>("/leitor/pacotes") });
  const { pasta: pastaDestino, bloco: blocoDestino } = usePastaDestino();
  const criar = useMutation({
    mutationFn: () => api.post<Tarefa>("/tarefas", { operacao: "leitor", parametros: { ...params, pasta_destino: pastaDestino } }),
    onSuccess: (t) => nav(`/tarefas/${t.id}`),
    onError: (e) => toast(e instanceof Error ? e.message : String(e), "erro"),
  });

  const escolherModelo = (m: Modelo) => {
    setModelo(m.id);
    setRelMin(m.valores.relevancia_min);
    setContexto(m.valores.contexto);
    setCamadas(m.valores.camadas);
    setCopiar(m.valores.copiar_arquivos);
    setPasso(1);
  };
  const alternar = <T,>(lista: T[], set: (v: T[]) => void, v: T) => set(lista.includes(v) ? lista.filter((x) => x !== v) : [...lista, v]);
  const pv = previa.data;
  // Só conversas: as coleções (id "todos-video"…) vêm na mesma lista, mas têm a seção própria abaixo.
  const visiveis = (convs.data?.itens ?? []).filter(
    (c): c is ConversaLeitor & { id: number } => typeof c.id === "number" && (!filtro || `${c.nome} ${c.sub}`.toLowerCase().includes(filtro.toLowerCase())),
  );
  const nomeModelo = opcoes.data?.modelos.find((m) => m.id === modelo)?.titulo;
  const semNada = escolher && !conversas.length && !itens.length && !cols.length;
  const podeGerar = !!modelo && !!pv && pv.itens > 0 && !semNada && !faltaMarcador && !criar.isPending;

  return (
    <Modal titulo="Leitor de conversas" onClose={onClose} largura="max-w-2xl">
      <p className="text-sm text-muted">
        <a className="text-accent underline" href={urlLeitor()} target="_blank" rel="noopener">
          Abrir o leitor ao vivo
        </a>{" "}
        ou gerar um <b>pacote para entregar</b>: abre em qualquer navegador, sem o kinsight, com as mídias copiadas, <code>SHA256SUMS</code> e{" "}
        <code>manifesto.json</code>. O que você deixar de fora <b>não entra</b> no pacote.
      </p>
      {podeEditar && (
        <div className="mt-4">
          <ol className="mb-4 flex flex-wrap gap-1.5 text-xs">
            {PASSOS.map((p, i) => (
              <li key={p}>
                <button
                  type="button"
                  disabled={!modelo && i > 0}
                  onClick={() => setPasso(i)}
                  className={clsx("chip", passo === i ? "border-accent bg-accent/15 text-accent" : "text-muted", !modelo && i > 0 && "opacity-50")}
                >
                  {i + 1}. {p}
                  {i === 0 && nomeModelo ? `: ${nomeModelo}` : ""}
                </button>
              </li>
            ))}
          </ol>
          {opcoes.isLoading && <Carregando />}
          {opcoes.error && <Erro erro={opcoes.error} />}

          {passo === 0 && opcoes.data && (
            <div className="space-y-2">
              <div className="text-xs text-muted">Escolha um modelo para começar (dá para ajustar tudo nos passos seguintes):</div>
              {opcoes.data.modelos.map((m) => {
                const bloqueado = (!!m.exige_itens && !itens.length) || (!!m.exige_marcadores && !comItens.length);
                return (
                  <button
                    type="button"
                    key={m.id}
                    disabled={bloqueado}
                    onClick={() => escolherModelo(m)}
                    className={clsx(
                      "w-full rounded-lg border p-3 text-left text-sm transition",
                      modelo === m.id ? "border-accent bg-accent/10" : "border-border hover:border-accent/60",
                      bloqueado && "cursor-not-allowed opacity-60",
                    )}
                  >
                    <div className="flex items-center gap-2 font-medium">
                      {modelo === m.id && <Check className="size-4 text-accent" />}
                      {m.titulo}
                    </div>
                    <div className="mt-0.5 text-xs text-muted">{m.descricao}</div>
                    {bloqueado && m.exige_marcadores && (
                      <div className="mt-1 text-xs text-warn">
                        Nenhum item marcado no caso: marque os itens na página <b>Análise</b> (marcadores) e volte aqui.
                      </div>
                    )}
                    {bloqueado && m.exige_itens && (
                      <div className="mt-1 text-xs text-warn">
                        No leitor ao vivo, use <b>Selecionar</b> nas mensagens e depois <b>Exportar</b>: a seleção chega aqui.
                      </div>
                    )}
                  </button>
                );
              })}
            </div>
          )}

          {passo === 1 && (
            <div className="space-y-3 text-sm">
              {itens.length > 0 && (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-accent/40 bg-accent/5 p-3">
                  <span>
                    <b>{num(itens.length)}</b> {itens.length === 1 ? "mensagem marcada" : "mensagens marcadas"} no leitor
                    {pv ? ` em ${num(pv.conversas)} ${pv.conversas === 1 ? "conversa" : "conversas"}` : ""}.
                  </span>
                  <button
                    type="button"
                    className="btn px-2 py-0.5 text-xs"
                    onClick={() => (setItens([]), modelo === "escolhidas" && setModelo(null), modelo === "escolhidas" && setPasso(0))}
                  >
                    Não usar a seleção
                  </button>
                </div>
              )}
              {(comItens.length > 0 || marcadores.length > 0) && (
                <div className={clsx("rounded-lg border p-3", faltaMarcador ? "border-warn/60" : "border-border")}>
                  <div className="mb-1.5">
                    Só os itens com algum destes marcadores{" "}
                    <span className="text-faint">
                      — página Análise; {marcadores.length ? "os filtros do passo 3 valem dentro deles" : "sem marcador escolhido, este filtro não vale"}
                    </span>
                  </div>
                  <div className="flex max-h-32 flex-wrap gap-1.5 overflow-y-auto">
                    {comItens.map((m) => {
                      const ativo = marcadores.includes(m.nome);
                      return (
                        <label
                          key={m.nome}
                          className={clsx(
                            "flex cursor-pointer items-center gap-1.5 rounded-md border px-2 py-0.5 text-xs",
                            ativo ? "border-[var(--accent)]" : "border-border",
                          )}
                          title={m.comentario ?? undefined}
                        >
                          <input
                            type="checkbox"
                            className="accent-[var(--accent)]"
                            checked={ativo}
                            onChange={() => alternar(marcadores, setMarcadores, m.nome)}
                          />
                          <span className="inline-block size-3 rounded-sm" style={{ background: m.cor }} />
                          {m.nome}
                          <span className="text-faint">{num(m.n)}</span>
                        </label>
                      );
                    })}
                  </div>
                  {faltaMarcador && <div className="mt-1.5 text-xs text-warn">O modelo “Itens marcados” precisa de ao menos um marcador.</div>}
                </div>
              )}
              <Caixa marcado={escolher} onChange={(v) => (setEscolher(v), v || setConversas([]))}>
                Escolher as conversas{" "}
                <span className="text-faint">
                  —{" "}
                  {itens.length
                    ? "além das que têm mensagens marcadas"
                    : marcadores.length
                      ? "sem isso, entram as conversas dos itens marcados"
                      : "sem isso, entram as que têm itens analisados pela IA"}
                </span>
              </Caixa>
              {escolher && (
                <div className="rounded-lg border border-border">
                  <input
                    className="input w-full rounded-b-none border-0 border-b border-border text-xs"
                    placeholder="Filtrar conversas…"
                    value={filtro}
                    onChange={(e) => setFiltro(e.target.value)}
                  />
                  <div className="max-h-56 overflow-y-auto p-1">
                    {convs.isLoading && <Carregando />}
                    {visiveis.map((c) => (
                      <label key={c.id} className="flex items-center gap-2 rounded px-2 py-1 text-xs hover:bg-surface-2">
                        <input
                          type="checkbox"
                          className="accent-[var(--accent)]"
                          checked={conversas.includes(c.id)}
                          onChange={() => alternar(conversas, setConversas, c.id)}
                        />
                        <span className="min-w-0 flex-1 truncate">{c.nome}</span>
                        <span className="text-faint">
                          {num(c.n)} itens{c.analisados ? ` · ${num(c.analisados)} analisados` : ""}
                          {c.altas ? ` · ${c.altas} alta` : ""}
                        </span>
                      </label>
                    ))}
                  </div>
                  <div className="border-t border-border px-2 py-1 text-[0.6875rem] text-faint">{conversas.length} escolhida(s)</div>
                </div>
              )}
              {!!colecoes.data?.length && (
                <div>
                  <div className="mb-1 text-xs text-muted">Incluir também as coleções do aparelho (os mesmos itens das conversas, reunidos por tipo):</div>
                  <div className="flex flex-wrap gap-x-4 gap-y-1">
                    {colecoes.data.map((c) => (
                      <label key={c.id} className="flex items-center gap-1.5 text-xs">
                        <input
                          type="checkbox"
                          className="accent-[var(--accent)]"
                          checked={cols.includes(c.id)}
                          onChange={() => alternar(cols, setCols, c.id)}
                        />
                        {c.icone} {c.nome}
                        {c.aparelho && ` · ${c.aparelho}`} <span className="text-faint">({num(c.n)})</span>
                      </label>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {passo === 2 && opcoes.data && (
            <div className="space-y-4 text-sm">
              {itens.length > 0 && <div className="text-xs text-muted">Os filtros abaixo valem dentro das {num(itens.length)} mensagens marcadas.</div>}
              {marcadores.length > 0 && (
                <div className="text-xs text-muted">
                  Os filtros abaixo valem dentro dos itens com {marcadores.length === 1 ? "o marcador" : "algum dos marcadores"} {marcadores.join(", ")}; o
                  contexto traz as mensagens ao redor deles.
                </div>
              )}
              <div className="flex flex-wrap items-end gap-3">
                <label className="text-xs text-muted">
                  De
                  <input type="date" className="input mt-1 block text-sm" value={de} onChange={(e) => setDe(e.target.value)} />
                </label>
                <label className="text-xs text-muted">
                  Até
                  <input type="date" className="input mt-1 block text-sm" value={ate} onChange={(e) => setAte(e.target.value)} />
                </label>
                {(de || ate) && (
                  <button type="button" className="btn btn-ghost px-2 py-1 text-xs" onClick={() => (setDe(""), setAte(""))}>
                    Todo o período
                  </button>
                )}
              </div>
              <div>
                <div className="mb-1 text-xs text-muted">Relevância (a do analista quando ele ajustou ou descartou; senão, a da IA)</div>
                <Segmentado valor={String(relMin)} opcoes={REL} onChange={(v) => setRelMin(Number(v))} />
                {relMin > 0 && <div className="mt-1 text-xs text-faint">Mensagens não analisadas pela IA ficam de fora (a não ser como contexto).</div>}
              </div>
              <div>
                <div className="mb-1 text-xs text-muted">Tipos de mensagem {tipos.length ? "" : <span className="text-faint">— todos</span>}</div>
                <div className="flex flex-wrap gap-1.5">
                  {opcoes.data.tipos.map((t) => (
                    <button
                      type="button"
                      key={t.id}
                      onClick={() => alternar(tipos, setTipos, t.id)}
                      className={clsx("chip text-xs", tipos.includes(t.id) && "border-accent bg-accent/15 text-accent")}
                    >
                      {t.rotulo}
                    </button>
                  ))}
                </div>
              </div>
              <div>
                <div className="mb-1 text-xs text-muted">Remetentes {rems.length ? "" : <span className="text-faint">— todos</span>}</div>
                {!convsRem.length ? (
                  <div className="text-xs text-faint">Escolha as conversas (passo 2) para filtrar por quem enviou.</div>
                ) : convsRem.length > 20 ? (
                  <div className="text-xs text-faint">Com mais de 20 conversas escolhidas, o filtro por remetente não fica disponível.</div>
                ) : remetentes.isLoading ? (
                  <Carregando />
                ) : (
                  <div className="flex max-h-32 flex-wrap gap-1.5 overflow-y-auto">
                    {(remetentes.data ?? []).map((r) => (
                      <button
                        type="button"
                        key={r.id}
                        onClick={() => alternar(rems, setRems, r.id)}
                        className={clsx("chip text-xs", rems.includes(r.id) && "border-accent bg-accent/15 text-accent")}
                      >
                        {r.nome} <span className="text-faint">({num(r.n)})</span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
              <label className="flex items-center gap-2 text-sm">
                Contexto: incluir
                <input
                  type="number"
                  min={0}
                  max={50}
                  className="input w-16 text-sm"
                  value={contexto}
                  onChange={(e) => setContexto(Math.max(0, Math.min(50, Number(e.target.value) || 0)))}
                />
                mensagem(ns) antes e depois de cada uma que passou nos filtros
              </label>
            </div>
          )}

          {passo === 3 && opcoes.data && (
            <div className="space-y-2.5">
              <div className="text-xs text-muted">O texto original das mensagens sempre vai. Além dele:</div>
              {opcoes.data.camadas.map((c) => (
                <Caixa key={c.id} marcado={camadas.includes(c.id)} onChange={() => alternar(camadas, setCamadas, c.id)}>
                  {c.rotulo} <span className="text-faint">— {c.descricao}</span>
                </Caixa>
              ))}
              <div className="flex gap-2 pt-1 text-xs">
                <button type="button" className="btn px-2 py-0.5" onClick={() => setCamadas(opcoes.data.camadas.map((c) => c.id))}>
                  Todas
                </button>
                <button type="button" className="btn px-2 py-0.5" onClick={() => setCamadas([])}>
                  Só o texto original
                </button>
              </div>
              <div className="mt-3 border-t border-border pt-3">
                <Caixa marcado={copiar} onChange={setCopiar}>
                  Copiar as mídias e as fotos de perfil <span className="text-faint">— só as das mensagens que entram, com o SHA-256 reconferido</span>
                </Caixa>
                {copiar && (
                  <label className="ml-6 mt-2 flex items-center gap-2 text-sm">
                    <input
                      type="checkbox"
                      className="accent-[var(--accent)]"
                      checked={limiteVideo != null}
                      onChange={(e) => setLimiteVideo(e.target.checked ? 50 : null)}
                    />
                    Deixar de fora vídeos acima de
                    <input
                      type="number"
                      min={1}
                      className="input w-20 text-sm"
                      disabled={limiteVideo == null}
                      value={limiteVideo ?? 50}
                      onChange={(e) => setLimiteVideo(Math.max(1, Number(e.target.value) || 1))}
                    />
                    MB
                  </label>
                )}
              </div>
            </div>
          )}

          {modelo && (
            <div className="mt-4 rounded-lg bg-surface-2 p-3 text-sm">
              {faltaMarcador ? (
                <span className="text-xs text-warn">Escolha ao menos um marcador (passo 2).</span>
              ) : previa.isLoading ? (
                "Calculando…"
              ) : previa.error ? (
                <Erro erro={previa.error} />
              ) : pv ? (
                <>
                  <div>
                    <b>{num(pv.itens)}</b> de {num(pv.itens_total)} mensagens · {num(pv.conversas)} {pv.conversas === 1 ? "conversa" : "conversas"}
                    {!!pv.colecoes && ` + ${num(pv.colecoes)} ${pv.colecoes === 1 ? "coleção" : "coleções"}`}
                    {copiar && ` · ${num(pv.arquivos)} arquivos (${tamanho(pv.bytes)})`}
                  </div>
                  {marcadores.length > 0 && (
                    <div className="mt-1 text-xs text-muted">
                      {num(pv.marcados)} {pv.marcados === 1 ? "item marcado" : "itens marcados"}
                      {pv.itens > pv.marcados ? ` + ${num(pv.itens - pv.marcados)} de contexto` : ""}
                    </div>
                  )}
                  {!!pv.recorte?.length && <div className="mt-1 text-xs text-muted">Recorte: {pv.recorte.join(" · ")}</div>}
                  {!pv.recorte?.length && <div className="mt-1 text-xs text-muted">Sem recorte: as conversas inteiras, com toda a análise.</div>}
                  {!!pv.emails_fora && (
                    <div className="mt-1 text-xs text-warn">
                      {num(pv.emails_fora)} e-mail(s) do recorte não vão neste pacote: o leitor exportado não leva e-mails. Use o Caso portátil (módulo
                      E-mails).
                    </div>
                  )}
                  {!!pv.acervos_fora && (
                    <div className="mt-1 text-xs text-warn">
                      {num(pv.acervos_fora)} item(ns) de acervo (arquivos do Drive, fotos da nuvem, atividade, notas, calendário) do recorte não vão neste
                      pacote: o leitor exportado leva só diálogos. Eles seguem na Análise e no Explorador do Caso portátil.
                    </div>
                  )}
                  {!!pv.alvos_vazios && (
                    <div className="mt-1 text-xs text-warn">
                      {num(pv.alvos_vazios)} conversa(s)/coleção(ões) sem nenhuma mensagem no recorte: ficam fora do pacote.
                    </div>
                  )}
                  {copiar && !!pv.videos_fora && (
                    <div className="mt-1 text-xs text-warn">{num(pv.videos_fora)} vídeo(s) acima do limite: aparecem como “não incluído”.</div>
                  )}
                  {copiar && !!pv.sem_arquivo && (
                    <div className="mt-1 text-xs text-warn">{num(pv.sem_arquivo)} mídia(s) sem arquivo na extração: aparecem como indisponíveis.</div>
                  )}
                  {pv.itens === 0 && <div className="mt-1 text-xs text-danger">Nenhuma mensagem dentro do recorte.</div>}
                </>
              ) : null}
            </div>
          )}
          {passo === 3 && <div className="mt-4">{blocoDestino}</div>}

          <div className="mt-4 flex items-center justify-between gap-2">
            <button type="button" className="btn" disabled={passo === 0} onClick={() => setPasso((p) => p - 1)}>
              <ArrowLeft className="size-4" /> Voltar
            </button>
            {passo < PASSOS.length - 1 ? (
              <button type="button" className="btn" disabled={!modelo} onClick={() => setPasso((p) => p + 1)}>
                Avançar <ArrowRight className="size-4" />
              </button>
            ) : (
              <button type="button" className="btn btn-primary" disabled={!podeGerar} onClick={() => criar.mutate()}>
                <FileDown className="size-4" /> Gerar pacote
              </button>
            )}
          </div>
        </div>
      )}
      <div className="label mb-2 mt-5">Pacotes gerados</div>
      {lista.isLoading ? (
        <Carregando />
      ) : !lista.data?.itens.length ? (
        <div className="text-sm text-muted">Nenhum pacote gerado ainda.</div>
      ) : (
        <div className="max-h-72 space-y-2 overflow-y-auto">
          {lista.data.itens.map((p) => {
            const m = opcoes.data?.modelos.find((x) => x.id === p.parametros?.recorte?.modelo);
            return (
              <div key={p.nome} className="rounded-lg border border-border p-3 text-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-medium">
                    {dataHora(p.gerado_em)}
                    {m && <span className="chip ml-2 py-0 text-[0.625rem]">{m.titulo}</span>}
                  </span>
                  <span className="text-xs text-muted">
                    {p.gerado_por}
                    {p.conteudo && (
                      <>
                        {" "}
                        · {num(p.conteudo.conversas)} conversas · {num(p.conteudo.itens)} itens
                        {p.conteudo.mensagens_fora_do_recorte ? ` (${num(p.conteudo.mensagens_fora_do_recorte)} fora do recorte)` : ""} ·{" "}
                        {num(p.conteudo.arquivos_copiados)} arquivos · {num(p.conteudo.fotos_perfil)} fotos
                      </>
                    )}
                  </span>
                </div>
                <div className="mt-2 flex items-center gap-2">
                  <a className="btn px-2 py-0.5 text-xs" href={urlPacoteLeitor(p.nome)}>
                    <Download className="size-3" /> {p.nome}.zip <span className="text-faint">{tamanho(p.bytes)}</span>
                  </a>
                  <span className="text-xs text-faint">descompacte e abra index.html</span>
                </div>
                <div className="mt-1.5 break-all font-mono text-[0.625rem] text-faint" title="SHA-256 do manifesto">
                  manifesto {p.manifesto_sha256}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </Modal>
  );
}
