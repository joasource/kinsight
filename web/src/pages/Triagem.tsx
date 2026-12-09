import clsx from "clsx";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useVirtualizer } from "@tanstack/react-virtual";
import { AudioLines, FileText, Globe, Play, Quote, Sparkles, TriangleAlert } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, urlAnexo, urlImagemAnexo } from "@/api/client";
import type { Anexo, AudioDetalhe, AudioItem, LlmResumo, NaImagem, PaginaItens } from "@/api/types";
import AudioDrawer from "@/components/AudioDrawer";
import { Ampliada, anexosVisiveis, CapaPdf, ehAudio, ehPdf, ItemDrawer } from "@/components/ItemConversa";
import { Cabecalho } from "@/components/Layout";
import { BotoesTriagem } from "@/components/LlmPainel";
import NovaAnalise from "@/components/NovaAnalise";
import { Carregando, Erro, Kpi, Segmentado, Vazio } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { CATEGORIA_IMAGEM, data, dataHora, hora, nomeConta, nomeConversa, num, pct } from "@/lib/format";
import { IaBadge, rotuloChave, TIPO_ENTIDADE, useCategorias } from "@/lib/llm";

const PAGINA = 100;
type Estado = "pendente" | "confirmado" | "ajustado" | "descartado" | "todos";

export default function Triagem() {
  const { podeEditar } = useAuth();
  const [sp, setSp] = useSearchParams();
  const [nova, setNova] = useState(false);
  const estado = (sp.get("estado") as Estado) || "pendente";
  const rel = sp.get("rel") || "2";
  const cat = sp.get("categoria") || "";
  const sel = sp.get("audio") ? Number(sp.get("audio")) : null;
  const { descricao } = useCategorias();

  const setParam = useCallback(
    (k: string, v: string | null) =>
      setSp(
        (p) => {
          const n = new URLSearchParams(p);
          if (v == null || v === "") n.delete(k);
          else n.set(k, v);
          return n;
        },
        { replace: true },
      ),
    [setSp],
  );

  const resumo = useQuery({ queryKey: ["llm-resumo"], queryFn: () => api.get<LlmResumo>("/llm/resumo") });
  const filtros = { llm_rel_min: rel, triagem: estado === "todos" ? undefined : estado, categoria: cat || undefined };
  const q = useInfiniteQuery({
    queryKey: ["triagem", filtros],
    queryFn: ({ pageParam }) => api.get<PaginaItens>("/audios", { ...filtros, ordem: "llm", direcao: "desc", offset: pageParam, limit: PAGINA }),
    initialPageParam: 0,
    getNextPageParam: (ult, todas) => {
      const n = todas.reduce((s, p) => s + p.itens.length, 0);
      return n < ult.total ? n : undefined;
    },
    enabled: (resumo.data?.analisados ?? 0) > 0,
  });
  const itens = useMemo(() => q.data?.pages.flatMap((p) => p.itens) ?? [], [q.data]);
  const total = q.data?.pages[0]?.total ?? 0;

  const box = useRef<HTMLDivElement>(null);
  const virt = useVirtualizer({ count: itens.length, getScrollElement: () => box.current, estimateSize: () => 150, overscan: 6 });
  const vitens = virt.getVirtualItems();
  useEffect(() => {
    const ult = vitens[vitens.length - 1];
    if (ult && ult.index >= itens.length - 15 && q.hasNextPage && !q.isFetchingNextPage) q.fetchNextPage();
  }, [vitens, itens.length, q]);

  const idx = sel != null ? itens.findIndex((i) => i.id === sel) : -1;
  // Foto, vídeo, documento ou texto abre a gaveta de item; só áudio abre a do player.
  // Fora da lista carregada (link direto), decide pelo detalhe (mesma chave de cache das gavetas).
  const detalhe = useQuery({
    queryKey: ["audio", sel],
    queryFn: () => api.get<AudioDetalhe>(`/audios/${sel}`),
    enabled: sel != null && idx < 0,
  });
  const selItem = idx >= 0 ? itens[idx] : detalhe.data;
  const [ampliar, setAmpliar] = useState<{ lista: Anexo[]; atual: Anexo } | null>(null);
  const mover = (d: number) => {
    const n = itens[idx + d];
    if (n) {
      setParam("audio", String(n.id));
      virt.scrollToIndex(idx + d, { align: "auto" });
    }
  };

  const r = resumo.data;
  const pendentes = r?.triagem.pendente ?? 0;

  if (resumo.isLoading) return <Carregando tela />;
  if (resumo.error) return <Erro erro={resumo.error} />;

  return (
    <div className="flex h-full">
      <div className="flex min-w-0 flex-1 flex-col">
        <Cabecalho
          titulo="Triagem por IA"
          sub={
            r && r.analisados
              ? `${num(r.analisados)} de ${num(r.com_texto)} ${r.com_mensagens ? "itens com texto (áudios, mensagens e mídias)" : "áudios com transcrição"} analisados (${pct(r.analisados, r.com_texto)})`
              : "O modelo lê cada conversa em ordem e sugere o que merece atenção; o analista decide."
          }
        >
          <Link className="btn" to="/explorar?analisado=true&ordem=llm&dir=desc">
            <AudioLines className="size-4" /> Ver no Explorador
          </Link>
          {podeEditar && (
            <button className="btn btn-primary" onClick={() => setNova(true)}>
              <Sparkles className="size-4" /> Nova análise
            </button>
          )}
        </Cabecalho>

        {!r?.analisados ? (
          <div className="p-6">
            <Vazio titulo="Nenhuma análise ainda">
              <div className="mx-auto max-w-lg space-y-3">
                <p>
                  Comece por uma <b>amostra</b> de algumas centenas de itens, revise o resultado aqui e, se preciso, ajuste o briefing e as categorias em{" "}
                  <Link to="/caso" className="text-accent underline">
                    Configurações do caso
                  </Link>{" "}
                  antes de analisar o caso inteiro.
                </p>
                {!r?.briefing && <p className="text-warn">O caso ainda não tem briefing.</p>}
                {podeEditar && (
                  <button className="btn btn-primary" onClick={() => setNova(true)}>
                    <Sparkles className="size-4" /> Nova análise
                  </button>
                )}
              </div>
            </Vazio>
          </div>
        ) : (
          <>
            <div className="grid grid-cols-2 gap-3 border-b border-border px-6 py-4 lg:grid-cols-5">
              <Kpi rotulo="Alta (3)" valor={num(r.relevancia["3"])} tom="danger" />
              <Kpi rotulo="Média (2)" valor={num(r.relevancia["2"])} tom="warn" />
              <Kpi rotulo="Baixa / irrelevante" valor={num((r.relevancia["1"] ?? 0) + (r.relevancia["0"] ?? 0))} />
              <Kpi rotulo="Aguardando triagem" valor={num(pendentes)} detalhe="relevância ≥ 2" tom="accent" />
              <Kpi
                rotulo="Citações a conferir"
                valor={num(r.trechos_divergentes)}
                detalhe="não literais na transcrição"
                tom={r.trechos_divergentes ? "warn" : undefined}
              />
            </div>
            <div className="flex flex-wrap items-center gap-3 border-b border-border px-6 py-2.5 text-sm">
              <Segmentado<Estado>
                valor={estado}
                onChange={(v) => setParam("estado", v === "pendente" ? null : v)}
                opcoes={[
                  { valor: "pendente", rotulo: "Pendentes" },
                  { valor: "confirmado", rotulo: "Confirmados" },
                  { valor: "ajustado", rotulo: "Ajustados" },
                  { valor: "descartado", rotulo: "Descartados" },
                  { valor: "todos", rotulo: "Todos" },
                ]}
              />
              <Segmentado
                valor={rel}
                onChange={(v) => setParam("rel", v === "2" ? null : v)}
                opcoes={[
                  { valor: "3", rotulo: "Alta" },
                  { valor: "2", rotulo: "Média ou alta" },
                  { valor: "0", rotulo: "Qualquer" },
                ]}
              />
              <select className="input py-1 text-xs" value={cat} onChange={(e) => setParam("categoria", e.target.value)}>
                <option value="">Todas as categorias</option>
                {r.categorias.map((c) => (
                  <option key={c.chave} value={c.chave}>
                    {rotuloChave(c.chave)} ({num(c.n_alta)})
                  </option>
                ))}
              </select>
              <span className="ml-auto text-muted">
                <b className="text-text tabular-nums">{num(total)}</b> itens
              </span>
            </div>
            <div ref={box} className="min-h-0 flex-1 overflow-y-auto">
              {q.error ? (
                <div className="p-6">
                  <Erro erro={q.error} />
                </div>
              ) : q.isLoading ? (
                <Carregando />
              ) : itens.length === 0 ? (
                <Vazio titulo={estado === "pendente" ? "Nada pendente neste filtro" : "Nenhum item"}>
                  {estado === "pendente" ? "Todos os itens sugeridos já passaram pela triagem." : "Ajuste os filtros."}
                </Vazio>
              ) : (
                <div style={{ height: virt.getTotalSize(), position: "relative" }}>
                  {vitens.map((v) => {
                    const a = itens[v.index];
                    return (
                      <div
                        key={a.id}
                        data-index={v.index}
                        ref={virt.measureElement}
                        className="absolute left-0 right-0 px-6 py-1.5"
                        style={{ transform: `translateY(${v.start}px)` }}
                      >
                        <Cartao
                          a={a}
                          ativo={a.id === sel}
                          onAbrir={() => setParam("audio", String(a.id))}
                          onAmpliar={(lista, atual) => setAmpliar({ lista, atual })}
                          descricao={descricao}
                        />
                      </div>
                    );
                  })}
                </div>
              )}
              {q.isFetchingNextPage && <Carregando texto="Carregando mais…" />}
            </div>
          </>
        )}
      </div>

      {sel != null && selItem && !ehAudio(selItem) ? (
        <ItemDrawer
          key={sel}
          id={sel}
          comLinkConversa
          remetente={(a) => (a.de_titular === 1 ? `${nomeConta(a)} (titular)` : a.remetente ? a.remetente_nome || a.remetente.split("@")[0] : null)}
          onClose={() => setParam("audio", null)}
          onPrev={idx > 0 ? () => mover(-1) : undefined}
          onNext={idx >= 0 && idx < itens.length - 1 ? () => mover(1) : undefined}
        />
      ) : sel != null && selItem ? (
        <AudioDrawer
          id={sel}
          onClose={() => setParam("audio", null)}
          onSelect={(id) => setParam("audio", String(id))}
          onPrev={idx > 0 ? () => mover(-1) : undefined}
          onNext={idx >= 0 && idx < itens.length - 1 ? () => mover(1) : undefined}
        />
      ) : sel != null ? null : (
        r && r.analisados > 0 && <Lateral r={r} cat={cat} setCat={(c) => setParam("categoria", c === cat ? null : c)} />
      )}
      {ampliar && (
        <Ampliada lista={ampliar.lista} atual={ampliar.atual} onTrocar={(n) => setAmpliar({ ...ampliar, atual: n })} onClose={() => setAmpliar(null)} />
      )}
      {nova && <NovaAnalise onClose={() => setNova(false)} />}
    </div>
  );
}

/** Miniaturas das fotos, vídeos e PDFs do item (no cartão da triagem). */
function Miniaturas({ a, onAmpliar }: { a: AudioItem; onAmpliar: (lista: Anexo[], atual: Anexo) => void }) {
  const arquivos = anexosVisiveis(a).filter((n) => n.tem_arquivo);
  const imagens = arquivos.filter((n) => n.tipo === "imagem" || n.tipo === "figurinha");
  const videos = arquivos.filter((n) => n.tipo === "video");
  const pdfs = arquivos.filter(ehPdf);
  if (!imagens.length && !videos.length && !pdfs.length) return null;
  return (
    <div className="mt-2 flex flex-wrap gap-1.5" onClick={(e) => e.stopPropagation()}>
      {imagens.slice(0, 4).map((n) => (
        <button key={n.id} type="button" onClick={() => onAmpliar(imagens, n)} className="overflow-hidden rounded border border-border">
          <img src={urlImagemAnexo(n)} alt="" loading="lazy" className="size-16 object-cover" />
        </button>
      ))}
      {videos.slice(0, 2).map((n) => (
        <div key={n.id} className="relative size-16 overflow-hidden rounded border border-border bg-black">
          <video src={urlAnexo(n.id)} preload="metadata" muted className="size-full object-cover" />
          <Play className="absolute inset-0 m-auto size-5 text-white/90" />
        </div>
      ))}
      {pdfs.slice(0, 2).map((n) => (
        <a
          key={n.id}
          href={urlAnexo(n.id)}
          target="_blank"
          rel="noopener noreferrer"
          className="overflow-hidden rounded border border-border"
          title={`${n.nome ?? "PDF"} (abrir em nova aba)`}
        >
          <CapaPdf n={n} className="h-16 w-12" reserva={<FileText className="m-3 size-6 text-accent-2" />} />
        </a>
      ))}
    </div>
  );
}

function Cartao({
  a,
  ativo,
  onAbrir,
  onAmpliar,
  descricao,
}: {
  a: AudioItem;
  ativo: boolean;
  onAbrir: () => void;
  onAmpliar: (lista: Anexo[], atual: Anexo) => void;
  descricao: (k: string) => string | undefined;
}) {
  return (
    <div onClick={onAbrir} className={clsx("card cursor-pointer p-4 transition", ativo ? "border-accent bg-accent-soft/40" : "hover:border-border-strong")}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
        <IaBadge n={a.llm_relevancia} triagem={a.llm_triagem} />
        <span className="font-medium tabular-nums text-text">
          {data(a.ts_local)} <span className="font-mono text-faint">{hora(a.ts_local)}</span>
        </span>
        <span className="min-w-0 truncate text-muted">
          {nomeConversa(a)} <span className="text-faint">· {nomeConta(a)}</span>
        </span>
        <div className="ml-auto flex flex-wrap gap-1">
          {a.llm_categorias.map((c) => (
            <span key={c} className="chip py-0 text-[0.625rem]" title={descricao(c)}>
              {rotuloChave(c)}
            </span>
          ))}
        </div>
      </div>
      {a.llm_resumo && <div className="mt-2 text-sm font-medium leading-snug">{a.llm_resumo}</div>}
      {!ehAudio(a) && <Miniaturas a={a} onAmpliar={onAmpliar} />}
      {(a.transcricao || a.texto) && (
        <div className="mt-1.5 flex gap-2 text-sm text-muted">
          <Quote className="mt-0.5 size-3.5 shrink-0 text-faint" />
          <span className="line-clamp-3">{a.transcricao || a.texto}</span>
        </div>
      )}
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2" onClick={(e) => e.stopPropagation()}>
        {a.llm_relevancia != null && <BotoesTriagem llm={{ relevancia: a.llm_relevancia, triagem: a.llm_triagem }} id={a.id} compacto />}
        {a.llm_trechos_ok === 0 && (
          <span className="flex items-center gap-1 text-[0.6875rem] text-warn" title="Alguma citação da IA não aparece literalmente no texto do item">
            <TriangleAlert className="size-3" /> citação a conferir
          </span>
        )}
      </div>
    </div>
  );
}

// O que a IA de visão viu e vale conferir mesmo sem a análise de texto ter sugerido.
const maiuscula = (t: string) => t.charAt(0).toUpperCase() + t.slice(1);
const VISTO_NA_IMAGEM = ["arma", "droga", "dinheiro", "comprovante_financeiro", "documento_pessoal", "placa"];

function Lateral({ r, cat, setCat }: { r: LlmResumo; cat: string; setCat: (c: string) => void }) {
  const max = Math.max(1, ...r.categorias.map((c) => c.n_alta));
  const naImagem = useQuery({ queryKey: ["na-imagem"], queryFn: () => api.get<NaImagem>("/audios/na-imagem") });
  const fora = (naImagem.data?.categorias ?? [])
    .filter((c) => VISTO_NA_IMAGEM.includes(c.categoria) && c.fora_da_triagem > 0)
    .sort((a, b) => VISTO_NA_IMAGEM.indexOf(a.categoria) - VISTO_NA_IMAGEM.indexOf(b.categoria));
  return (
    <aside className="hidden w-80 shrink-0 overflow-y-auto border-l border-border xl:block">
      <section className="px-5 py-4">
        <div className="label mb-2.5">Categorias (relevância ≥ 2)</div>
        <div className="space-y-1">
          {r.categorias.map((c) => (
            <button
              key={c.chave}
              onClick={() => setCat(c.chave)}
              className={clsx("block w-full rounded-lg px-2 py-1.5 text-left transition hover:bg-surface-2", cat === c.chave && "bg-accent-soft")}
              title={c.descricao ?? undefined}
            >
              <div className="flex justify-between text-sm">
                <span className="truncate">{rotuloChave(c.chave)}</span>
                <span className="tabular-nums text-muted">{num(c.n_alta)}</span>
              </div>
              <div className="mt-1 h-1 rounded-full bg-surface-3">
                <div className="h-full rounded-full bg-accent" style={{ width: `${(c.n_alta / max) * 100}%` }} />
              </div>
            </button>
          ))}
        </div>
      </section>
      {fora.length > 0 && (
        <section className="border-t border-border px-5 py-4">
          <div className="label mb-1">Na imagem, fora da Triagem</div>
          <p className="mb-2.5 text-xs text-muted">A IA de visão viu, mas a análise de texto ainda não sugeriu (sem análise ou relevância baixa).</p>
          <div className="space-y-0.5">
            {fora.map((c) => (
              <Link
                key={c.categoria}
                to={`/explorar?na_imagem=${c.categoria}&fora_da_triagem=true`}
                className="flex justify-between rounded-lg px-2 py-1.5 text-sm transition hover:bg-surface-2"
                title={`${num(c.n)} itens com ${CATEGORIA_IMAGEM[c.categoria]} na imagem; ${num(c.fora_da_triagem)} fora da Triagem — ver no Explorador`}
              >
                <span>{maiuscula(CATEGORIA_IMAGEM[c.categoria] ?? c.categoria)}</span>
                <span className="tabular-nums text-muted">{num(c.fora_da_triagem)}</span>
              </Link>
            ))}
          </div>
        </section>
      )}
      {r.mencoes.length > 0 && (
        <section className="border-t border-border px-5 py-4">
          <div className="label mb-2.5">Mais citados nos itens relevantes</div>
          <div className="flex flex-wrap gap-1">
            {r.mencoes.slice(0, 30).map((m, i) => (
              <Link
                key={i}
                to={`/explorar?q=${encodeURIComponent(`"${m.valor}"`)}`}
                className="chip text-[0.6875rem] hover:border-accent"
                title={`${TIPO_ENTIDADE[m.tipo] ?? m.tipo} · ${m.n} áudios — buscar no Explorador`}
              >
                {m.valor} <span className="text-faint">{m.n}</span>
              </Link>
            ))}
          </div>
        </section>
      )}
      <section className="border-t border-border px-5 py-4">
        <div className="label mb-2.5">Execuções</div>
        <div className="space-y-2">
          {r.analises.slice(0, 10).map((a) => (
            <div key={a.id} className="rounded-lg bg-surface-2/60 px-3 py-2 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-1 font-medium text-text">
                  {a.remoto && <Globe className="size-3 text-warn" />}#{a.id} · {a.modelo}
                </span>
                <span className={clsx(a.estado === "concluida" ? "text-ok" : a.estado === "executando" ? "text-accent" : "text-warn")}>{a.estado}</span>
              </div>
              <div className="mt-0.5 text-muted">
                {dataHora(a.iniciado_em)} · {num(a.itens)} itens · {num(a.blocos)} blocos
                {a.blocos_cache > 0 && ` (${num(a.blocos_cache)} reaproveitados)`}
              </div>
              <div className="text-faint">
                {num(a.tokens_entrada + a.tokens_saida)} tokens
                {a.custo_usd != null && ` · US$ ${a.custo_usd.toFixed(2)}`}
                {a.blocos_falha > 0 && <span className="text-danger"> · {a.blocos_falha} falhas</span>}
                {a.itens_faltando > 0 && <span className="text-warn"> · {a.itens_faltando} sem resposta</span>}
              </div>
            </div>
          ))}
        </div>
      </section>
    </aside>
  );
}
