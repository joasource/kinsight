import clsx from "clsx";
import { ArrowDown, ArrowUp, Filter, Sparkles } from "lucide-react";
import { useEffect, useState, type RefObject } from "react";
import type { Virtualizer } from "@tanstack/react-virtual";
import type { AudioItem } from "@/api/types";
import { anexosVisiveis, descricaoLigacao, ehAudio, nomeTipo } from "@/components/ItemConversa";
import { lembrarRotulos } from "@/components/FiltrosAtivos";
import { Destaque, RelBadge } from "@/components/ui";
import { ChipsMarcadores } from "@/components/Marcadores";
import { pontos, temFiltroRosto } from "@/components/FiltroRosto";
import type { Filtros } from "@/lib/filtros";
import { nomeFonte, type FonteCurta } from "@/lib/fontes";
import { dataHora, nomeConta, nomeConversa, num } from "@/lib/format";
import { usePreferencia } from "@/lib/preferencias";
import { NaConversa } from "./NaConversa";
import { filtrandoColuna, filtroDaCelula, Funil, FUNIS } from "./Funil";
import { gravarLarguras, lerLarguras, limitar, montarGrade } from "./larguras";

// Tabela da página Análise: uma linha por item, colunas fixas como no IPED (nº com o total no cabeçalho,
// seleção, data, tipo…). Cabeçalho clicável ordena nas colunas que o servidor sabe ordenar (kinsight.query.ORDENACOES);
// o funil (ou o clique direito no cabeçalho) filtra a coluna por valor, e Ctrl + clique direito numa célula filtra
// pelo valor dela; o clique direito na linha abre o menu do item. Coluna filtrando fica com o cabeçalho vermelho.
// Arrastar a borda direita do cabeçalho muda a largura da coluna (duplo clique volta ao padrão).

export const ALTURA_LINHA = 30;

type Coluna = { id: string; rotulo: string; largura: string; ordem?: string; dica?: string };

const COLUNAS: Coluna[] = [
  { id: "data", rotulo: "data", largura: "8.5rem", ordem: "ts" },
  { id: "tipo", rotulo: "tipo", largura: "6.5rem", ordem: "tipo" },
  { id: "conversa", rotulo: "conversa", largura: "minmax(9rem, 1.2fr)", ordem: "conversa" },
  { id: "remetente", rotulo: "remetente", largura: "minmax(7rem, 0.8fr)" },
  { id: "conteudo", rotulo: "conteúdo", largura: "minmax(14rem, 3fr)" },
  { id: "etiquetas", rotulo: "marcador", largura: "minmax(6rem, 0.7fr)" },
  { id: "ia", rotulo: "IA", largura: "3.5rem", ordem: "llm", dica: "Relevância dada pela IA (0 a 3)" },
  { id: "minha", rotulo: "minha", largura: "3.75rem", ordem: "relevancia", dica: "Relevância dada pelo analista (0 a 3)" },
  { id: "fonte", rotulo: "fonte", largura: "minmax(6rem, 0.6fr)", ordem: "fonte" },
];

/** Só com o filtro por rosto, na frente (como a coluna de semelhança do IPED). */
const COLUNA_ROSTO: Coluna = { id: "rosto", rotulo: "rosto", largura: "4rem", ordem: "similaridade", dica: "Semelhança com o rosto procurado (0 a 100)" };

export function remetenteDe(a: AudioItem): string {
  if (a.de_titular === 1) return `${nomeConta(a)} (titular)`;
  return a.remetente_nome || a.remetente?.split("@")[0] || "—";
}

/** Filtra pela coluna com o valor da célula do item (Ctrl + clique direito, ou Filtrar por no menu). Falso se a
 *  coluna não filtra. O chip do filtro mostra o nome que está na célula (a URL só leva a chave). */
export function filtrarPelaCelula(coluna: string, a: AudioItem, set: (patch: Partial<Filtros>) => void): boolean {
  const patch = filtroDaCelula(coluna, a);
  if (!patch) return false;
  if (patch.conversas) lembrarRotulos("conversas", [{ valor: patch.conversas, rotulo: nomeConversa(a) }]);
  if (patch.remetentes) lembrarRotulos("remetentes", [{ valor: patch.remetentes, rotulo: remetenteDe(a) }]);
  set(patch);
  return true;
}

/** O texto da célula de conteúdo sem formatação, para a dica ao passar o mouse (cortado: há transcrições enormes). */
function dicaConteudo(a: AudioItem): string | undefined {
  const texto = ehAudio(a) ? a.transcricao : a.texto;
  const arquivos = anexosVisiveis(a).filter((n) => n.tipo !== "link" && n.nome);
  return (texto || arquivos.map((n) => n.nome).join(", ")).slice(0, 1000) || undefined;
}

export function Conteudo({ a, termos }: { a: AudioItem; termos: string[] }) {
  if (a.item_tipo === "ligacao") return <i className="text-muted">{descricaoLigacao(a.ligacao)}</i>;
  const texto = ehAudio(a) ? a.transcricao : a.texto;
  if (texto) return <Destaque texto={texto} termos={termos} />;
  if (ehAudio(a)) return <i className="text-faint">sem transcrição</i>;
  const arquivos = anexosVisiveis(a).filter((n) => n.tipo !== "link");
  if (arquivos.length) return <span className="text-muted">{arquivos.map((n) => n.nome || nomeTipo(n.tipo, 1)).join(", ")}</span>;
  return <i className="text-faint">{nomeTipo(a.item_tipo ?? "outro", 1)} sem conteúdo</i>;
}

export function Tabela({
  linhas,
  idxDestacado,
  total,
  virt,
  caixa,
  destacado,
  marcados,
  termos,
  ordem,
  direcao,
  ordenavel,
  comFonte,
  fontes,
  filtros,
  setFiltros,
  onOrdenar,
  onClique,
  onAbrir,
  onMarcar,
  onMarcarTodos,
  onMenu,
}: {
  /** O resultado inteiro, com as linhas ainda não carregadas vazias (esqueleto). */
  linhas: (AudioItem | undefined)[];
  /** Posição do item destacado no resultado (-1: não está ou não se sabe). */
  idxDestacado: number;
  total: number;
  virt: Virtualizer<HTMLDivElement, Element>;
  caixa: RefObject<HTMLDivElement>;
  destacado: number | null;
  marcados: Set<number>;
  termos: string[];
  ordem: string;
  direcao: "asc" | "desc";
  /** Falso na busca por significado (a ordem é a da proximidade). */
  ordenavel: boolean;
  comFonte: boolean;
  fontes: Map<number, FonteCurta>;
  filtros: Filtros;
  setFiltros: (patch: Partial<Filtros>) => void;
  onOrdenar: (ordem: string) => void;
  onClique: (e: React.MouseEvent, id: number) => void;
  /** Duplo clique: abre a mídia do item. */
  onAbrir: (id: number) => void;
  onMarcar: (id: number, shift: boolean) => void;
  onMarcarTodos: () => void;
  /** Clique direito numa linha: abre o menu do item. */
  onMenu: (e: React.MouseEvent, a: AudioItem) => void;
}) {
  const comRosto = temFiltroRosto(filtros);
  const base = comFonte ? COLUNAS : COLUNAS.filter((c) => c.id !== "fonte");
  const colunas = comRosto ? [COLUNA_ROSTO, ...base] : base;
  const [salvas, salvar] = usePreferencia("analise.tabela.larguras");
  // Durante o arrasto a largura fica só aqui; a preferência é gravada ao soltar (não uma vez por pixel).
  const [arrasto, setArrasto] = useState<{ id: string; x: number; inicial: number; atual: number } | null>(null);
  const larguras = lerLarguras(salvas);
  const { grade, larguraMinima } = montarGrade(["4.25rem", "1.75rem"], colunas, arrasto ? { ...larguras, [arrasto.id]: arrasto.atual } : larguras);
  const soltar = () => {
    // Clique sem arrastar não fixa a largura.
    if (arrasto && arrasto.atual !== arrasto.inicial) salvar(gravarLarguras({ ...larguras, [arrasto.id]: arrasto.atual }));
    setArrasto(null);
  };
  const voltarLargura = (id: string) => {
    const resto = { ...larguras };
    delete resto[id];
    salvar(gravarLarguras(resto));
  };
  const vitens = virt.getVirtualItems();
  const carregados = linhas.filter((i): i is AudioItem => !!i);
  const todos = carregados.length > 0 && carregados.every((i) => marcados.has(i.id));
  const [funil, setFunil] = useState<{ coluna: Coluna; ancora: DOMRect } | null>(null);
  const abrirFunil = (c: Coluna, el: HTMLElement) => setFunil((f) => (f?.coluna.id === c.id ? null : { coluna: c, ancora: el.getBoundingClientRect() }));
  // Clique direito: o menu do item; Ctrl + clique direito numa célula filtra pelo valor dela (a coluna vem da
  // posição na grade); Shift + clique direito deixa o menu do navegador (copiar um trecho selecionado).
  const cliqueDireito = (e: React.MouseEvent, a: AudioItem) => {
    if (e.shiftKey) return;
    e.preventDefault();
    if (!e.ctrlKey && !e.metaKey) return onMenu(e, a);
    const col = (e.target as HTMLElement).closest("[data-col]")?.getAttribute("data-col");
    if (col) filtrarPelaCelula(col, a, setFiltros);
  };

  // Item destacado pelo teclado ou por outra região (mesmo longe, ainda não carregado): rola a tabela até ele.
  const idx = idxDestacado;
  useEffect(() => {
    if (idx >= 0) virt.scrollToIndex(idx, { align: "auto" });
  }, [idx, virt]);

  return (
    <div ref={caixa} className="absolute inset-0 overflow-auto">
      <div style={{ minWidth: larguraMinima }}>
        <div className="sticky top-0 z-10 grid border-b border-border-strong bg-surface-2 text-xs text-muted" style={{ gridTemplateColumns: grade }} role="row">
          <div className="border-r border-border px-2 py-1.5 text-right font-semibold text-text tabular-nums" title="Itens no resultado">
            {num(total)}
          </div>
          <div className="flex items-center justify-center border-r border-border">
            <input
              type="checkbox"
              className="accent-[var(--accent)]"
              checked={todos}
              onChange={onMarcarTodos}
              title="Selecionar os itens já carregados (Ctrl+A seleciona todos do filtro)"
              aria-label="Selecionar todos"
            />
          </div>
          {colunas.map((c) => {
            const ativa = ordenavel && c.ordem === ordem;
            const def = FUNIS[c.id];
            const filtrando = def && filtrandoColuna(def, filtros);
            return (
              <div
                key={c.id}
                role="columnheader"
                onContextMenu={(e) => {
                  if (!def) return;
                  e.preventDefault();
                  abrirFunil(c, e.currentTarget);
                }}
                className={clsx(
                  "relative flex min-w-0 items-center border-r border-border",
                  filtrando ? "bg-danger text-white" : ativa && "bg-accent-soft text-text",
                )}
              >
                <button
                  disabled={!c.ordem || !ordenavel}
                  onClick={() => c.ordem && onOrdenar(c.ordem)}
                  title={c.dica ?? (c.ordem && ordenavel ? `Ordenar por ${c.rotulo}` : undefined)}
                  className={clsx(
                    "flex min-w-0 flex-1 items-center gap-1 py-1.5 pl-2 text-left",
                    !filtrando && c.ordem && ordenavel && "hover:text-text",
                    "disabled:cursor-default",
                  )}
                >
                  <span className="truncate">{c.rotulo}</span>
                  {ativa && (direcao === "asc" ? <ArrowUp className="size-3 shrink-0" /> : <ArrowDown className="size-3 shrink-0" />)}
                </button>
                {def && (
                  <button
                    type="button"
                    data-funil
                    onClick={(e) => abrirFunil(c, e.currentTarget.parentElement!)}
                    title={`Filtrar por ${c.rotulo} (ou clique direito no cabeçalho; Ctrl + clique direito numa célula filtra pelo valor dela)`}
                    aria-label={`Filtrar a coluna ${c.rotulo}`}
                    aria-pressed={!!filtrando}
                    className={clsx("shrink-0 px-1.5 py-1.5", filtrando ? "text-white" : "text-faint hover:text-accent")}
                  >
                    <Filter className={clsx("size-3", filtrando && "fill-current")} />
                  </button>
                )}
                <div
                  role="separator"
                  aria-orientation="vertical"
                  aria-label={`Largura da coluna ${c.rotulo}`}
                  title="Arraste para mudar a largura (duplo clique volta ao padrão)"
                  className={clsx("absolute inset-y-0 right-0 z-10 w-1.5 cursor-col-resize touch-none hover:bg-accent", arrasto?.id === c.id && "bg-accent")}
                  onPointerDown={(e) => {
                    if (e.button !== 0) return;
                    e.preventDefault();
                    e.currentTarget.setPointerCapture?.(e.pointerId);
                    const inicial = limitar(e.currentTarget.parentElement!.getBoundingClientRect().width);
                    setArrasto({ id: c.id, x: e.clientX, inicial, atual: inicial });
                  }}
                  onPointerMove={(e) => {
                    const x = e.clientX;
                    setArrasto((d) => (d?.id === c.id ? { ...d, atual: limitar(d.inicial + x - d.x) } : d));
                  }}
                  onPointerUp={soltar}
                  onPointerCancel={() => setArrasto(null)}
                  onDoubleClick={() => voltarLargura(c.id)}
                  onContextMenu={(e) => e.stopPropagation()}
                />
              </div>
            );
          })}
        </div>
        <div style={{ height: virt.getTotalSize(), position: "relative" }}>
          {vitens.map((v) => {
            const a = linhas[v.index];
            if (!a)
              return (
                <div
                  key={`v${v.index}`}
                  role="row"
                  aria-busy
                  className="absolute left-0 right-0 grid items-center border-b border-border/50"
                  style={{ height: ALTURA_LINHA, transform: `translateY(${v.start}px)`, gridTemplateColumns: grade }}
                >
                  <div className="truncate px-2 text-right text-xs text-faint tabular-nums">{num(v.index + 1)}</div>
                  <div />
                  {colunas.map((c) => (
                    <div key={c.id} className="px-2">
                      <div className="h-2.5 animate-pulse rounded bg-surface-2" style={{ width: c.id === "conteudo" ? "70%" : "55%" }} />
                    </div>
                  ))}
                </div>
              );
            const dest = a.id === destacado;
            const marc = marcados.has(a.id);
            const fonte = nomeFonte(fontes.get(a.fonte_id), a.fonte_id);
            return (
              <div
                key={a.id}
                role="row"
                aria-selected={dest}
                onClick={(e) => onClique(e, a.id)}
                onDoubleClick={(e) => !e.shiftKey && !e.ctrlKey && !e.metaKey && onAbrir(a.id)}
                data-item={a.id}
                onContextMenu={(e) => cliqueDireito(e, a)}
                onMouseDown={(e) => e.shiftKey && e.preventDefault()}
                className={clsx(
                  "absolute left-0 right-0 grid cursor-default items-center border-b border-border/50 text-[0.8125rem]",
                  dest ? "bg-accent-soft" : "hover:bg-surface-2/70",
                  marc && "shadow-[inset_3px_0_0_var(--accent)]",
                )}
                style={{ height: ALTURA_LINHA, transform: `translateY(${v.start}px)`, gridTemplateColumns: grade }}
              >
                <div className="truncate px-2 text-right text-xs text-faint tabular-nums">{num(v.index + 1)}</div>
                <div className="flex justify-center">
                  <input
                    type="checkbox"
                    className="accent-[var(--accent)]"
                    checked={marc}
                    aria-label={`Selecionar item ${a.id}`}
                    onClick={(e) => {
                      e.stopPropagation();
                      onMarcar(a.id, e.shiftKey);
                    }}
                    onChange={() => undefined}
                  />
                </div>
                {comRosto && (
                  <div data-col="rosto" className="px-2 text-right tabular-nums">
                    {a.semelhanca_rosto != null ? pontos(a.semelhanca_rosto) : "—"}
                  </div>
                )}
                <div data-col="data" className="truncate px-2 tabular-nums">
                  {dataHora(a.ts_local)}
                </div>
                <div data-col="tipo" className="truncate px-2 text-muted" title={nomeTipo(a.item_tipo ?? "outro", 1)}>
                  {nomeTipo(a.item_tipo ?? "outro", 1)}
                </div>
                <div data-col="conversa" className="flex min-w-0 items-center gap-1 px-2" title={nomeConversa(a)}>
                  <span className="min-w-0 flex-1 truncate">{nomeConversa(a)}</span>
                  <NaConversa a={a} />
                </div>
                <div data-col="remetente" className="truncate px-2" title={[remetenteDe(a), a.remetente].filter(Boolean).join("\n")}>
                  {remetenteDe(a)}
                </div>
                <div className="truncate px-2" title={dicaConteudo(a)}>
                  {a.deleted && <span className="chip mr-1 border-danger/40 py-0 text-[0.625rem] text-danger">apagado</span>}
                  <Conteudo a={a} termos={termos} />
                </div>
                <div data-col="etiquetas" className="flex min-w-0 gap-1 overflow-hidden px-2">
                  <ChipsMarcadores nomes={a.tags} />
                </div>
                <div data-col="ia" className="flex items-center gap-1 px-2" title={a.llm_resumo ?? undefined}>
                  {a.llm_relevancia != null && (
                    <>
                      <Sparkles className="size-3 text-accent-2" />
                      <RelBadge n={a.llm_relevancia} compacto />
                    </>
                  )}
                </div>
                <div data-col="minha" className="px-2">
                  <RelBadge n={a.relevancia} compacto />
                </div>
                {comFonte && (
                  <div data-col="fonte" className="truncate px-2 text-xs text-muted" title={fonte}>
                    {fonte}
                    {a.tambem_fontes.length > 0 && <span className="text-accent-2"> +{a.tambem_fontes.length}</span>}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>
      {funil && (
        <Funil
          key={funil.coluna.id}
          def={FUNIS[funil.coluna.id]}
          titulo={funil.coluna.rotulo}
          ancora={funil.ancora}
          filtros={filtros}
          fontes={fontes}
          set={setFiltros}
          onFechar={() => setFunil(null)}
        />
      )}
    </div>
  );
}
