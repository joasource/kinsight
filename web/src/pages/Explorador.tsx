import { AcoesLote } from "@/components/AcoesLote";
import { AdminAudiosLote } from "@/components/AdminAcoes";
import clsx from "clsx";
import { useInfiniteQuery, useMutation, useQuery } from "@tanstack/react-query";
import { useVirtualizer } from "@tanstack/react-virtual";
import { ArrowDown, ArrowUp, CircleCheck, FileSpreadsheet, FileText, Link2, ListChecks, Play, Sparkles, Tags } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api, ApiError, urlAnexo, urlImagemAnexo, urlExport } from "@/api/client";
import type { Anexo, AudioDetalhe, AudioItem, BuscaAcerto, IdsItens, PaginaItens, Tarefa } from "@/api/types";
import AudioDrawer from "@/components/AudioDrawer";
import BuscarPorPalavras from "@/components/BuscarPorPalavras";
import { ROTULO_EXTRACAO } from "@/components/TextoMidia";
import { Ampliada, anexosVisiveis, CapaPdf, descricaoLigacao, ehAudio, ehPdf, ItemDrawer, nomeTipo, Selos } from "@/components/ItemConversa";
import FilterBar from "@/components/FilterBar";
import { useIrParaItem } from "@/components/IrParaItem";
import { VazioDaLista } from "@/components/VazioDaLista";
import { BotaoColunas, ORDENS_EXPLORADOR as ORDENS, useColunasExplorador } from "@/components/Colunas";
import { Cabecalho, useMeta } from "@/components/Layout";
import { Carregando, Destaque, Erro, RelBadge, StatusBadge, useToast, Vazio } from "@/components/ui";
import { GerenciadorMarcadores } from "@/components/GerenciadorMarcadores";
import { ProcessarLote } from "@/components/Processar";
import { alvoDoMenu, MenuItem, type MenuAlvo } from "./analise/MenuItem";
import { ChipsMarcadores, useAplicarMarcadores } from "@/components/Marcadores";
import { emCampo, teclaOcupada, useAtalhos } from "@/lib/atalhos";
import { useAuth } from "@/lib/auth";
import { useCaso } from "@/lib/caso";
import { useFiltros, useLembrarFiltros } from "@/lib/filtros";
import { pontos, temFiltroRosto } from "@/components/FiltroRosto";
import { nomeFonte, useFontes } from "@/lib/fontes";
import { IaBadge } from "@/lib/llm";
import { alvoDasAcoes, useMarcadores } from "@/lib/marcadores";
import { lerPreferencias } from "@/lib/preferencias";
import { data, dur, hora, nomeConta, nomeConversa, num, termosBusca, rotuloTipoConversa } from "@/lib/format";
import { ehItemDeAcervo } from "@/lib/acervos";

const PAGINA = 200;

/** Na busca por significado: o trecho da transcrição mais próximo do que foi pesquisado. */
function TrechoBusca({ texto, busca, termos }: { texto: string; busca: BuscaAcerto; termos: string[] }) {
  const { inicio, fim } = busca;
  if (inicio == null || fim == null || (inicio === 0 && fim >= texto.trimEnd().length)) {
    return <Destaque texto={texto} termos={termos} />;
  }
  return (
    <span title="Trecho mais próximo do que foi pesquisado">
      {inicio > 0 && <span className="text-faint">… </span>}
      <Destaque texto={texto.slice(inicio, fim)} termos={termos} />
      {fim < texto.length && <span className="text-faint"> …</span>}
    </span>
  );
}

function SemIndice() {
  const nav = useNavigate();
  const toast = useToast();
  const criar = useMutation({
    mutationFn: () => api.post<Tarefa>("/tarefas", { operacao: "indexar_busca", parametros: {} }),
    onSuccess: (t) => nav(`/tarefas/${t.id}`),
    onError: (e) => toast(e instanceof Error ? e.message : "Não foi possível criar a tarefa."),
  });
  return (
    <Vazio titulo="A busca por significado ainda não foi preparada neste caso">
      É preciso calcular uma vez os vetores de significado das transcrições, com o modelo local (roda em segundo plano e pode ser feito junto com a análise por
      IA).
      <div className="mt-3">
        <button className="btn btn-primary" disabled={criar.isPending} onClick={() => criar.mutate()}>
          <Sparkles className="size-4" /> Preparar agora
        </button>
      </div>
    </Vazio>
  );
}
/** Prévia de um item que não é áudio: miniatura das imagens, vídeos e PDFs, ligação ou texto. */
function PreviaItem({ a, termos, onAmpliar }: { a: AudioItem; termos: string[]; onAmpliar: (n: Anexo) => void }) {
  const arquivos = anexosVisiveis(a).filter((n) => n.tipo !== "link" && n.tipo !== "outro");
  const imagens = arquivos.filter((n) => (n.tipo === "imagem" || n.tipo === "figurinha") && n.tem_arquivo);
  // Quadro inicial do próprio vídeo (como no cartão da Triagem); clicar na linha abre o item com o player.
  const videos = arquivos.filter((n) => n.tipo === "video" && n.tem_arquivo).slice(0, Math.max(0, 3 - imagens.length));
  const pdfs = arquivos.filter(ehPdf).slice(0, Math.max(0, 3 - imagens.length - videos.length));
  const extraido = arquivos.flatMap((n) => n.extracoes ?? []).find((e) => e.status === "ok" && e.texto);
  return (
    <div className="flex min-w-0 gap-2">
      {imagens.slice(0, 3).map((n) => (
        <button
          key={n.id}
          onClick={(e) => {
            e.stopPropagation();
            onAmpliar(n);
          }}
          className="shrink-0 overflow-hidden rounded border border-border"
        >
          <img src={urlImagemAnexo(n)} alt="" loading="lazy" className="size-10 object-cover" />
        </button>
      ))}
      {videos.map((n) => (
        <div key={n.id} className="relative size-10 shrink-0 overflow-hidden rounded border border-border bg-black" title={n.nome ?? "vídeo"}>
          <video src={urlAnexo(n.id)} preload="metadata" muted className="size-full object-cover" />
          <Play className="absolute inset-0 m-auto size-4 text-white/90" />
        </div>
      ))}
      {pdfs.map((n) => (
        <a
          key={n.id}
          href={urlAnexo(n.id)}
          target="_blank"
          rel="noopener noreferrer"
          onClick={(e) => e.stopPropagation()}
          className="shrink-0 overflow-hidden rounded border border-border"
          title={`${n.nome ?? "PDF"} (abrir em nova aba)`}
        >
          <CapaPdf n={n} className="h-10 w-8" reserva={<FileText className="m-2 size-6 text-accent-2" />} />
        </a>
      ))}
      <div className="line-clamp-2 min-w-0 text-sm leading-snug">
        {a.item_tipo === "ligacao" ? (
          <i className="text-muted">{descricaoLigacao(a.ligacao)}</i>
        ) : a.texto && a.busca ? (
          <TrechoBusca texto={a.texto} busca={a.busca} termos={a.busca.por_palavras ? termos : []} />
        ) : a.texto ? (
          <Destaque texto={a.texto} termos={termos} />
        ) : extraido?.texto ? (
          <span title={ROTULO_EXTRACAO[extraido.tipo]}>
            <span className="text-faint">{ROTULO_EXTRACAO[extraido.tipo]}: </span>
            <Destaque texto={extraido.texto} termos={termos} />
          </span>
        ) : arquivos.length ? (
          <span className="text-muted">{arquivos.map((n) => n.nome || nomeTipo(n.tipo, 1)).join(", ")}</span>
        ) : (
          <i className="text-faint">{nomeTipo(a.item_tipo ?? "outro", 1)} sem conteúdo</i>
        )}
      </div>
    </div>
  );
}

export default function Explorador() {
  const { filtros, set, limpar } = useFiltros();
  const { caso: casoAberto } = useCaso();
  useLembrarFiltros("itens", casoAberto?.slug, filtros, set);
  const [sp, setSp] = useSearchParams();
  // Sem ordem no endereço, vale a que a pessoa escolheu para abrir (botão Colunas).
  const cols = useColunasExplorador();
  const selosNoFim = cols.lugar("selos") === cols.colunas.length - 1;
  const ordem = (sp.get("ordem") as keyof typeof ORDENS) || cols.ordenacao.campo;
  const direcao = (sp.get("dir") as "asc" | "desc" | null) ?? cols.ordenacao.dir;
  const sel = sp.get("audio") ? Number(sp.get("audio")) : null;
  const [marcados, setMarcados] = useState<Set<number>>(new Set());
  const { podeEditar } = useAuth();
  const toast = useToast();
  const { data: meta } = useMeta();
  const variosTipos = Object.keys(meta?.tipos_item ?? {}).filter((k) => k !== "midia_ausente").length > 1;
  const [ampliar, setAmpliar] = useState<{ lista: Anexo[]; atual: Anexo } | null>(null);

  const setParam = useCallback(
    (k: string, v: string | null) =>
      setSp(
        (p) => {
          const n = new URLSearchParams(p);
          if (v == null) n.delete(k);
          else n.set(k, v);
          return n;
        },
        { replace: true },
      ),
    [setSp],
  );

  const q = useInfiniteQuery({
    queryKey: ["audios", filtros, ordem, direcao],
    queryFn: ({ pageParam }) => api.get<PaginaItens>("/audios", { ...filtros, ordem, direcao, offset: pageParam, limit: PAGINA }),
    initialPageParam: 0,
    getNextPageParam: (ult, todas) => {
      const carregados = todas.reduce((s, p) => s + p.itens.length, 0);
      return carregados < ult.total ? carregados : undefined;
    },
  });

  const itens = useMemo(() => q.data?.pages.flatMap((p) => p.itens) ?? [], [q.data]);
  const total = q.data?.pages[0]?.total ?? 0;
  const termos = useMemo(() => termosBusca(filtros.q), [filtros.q]);
  const porSignificado = !!filtros.q?.trim() && !!filtros.modo && filtros.modo !== "exata";

  // Só filtro de verdade limpa a seleção: abrir um item (?audio=) também troca o endereço e não pode desmarcar nada.
  const chaveFiltros = JSON.stringify(filtros);
  useEffect(() => setMarcados(new Set()), [chaveFiltros]);

  const box = useRef<HTMLDivElement>(null);
  const virt = useVirtualizer({ count: itens.length, getScrollElement: () => box.current, estimateSize: () => 74, overscan: 12 });
  const vitens = virt.getVirtualItems();

  useEffect(() => {
    const ult = vitens[vitens.length - 1];
    if (ult && ult.index >= itens.length - 30 && q.hasNextPage && !q.isFetchingNextPage) q.fetchNextPage();
  }, [vitens, itens.length, q]);

  const idx = sel != null ? itens.findIndex((i) => i.id === sel) : -1;
  // Item aberto pelo número (fora da lista ou do filtro): o tipo vem do próprio item, para a gaveta certa.
  const avulso = useQuery({
    queryKey: ["audio", sel],
    queryFn: () => api.get<AudioDetalhe>(`/audios/${sel}`),
    enabled: sel != null && idx < 0 && !q.isLoading,
  });
  const selItem = idx >= 0 ? itens[idx] : avulso.data;
  const irParaItem = useIrParaItem((id) => setParam("audio", String(id)));
  const mover = (d: number) => {
    const n = itens[idx + d];
    if (n) {
      setParam("audio", String(n.id));
      virt.scrollToIndex(idx + d, { align: "auto" });
    }
  };

  // Todos os itens do filtro, inclusive os que a rolagem ainda não carregou.
  const todos = useMutation({
    mutationFn: () => api.get<IdsItens>("/audios/ids", { ...filtros }),
    onSuccess: (r) => setMarcados(new Set(r.ids)),
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });

  // Como no gerenciador de arquivos: Ctrl+clique marca/desmarca um, Shift+clique marca do último clicado até este
  // (somando ao que já estava marcado), clique simples só abre o item e não mexe na seleção.
  const ancora = useRef<number | null>(null);
  const alternarMarca = (id: number, shift: boolean) => {
    const a = ancora.current != null ? itens.findIndex((i) => i.id === ancora.current) : -1;
    const b = itens.findIndex((i) => i.id === id);
    setMarcados((m) => {
      const n = new Set(m);
      if (shift && a >= 0 && b >= 0) for (let k = Math.min(a, b); k <= Math.max(a, b); k++) n.add(itens[k].id);
      else if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
    if (!shift || a < 0) ancora.current = id;
  };
  const cliqueLinha = (e: React.MouseEvent, id: number) => {
    if (e.shiftKey || e.ctrlKey || e.metaKey) {
      // Seleção pelo teclado: o navegador não pode pintar texto nem abrir o link em outra aba.
      window.getSelection()?.removeAllRanges();
      alternarMarca(id, e.shiftKey);
      return;
    }
    ancora.current = id;
    setParam("audio", String(id));
  };

  useAtalhos("global", {
    "explorador.selecionar-todos": (e) => {
      if (emCampo(e.target) || !itens.length) return false;
      if (podeEditar && !porSignificado) todos.mutate();
      else setMarcados(new Set(itens.map((i) => i.id)));
    },
  });

  // Teclas dos marcadores (0 a 9, escolhidas no gerenciador), como na Análise: põem o marcador nos selecionados, ou no
  // destacado se não houver seleção; Alt ou Shift + a tecla tira. A tecla que um atalho já usa fica com o atalho.
  const marcadores = useMarcadores();
  const { aplicar: aplicarMarcadores } = useAplicarMarcadores();
  const [gerenciador, setGerenciador] = useState(false);
  // Menu de contexto do item, o mesmo da Análise: vale para os selecionados se o clicado está entre eles; senão, só para ele.
  const navegar = useNavigate();
  const { porId: fontePorId, varias: variasFontes } = useFontes();
  const [menu, setMenu] = useState<MenuAlvo | null>(null);
  const [processar, setProcessar] = useState<number[] | null>(null);
  const abrirMenu = (e: React.MouseEvent, a: AudioItem) => {
    e.preventDefault();
    ancora.current = a.id;
    setMenu({ x: e.clientX, y: e.clientY, item: a, ids: alvoDoMenu(marcados, a.id) });
  };
  const urlDoItem = (id: number) => {
    const p = new URLSearchParams(sp);
    p.set("audio", String(id));
    return `/explorar?${p.toString()}`;
  };
  const refTeclas = useRef({ marcadores, marcados, sel, podeEditar, aplicarMarcadores, toast });
  refTeclas.current = { marcadores, marcados, sel, podeEditar, aplicarMarcadores, toast };
  useEffect(() => {
    const aoTeclar = (e: KeyboardEvent) => {
      const d = /^(?:Digit|Numpad)(\d)$/.exec(e.code)?.[1];
      if (!d || e.ctrlKey || e.metaKey || e.defaultPrevented || e.repeat || emCampo(e.target) || document.querySelector(".k-modal, .k-popup")) return;
      if (e.code.startsWith("Numpad") && !/^\d$/.test(e.key)) return; // teclado numérico sem Num Lock: são as setas
      const tirar = e.altKey || e.shiftKey;
      const v = lerPreferencias();
      if ((!tirar && !v["atalhos.simples"]) || teclaOcupada(d, v)) return;
      const r = refTeclas.current;
      const m = r.marcadores.porTecla.get(d);
      if (!m || !r.podeEditar) return;
      e.preventDefault();
      const ids = alvoDasAcoes(r.marcados, r.sel);
      if (!ids.length) r.toast(`Destaque ou selecione itens para ${tirar ? "tirar" : "pôr"} “${m.nome}”.`, "erro");
      else r.aplicarMarcadores(ids, [m.nome], tirar);
    };
    window.addEventListener("keydown", aoTeclar);
    return () => window.removeEventListener("keydown", aoTeclar);
  }, []);

  const exportParams = { ...filtros } as Record<string, string>;

  return (
    <div className="flex h-full">
      <div className="flex min-w-0 flex-1 flex-col">
        <Cabecalho
          titulo="Explorador"
          sub={
            variosTipos
              ? "Todos os itens (áudios, mensagens, mídias, ligações) com busca, filtros combináveis e revisão."
              : "Todos os áudios com busca textual, filtros combináveis e revisão."
          }
        >
          <a className="btn" href={urlExport("csv", exportParams)}>
            <FileText className="size-4" /> CSV
          </a>
          <a className="btn" href={urlExport("xlsx", exportParams)}>
            <FileSpreadsheet className="size-4" /> Excel
          </a>
        </Cabecalho>
        <FilterBar filtros={filtros} set={set} limpar={limpar} irParaItem={irParaItem} modoInicial />
        <div className="k-exp-barra flex items-center gap-3 border-b border-border px-6 py-2 text-sm">
          <span className="text-muted">
            <b className="text-text tabular-nums">{num(total)}</b> {variosTipos ? "itens" : "áudios"}
          </span>
          <AdminAudiosLote marcados={[...marcados]} filtros={filtros} total={total} semFiltro={porSignificado} onFeito={() => setMarcados(new Set())} />
          {podeEditar && !porSignificado && total > 0 && marcados.size < total && (
            <button
              className="k-so-pc btn btn-ghost px-2 py-1 text-xs"
              disabled={todos.isPending}
              onClick={() => todos.mutate()}
              title="Marca todos os itens do filtro atual, inclusive os que ainda não apareceram na lista"
            >
              <ListChecks className="size-3.5" /> Selecionar todos ({num(total)})
            </button>
          )}
          {podeEditar && (
            <button className="btn btn-ghost px-2 py-1 text-xs" onClick={() => setGerenciador(true)} title="Criar, editar e aplicar marcadores">
              <Tags className="size-3.5" /> Marcadores
            </button>
          )}
          {marcados.size > 0 && podeEditar ? (
            <AcoesLote ids={[...marcados]} onLimpar={() => setMarcados(new Set())} />
          ) : (
            <span className="k-so-pc text-xs text-faint">
              Clique para abrir · Ctrl+clique seleciona · Shift+clique seleciona intervalo · Ctrl+A seleciona todos
            </span>
          )}
          {porSignificado ? (
            <span className="ml-auto text-xs text-faint" title="A busca por significado mostra os resultados mais próximos, do mais parecido para o menos">
              Ordenados pela proximidade com a busca
            </span>
          ) : (
            <div className="ml-auto flex items-center gap-1.5">
              <span className="text-xs text-faint">Ordenar</span>
              <select className="input py-1 text-xs" value={ordem} onChange={(e) => setParam("ordem", e.target.value)}>
                {temFiltroRosto(filtros) && <option value="similaridade">Semelhança do rosto</option>}
                {Object.entries(ORDENS).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
              <button className="btn px-2 py-1" onClick={() => setParam("dir", direcao === "asc" ? "desc" : "asc")} title="Inverter ordem">
                {direcao === "asc" ? <ArrowUp className="size-3.5" /> : <ArrowDown className="size-3.5" />}
              </button>
            </div>
          )}
          <BotaoColunas />
        </div>

        <div ref={box} className="min-h-0 flex-1 overflow-y-auto">
          {q.error instanceof ApiError && q.error.status === 409 ? (
            <>
              <SemIndice />
              <BuscarPorPalavras erro={q.error} filtros={filtros} set={set} />
            </>
          ) : q.error ? (
            <div className="p-6">
              <Erro erro={q.error} />
              <BuscarPorPalavras erro={q.error} filtros={filtros} set={set} />
            </div>
          ) : q.isLoading ? (
            <Carregando />
          ) : itens.length === 0 ? (
            <VazioDaLista titulo={variosTipos ? "Nenhum item encontrado" : "Nenhum áudio encontrado"} filtros={filtros} set={set} />
          ) : (
            <div style={{ height: virt.getTotalSize(), position: "relative" }}>
              {vitens.map((v) => {
                const a = itens[v.index];
                const ativo = a.id === sel;
                return (
                  <div
                    key={a.id}
                    data-index={v.index}
                    ref={virt.measureElement}
                    onClick={(e) => cliqueLinha(e, a.id)}
                    onContextMenu={(e) => abrirMenu(e, a)}
                    onMouseDown={(e) => e.shiftKey && e.preventDefault()}
                    className={clsx(
                      "k-exp-linha absolute left-0 right-0 flex cursor-pointer gap-3 border-b border-border/60 px-6 py-2.5 transition",
                      ativo ? "bg-accent-soft" : "hover:bg-surface-2/60",
                    )}
                    style={{ transform: `translateY(${v.start}px)` }}
                  >
                    <input
                      type="checkbox"
                      className="k-exp-marca mt-1 accent-[var(--accent)]"
                      style={{ order: -1 }}
                      checked={marcados.has(a.id)}
                      onClick={(e) => {
                        e.stopPropagation();
                        alternarMarca(a.id, e.shiftKey);
                      }}
                      onChange={() => undefined}
                    />
                    {!cols.oculta("data") && (
                      <div className="k-exp-data w-24 shrink-0" style={{ order: cols.lugar("data") }}>
                        <div className="text-sm font-medium tabular-nums">{data(a.ts_local)}</div>
                        <div className="font-mono text-xs text-faint">{hora(a.ts_local)}</div>
                      </div>
                    )}
                    {!cols.oculta("conversa") && (
                      <div className="k-exp-conv w-48 shrink-0 min-w-0" style={{ order: cols.lugar("conversa") }}>
                        <div className="truncate text-sm font-medium">{nomeConversa(a)}</div>
                        <div className="truncate text-xs text-faint">
                          {rotuloTipoConversa(a.conversa_tipo, a.app)} · {nomeConta(a)}
                        </div>
                      </div>
                    )}
                    <div className="k-exp-texto min-w-0 flex-1" style={{ order: cols.lugar("conteudo") }}>
                      {!ehAudio(a) ? (
                        <PreviaItem
                          a={a}
                          termos={termos}
                          onAmpliar={(n) =>
                            setAmpliar({ lista: anexosVisiveis(a).filter((x) => (x.tipo === "imagem" || x.tipo === "figurinha") && x.tem_arquivo), atual: n })
                          }
                        />
                      ) : (
                        <div className="line-clamp-2 text-sm leading-snug">
                          {!a.transcricao ? (
                            <i className="text-faint">sem transcrição</i>
                          ) : a.busca ? (
                            <TrechoBusca texto={a.transcricao} busca={a.busca} termos={a.busca.por_palavras ? termos : []} />
                          ) : (
                            <Destaque texto={a.transcricao} termos={termos} />
                          )}
                        </div>
                      )}
                      {a.llm_resumo && !cols.oculta("resumo") && (
                        <div className="mt-0.5 line-clamp-1 text-xs text-accent-2" title="Resumo da IA">
                          {a.llm_resumo}
                        </div>
                      )}
                      {(a.tags.length > 0 || a.nota) && !cols.oculta("etiquetas") && (
                        <div className="mt-1 flex flex-wrap gap-1">
                          <ChipsMarcadores nomes={a.tags} />
                          {a.nota && <span className="truncate text-xs italic text-faint">“{a.nota}”</span>}
                        </div>
                      )}
                    </div>
                    {!cols.oculta("selos") && (
                      <div
                        className={clsx("k-exp-selos flex w-44 shrink-0 flex-wrap content-start gap-1", selosNoFim ? "justify-end" : "justify-start")}
                        style={{ order: cols.lugar("selos") }}
                      >
                        {a.semelhanca_rosto != null && (
                          <span className="chip border-accent/40 text-accent" title="Semelhança com o rosto procurado (0 a 100)">
                            rosto {pontos(a.semelhanca_rosto)}
                          </span>
                        )}
                        {a.busca?.similaridade != null && (
                          <span className="chip border-accent/40 text-accent" title="Semelhança de sentido com a busca (0 a 100)">
                            <Sparkles className="size-2.5" /> {Math.round(a.busca.similaridade * 100)}
                          </span>
                        )}
                        {ehAudio(a) ? (
                          <span className="chip">
                            <Play className="size-2.5" /> {dur(a.duracao)}
                          </span>
                        ) : (
                          <span className="chip">{nomeTipo(a.item_tipo ?? "outro", 1)}</span>
                        )}
                        {!ehAudio(a) && <Selos a={a} />}
                        <IaBadge n={a.llm_relevancia} triagem={a.llm_triagem} />
                        <RelBadge n={a.relevancia} />
                        {a.verificado && <CircleCheck className="size-4 text-ok" />}
                        {ehAudio(a) && <StatusBadge s={a.status_transcricao} />}
                        {ehAudio(a) && a.n_ocorrencias > 1 && (
                          <span className="chip text-accent-2" title="Mesmo conteúdo em outros locais">
                            <Link2 className="size-3" />
                            {a.n_ocorrencias}
                          </span>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
          {q.isFetchingNextPage && <Carregando texto="Carregando mais…" />}
        </div>
      </div>
      {sel != null && selItem && !ehAudio(selItem) && (
        <ItemDrawer
          key={sel}
          id={sel}
          comLinkConversa
          remetente={(a) => (a.de_titular === 1 ? `${nomeConta(a)} (titular)` : a.remetente ? a.remetente_nome || a.remetente.split("@")[0] : null)}
          onClose={() => setParam("audio", null)}
          onPrev={idx > 0 ? () => mover(-1) : undefined}
          onNext={idx < itens.length - 1 ? () => mover(1) : undefined}
        />
      )}
      {menu && (
        <MenuItem
          alvo={menu}
          itens={itens}
          marcados={marcados}
          podeEditar={podeEditar}
          comFonte={variasFontes}
          nomeFonte={(id) => nomeFonte(fontePorId.get(id), id)}
          set={set}
          urlExplorador={urlDoItem}
          urlConversa={(a) => (a.conversa_id != null && !ehItemDeAcervo(a.app) ? `/conversas/${a.conversa_id}?audio=${a.id}` : null)}
          onAbrir={(id) => setParam("audio", String(id))}
          onSelecionar={(id) => alternarMarca(id, false)}
          onSelecionarTodos={() => (podeEditar && !porSignificado ? todos.mutate() : setMarcados(new Set(itens.map((i) => i.id))))}
          onLimparSelecao={() => setMarcados(new Set())}
          onGerenciar={() => setGerenciador(true)}
          onProcessar={setProcessar}
          onVer={(aba, id) => navegar(`/analise?audio=${id}&rel=${aba}`)}
          onIr={navegar}
          onFechar={() => setMenu(null)}
        />
      )}
      {processar && <ProcessarLote ids={processar} onClose={() => setProcessar(null)} />}
      {gerenciador && <GerenciadorMarcadores selecionados={[...marcados]} destacado={sel} onClose={() => setGerenciador(false)} />}
      {ampliar && (
        <Ampliada lista={ampliar.lista} atual={ampliar.atual} onTrocar={(n) => setAmpliar({ ...ampliar, atual: n })} onClose={() => setAmpliar(null)} />
      )}
      {sel != null && (idx >= 0 ? ehAudio(itens[idx]) : avulso.isError || (!!selItem && ehAudio(selItem))) && (
        <AudioDrawer
          id={sel}
          termos={termos}
          onClose={() => setParam("audio", null)}
          onSelect={(id) => setParam("audio", String(id))}
          onPrev={idx > 0 ? () => mover(-1) : undefined}
          onNext={idx >= 0 && idx < itens.length - 1 ? () => mover(1) : undefined}
        />
      )}
    </div>
  );
}
