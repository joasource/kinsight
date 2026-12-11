import { useVirtualizer } from "@tanstack/react-virtual";
import clsx from "clsx";
import { ArrowDown, ArrowUp, Search, Share2 } from "lucide-react";
import { useEffect, useRef } from "react";
import { Link } from "react-router-dom";
import type { ArquivoAcervo } from "@/api/types";
import { MenuMarcadores } from "@/components/AcoesLote";
import { ChipsMarcadores } from "@/components/Marcadores";
import { RelBadge } from "@/components/ui";
import { dataCurta, dicaUtc, num, tamanho } from "@/lib/format";
import { useMarcadores } from "@/lib/marcadores";
import { useToqueLongo } from "@/lib/toque";
import { SeloOrigem } from "@/pages/emails/Lista";
import { IconeArquivo } from "./icone";
import type { Linha } from "./useArquivos";

// As colunas seguem a largura da LISTA (container query), não a da janela: com o painel do arquivo ou uma janela estreita a lista
// tem ~400 px, e o nome precisa de espaço. Estreita: caixa, ícone, nome e data; a partir de 36 rem entra o tamanho; de 48 rem, o tipo
// (o ícone já diz o tipo). ``TAMANHO`` e ``TIPO`` acompanham essas mesmas quebras.
const COLUNAS =
  "grid-cols-[1.25rem_1.75rem_minmax(0,1fr)_7rem] @xl:grid-cols-[1.25rem_1.75rem_minmax(0,1fr)_6rem_7rem] @3xl:grid-cols-[1.25rem_1.75rem_minmax(0,1fr)_5rem_6rem_7rem]";
const TAMANHO = "hidden @xl:block";
const TIPO = "hidden @3xl:block";

/** Cabeçalho do PC: clicar na coluna ordena; clicar de novo inverte. */
export function Cabecalho({ ordem, onOrdem, busca }: { ordem: string; onOrdem: (o: string) => void; busca: boolean }) {
  const campo = ordem.replace(/^-/, "");
  const col = (chave: string, rotulo: string, cls = "") => (
    <button
      className={clsx("flex items-center gap-1 px-1 text-left hover:text-text", cls)}
      onClick={() => onOrdem(campo === chave && !ordem.startsWith("-") ? `-${chave}` : chave)}
      aria-label={`Ordenar por ${rotulo}`}
    >
      {rotulo}
      {campo === chave && (ordem.startsWith("-") ? <ArrowDown className="size-3" /> : <ArrowUp className="size-3" />)}
    </button>
  );
  return (
    <div className={clsx("grid items-center gap-2 border-b border-border px-3 py-1.5 text-xs font-medium text-muted", COLUNAS)} role="row">
      <span />
      <span />
      {col("nome", busca ? "Nome (e pasta)" : "Nome")}
      {col("tipo", "Tipo", "@max-3xl:hidden")}
      {col("tamanho", "Tamanho", "justify-end @max-xl:hidden")}
      {col("data", "Data", "justify-end")}
    </div>
  );
}

function Pasta({ l, onAbrir }: { l: Extract<Linha, { tipo: "pasta" }>; onAbrir: () => void }) {
  return (
    <div
      role="option"
      aria-selected={false}
      data-pasta={l.caminho}
      onClick={onAbrir}
      className={clsx("grid h-full cursor-pointer items-center gap-2 border-b border-border/50 px-3 text-sm hover:bg-surface-3", COLUNAS)}
    >
      <span />
      <IconeArquivo tipo="pasta" />
      <span className="min-w-0 truncate font-medium" title={l.nome}>
        {l.nome}
      </span>
      <span className={clsx("text-xs text-faint", TIPO)}>pasta</span>
      <span className={clsx("text-right font-mono text-xs text-faint", TAMANHO)}>{tamanho(l.tamanho)}</span>
      <span className="text-right font-mono text-xs text-faint">{num(l.n)} itens</span>
    </div>
  );
}

function ArquivoPC({
  a,
  ativa,
  marcada,
  onClique,
  onMarcar,
  onTirar,
  podeEditar,
  busca,
}: {
  a: ArquivoAcervo;
  ativa: boolean;
  marcada: boolean;
  onClique: (e: React.MouseEvent) => void;
  onMarcar: () => void;
  onTirar?: (ids: number[], nome: string) => void;
  podeEditar: boolean;
  busca: boolean;
}) {
  const m = useMarcadores();
  const cor = a.marcadores.length ? m.cor(a.marcadores[0]) : undefined;
  return (
    <div
      role="option"
      aria-selected={ativa}
      data-arquivo={a.id}
      data-marcada={marcada}
      onClick={onClique}
      className={clsx(
        "group grid h-full cursor-pointer items-center gap-2 border-b border-border/50 px-3 text-sm transition",
        COLUNAS,
        marcada ? "bg-accent/15" : ativa ? "bg-accent-soft" : "bg-surface-2 hover:bg-surface-3",
      )}
    >
      <input
        type="checkbox"
        className="size-4 cursor-pointer accent-[var(--color-accent)]"
        checked={marcada}
        disabled={!podeEditar}
        onClick={(e) => e.stopPropagation()}
        onChange={(e) => {
          onMarcar();
          e.currentTarget.blur(); // foco num campo desligaria as teclas dos marcadores
        }}
        aria-label={`Selecionar ${a.nome}`}
      />
      <IconeArquivo tipo={a.tipo} />
      <span className="flex min-w-0 items-center gap-2">
        {/* o que passar da largura da coluna é cortado aqui: selos e chips nunca cobrem a coluna do lado */}
        <span className="flex min-w-0 flex-1 items-center gap-2 overflow-hidden whitespace-nowrap">
          <span className="min-w-[3rem] truncate" title={a.nome}>
            {a.nome}
            {busca && <span className="text-xs text-faint"> · {a.caminho || "(raiz)"}</span>}
          </span>
          {a.apagado && <SeloOrigem tom="perigo">apagado</SeloOrigem>}
          {a.compartilhado && (
            <SeloOrigem titulo="Compartilhado com pessoas ou por link (Drive do Google)">
              <Share2 className="mr-0.5 inline size-3" />
              compartilhado
            </SeloOrigem>
          )}
          <RelBadge n={a.relevancia ?? a.relevancia_ia} compacto />
          <ChipsMarcadores nomes={a.marcadores} onTirar={onTirar ? (n) => onTirar([a.id], n) : undefined} />
        </span>
        {podeEditar && (
          <span className="hidden shrink-0 group-hover:inline-flex group-focus-within:inline-flex" onClick={(e) => e.stopPropagation()}>
            <MenuMarcadores ids={[a.id]} compacto cor={cor} />
          </span>
        )}
        <Link
          className="btn btn-ghost hidden shrink-0 p-1 group-hover:inline-flex"
          to={`/analise?audio=${a.id}`}
          title="Abrir na Análise"
          aria-label="Abrir na Análise"
          onClick={(e) => e.stopPropagation()}
        >
          <Search className="size-3.5" />
        </Link>
      </span>
      <span className={clsx("truncate text-xs text-faint", TIPO)}>{a.ext ? a.ext.toUpperCase() : a.tipo}</span>
      <span className={clsx("text-right font-mono text-xs tabular-nums text-muted", TAMANHO)}>{tamanho(a.tamanho)}</span>
      <span className="text-right font-mono text-xs tabular-nums text-muted" title={dicaUtc(a.ts_utc)}>
        {a.ts_utc ? dataCurta(a.ts_utc) : "—"}
      </span>
    </div>
  );
}

function ArquivoCelular({
  a,
  ativa,
  marcada,
  onClique,
  onSegurar,
  busca,
}: {
  a: ArquivoAcervo;
  ativa: boolean;
  marcada: boolean;
  onClique: (e: React.MouseEvent) => void;
  onSegurar?: () => void;
  busca: boolean;
}) {
  const toque = useToqueLongo(() => onSegurar?.());
  return (
    <div
      {...(onSegurar ? toque : {})}
      role="option"
      aria-selected={ativa}
      data-arquivo={a.id}
      data-marcada={marcada}
      onClick={onClique}
      className={clsx(
        "flex h-full cursor-pointer items-center gap-3 border-b border-border/50 px-3 text-left",
        marcada ? "bg-accent/15" : ativa ? "bg-accent-soft" : "hover:bg-surface-3",
      )}
    >
      <IconeArquivo tipo={a.tipo} className="size-6 shrink-0 text-muted" />
      <div className="min-w-0 flex-1">
        <div className="truncate text-sm font-medium">{a.nome}</div>
        <div className="flex items-center gap-1 overflow-hidden whitespace-nowrap text-xs text-faint">
          <span>
            {tamanho(a.tamanho)} · {a.ts_utc ? dataCurta(a.ts_utc) : "sem data"}
            {busca ? ` · ${a.caminho || "(raiz)"}` : ""}
          </span>
          {a.apagado && <SeloOrigem tom="perigo">apagado</SeloOrigem>}
          {a.compartilhado && <SeloOrigem>compartilhado</SeloOrigem>}
          <RelBadge n={a.relevancia ?? a.relevancia_ia} compacto />
          <ChipsMarcadores nomes={a.marcadores} />
        </div>
      </div>
    </div>
  );
}

function PastaCelular({ l, onAbrir }: { l: Extract<Linha, { tipo: "pasta" }>; onAbrir: () => void }) {
  return (
    <div
      role="option"
      aria-selected={false}
      data-pasta={l.caminho}
      onClick={onAbrir}
      className="flex h-full cursor-pointer items-center gap-3 border-b border-border/50 px-3 hover:bg-surface-3"
    >
      <IconeArquivo tipo="pasta" className="size-6 shrink-0 text-accent" />
      <div className="min-w-0 flex-1">
        <div className="truncate text-sm font-medium">{l.nome}</div>
        <div className="text-xs text-faint">{num(l.n)} itens</div>
      </div>
    </div>
  );
}

/** Lista virtual: pastas primeiro, depois os arquivos da página; o servidor entrega em páginas e a próxima vem perto do fim. */
export default function Lista({
  linhas,
  arquivos,
  total,
  aberto,
  marcados,
  pc,
  podeEditar,
  busca,
  onFim,
  onAbrirPasta,
  onClique,
  onMarcar,
  onTirar,
  onSegurar,
  onTecla,
}: {
  linhas: Linha[];
  arquivos: Map<number, ArquivoAcervo>;
  total: number;
  aberto: number | null;
  marcados: ReadonlySet<number>;
  pc: boolean;
  podeEditar: boolean;
  busca: boolean;
  onFim: () => void;
  onAbrirPasta: (caminho: string) => void;
  onClique: (a: ArquivoAcervo, e: React.MouseEvent) => void;
  onMarcar: (a: ArquivoAcervo) => void;
  onTirar?: (ids: number[], nome: string) => void;
  onSegurar?: (a: ArquivoAcervo) => void;
  onTecla: (e: React.KeyboardEvent) => void;
}) {
  const altura = pc ? 40 : 60;
  const caixa = useRef<HTMLDivElement>(null);
  const virt = useVirtualizer({ count: linhas.length, getScrollElement: () => caixa.current, estimateSize: () => altura, overscan: 10 });
  useEffect(() => virt.measure(), [altura, virt]);
  const ultimo = virt.getVirtualItems().at(-1)?.index ?? -1;
  const carregados = arquivos.size;
  useEffect(() => {
    if (linhas.length && ultimo >= linhas.length - 15 && carregados < total) onFim();
  }, [ultimo, linhas.length, carregados, total, onFim]);
  return (
    <div
      ref={caixa}
      className="min-h-0 flex-1 overflow-y-auto outline-none [overflow-anchor:none]"
      role="listbox"
      aria-label="Arquivos"
      tabIndex={0}
      onKeyDown={onTecla}
    >
      <div style={{ height: virt.getTotalSize(), position: "relative" }}>
        {virt.getVirtualItems().map((v) => {
          const l = linhas[v.index];
          const a = l.tipo === "arquivo" ? arquivos.get(l.id) : undefined;
          return (
            <div
              key={l.tipo === "pasta" ? `p:${l.caminho}` : l.id}
              className="focus-within:z-20 hover:z-20"
              style={{ position: "absolute", top: 0, left: 0, width: "100%", height: altura, transform: `translateY(${v.start}px)` }}
            >
              {l.tipo === "pasta" ? (
                pc ? (
                  <Pasta l={l} onAbrir={() => onAbrirPasta(l.caminho)} />
                ) : (
                  <PastaCelular l={l} onAbrir={() => onAbrirPasta(l.caminho)} />
                )
              ) : a ? (
                pc ? (
                  <ArquivoPC
                    a={a}
                    ativa={a.id === aberto}
                    marcada={marcados.has(a.id)}
                    onClique={(e) => onClique(a, e)}
                    onMarcar={() => onMarcar(a)}
                    onTirar={onTirar}
                    podeEditar={podeEditar}
                    busca={busca}
                  />
                ) : (
                  <ArquivoCelular
                    a={a}
                    ativa={a.id === aberto}
                    marcada={marcados.has(a.id)}
                    onClique={(e) => onClique(a, e)}
                    onSegurar={onSegurar ? () => onSegurar(a) : undefined}
                    busca={busca}
                  />
                )
              ) : null}
            </div>
          );
        })}
      </div>
    </div>
  );
}
