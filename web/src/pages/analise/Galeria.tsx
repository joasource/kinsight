import clsx from "clsx";
import { useVirtualizer } from "@tanstack/react-virtual";
import { AudioLines, File, FileText, MessageSquare, Phone, Sparkles } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { urlAnexo, urlMiniatura } from "@/api/client";
import type { Anexo, AudioItem } from "@/api/types";
import { anexosVisiveis, ehAudio, ehPdf, nomeTipo } from "@/components/ItemConversa";
import { RelBadge } from "@/components/ui";
import { QuadradoMarcadores } from "@/components/Marcadores";
import { limitarColunas, vizinho } from "@/lib/analise";
import { dataHora, nomeConversa, num } from "@/lib/format";
import { NaConversa } from "./NaConversa";
import { Conteudo, remetenteDe } from "./Tabela";

// Galeria da página Análise: o mesmo resultado da tabela, na mesma ordem, uma célula quadrada por item (como no
// IPED). A miniatura é a do primeiro arquivo que tem imagem (foto, figurinha, quadro do vídeo ou capa do PDF;
// gerada e guardada pelo servidor em /anexos/{id}/miniatura); os demais itens mostram o ícone do tipo e um trecho.
// Seleção, destaque e marcação são os da tabela. Com a galeria em foco, as setas andam pela grade e Espaço
// seleciona; duplo clique (ou Enter) abre a mídia; clique direito abre o menu do item; Ctrl + roda do mouse muda o
// número de colunas.

const SETAS: Record<string, "esquerda" | "direita" | "acima" | "abaixo"> = {
  ArrowLeft: "esquerda",
  ArrowRight: "direita",
  ArrowUp: "acima",
  ArrowDown: "abaixo",
};

const ICONE: Record<string, typeof File> = { audio: AudioLines, ligacao: Phone, texto: MessageSquare, documento: FileText };

/** Anexo que dá a miniatura do item (null: só ícone). */
export function anexoDaMiniatura(a: AudioItem): Anexo | null {
  const arquivos = anexosVisiveis(a).filter((n) => n.tem_arquivo);
  const midia = (n: Anexo) => n.tipo === "imagem" || n.tipo === "figurinha" || n.tipo === "video" || /^(image|video)\//.test(n.mime ?? "");
  return arquivos.find(midia) ?? arquivos.find(ehPdf) ?? null;
}

function Miniatura({ n }: { n: Anexo }) {
  // Figurinha (webp, às vezes animada): o próprio arquivo, que é pequeno e o navegador anima. Foto que o servidor
  // não reduziu (formato que o ffmpeg não lê): tenta o arquivo original antes de desistir.
  const [fonte, setFonte] = useState<"mini" | "original" | "falhou">(n.tipo === "figurinha" ? "original" : "mini");
  if (fonte === "falhou")
    return (
      <div className="flex size-full items-center justify-center p-1 text-center text-[0.6875rem] leading-tight text-danger">Miniatura não disponível</div>
    );
  return (
    <img
      src={fonte === "mini" ? urlMiniatura(n.id) : urlAnexo(n.id)}
      alt=""
      loading="lazy"
      draggable={false}
      onError={() => setFonte(fonte === "mini" && n.tipo === "imagem" ? "original" : "falhou")}
      className="size-full object-contain"
    />
  );
}

function Celula({ a, termos }: { a: AudioItem; termos: string[] }) {
  const n = anexoDaMiniatura(a);
  if (n) return <Miniatura key={n.id} n={n} />;
  const tipo = a.item_tipo ?? "outro";
  const Icone = ICONE[ehAudio(a) ? "audio" : tipo] ?? File;
  return (
    <div className="flex size-full flex-col items-center justify-center gap-1 overflow-hidden p-2 text-center">
      <Icone className="size-6 shrink-0 text-faint" />
      <div className="line-clamp-4 min-w-0 text-[0.6875rem] [overflow-wrap:anywhere] leading-snug text-muted">
        <Conteudo a={a} termos={termos} />
      </div>
    </div>
  );
}

export function Galeria({
  linhas: itens,
  idxDestacado: idx,
  total,
  colunas,
  destacado,
  marcados,
  termos,
  onFaixa,
  onColunas,
  onClique,
  onAbrir,
  onDestacar,
  onMarcar,
  onMenu,
}: {
  /** O resultado inteiro, com os itens ainda não carregados vazios (esqueleto). */
  linhas: (AudioItem | undefined)[];
  /** Posição do item destacado no resultado (-1: não está ou não se sabe). */
  idxDestacado: number;
  total: number;
  colunas: number;
  destacado: number | null;
  marcados: Set<number>;
  termos: string[];
  /** Pede os itens de ``a`` a ``b`` (posições no resultado) que estão à vista. */
  onFaixa: (a: number, b: number) => void;
  onColunas: (n: number) => void;
  onClique: (e: React.MouseEvent, id: number) => void;
  /** Duplo clique: abre a mídia do item. */
  onAbrir: (id: number) => void;
  onDestacar: (id: number) => void;
  onMarcar: (id: number, shift: boolean) => void;
  /** Clique direito numa célula: abre o menu do item (Shift + clique direito deixa o do navegador). */
  onMenu: (e: React.MouseEvent, a: AudioItem) => void;
}) {
  const caixa = useRef<HTMLDivElement>(null);
  const [largura, setLargura] = useState(0);
  useEffect(() => {
    const el = caixa.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setLargura(el.clientWidth));
    ro.observe(el);
    setLargura(el.clientWidth);
    return () => ro.disconnect();
  }, []);
  const lado = largura > 0 ? Math.floor(largura / colunas) : 160;
  const linhas = Math.ceil(itens.length / colunas);
  const virt = useVirtualizer({ count: linhas, getScrollElement: () => caixa.current, estimateSize: () => lado, overscan: 3 });
  useEffect(() => virt.measure(), [lado, virt]);

  const vlinhas = virt.getVirtualItems();
  const pri = vlinhas[0]?.index ?? 0;
  const ult = vlinhas[vlinhas.length - 1]?.index ?? 0;
  useEffect(() => {
    onFaixa(pri * colunas - colunas * 4, (ult + 5) * colunas);
  }, [pri, ult, colunas, onFaixa]);

  // Item destacado por outra região ou pelo teclado (mesmo longe, ainda não carregado): rola até a linha dele.
  useEffect(() => {
    if (idx >= 0) virt.scrollToIndex(Math.floor(idx / colunas), { align: "auto" });
  }, [idx, colunas, virt]);

  // Ctrl + roda: colunas (ouvinte nativo, para poder impedir o zoom do navegador).
  const colRef = useRef({ colunas, onColunas });
  colRef.current = { colunas, onColunas };
  useEffect(() => {
    const el = caixa.current;
    if (!el) return;
    const h = (e: WheelEvent) => {
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      const { colunas: c, onColunas: f } = colRef.current;
      const n = limitarColunas(c + (e.deltaY > 0 ? 1 : -1));
      if (n !== c) f(n);
    };
    el.addEventListener("wheel", h, { passive: false });
    return () => el.removeEventListener("wheel", h);
  }, []);

  const teclado = (e: React.KeyboardEvent) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const seta = SETAS[e.key];
    if (seta) {
      e.preventDefault();
      const n = vizinho(idx, seta, colunas, itens.length);
      const alvo = n >= 0 && n !== idx ? itens[n] : undefined;
      if (alvo) onDestacar(alvo.id);
    } else if (e.key === " " && destacado != null) {
      e.preventDefault();
      onMarcar(destacado, false);
    }
  };

  return (
    <div
      ref={caixa}
      tabIndex={0}
      onKeyDown={teclado}
      aria-label={`Galeria, ${num(total)} itens`}
      className="absolute inset-0 overflow-y-auto overflow-x-hidden outline-none"
    >
      <div style={{ height: virt.getTotalSize(), position: "relative" }}>
        {vlinhas.map((v) => (
          <div
            key={v.index}
            className="absolute left-0 grid"
            style={{ height: lado, transform: `translateY(${v.start}px)`, gridTemplateColumns: `repeat(${colunas}, ${lado}px)` }}
          >
            {Array.from({ length: Math.max(0, Math.min(colunas, itens.length - v.index * colunas)) }, (_, k) => {
              const pos = v.index * colunas + k;
              const a = itens[pos];
              if (!a) return <div key={`v${pos}`} aria-busy className="animate-pulse border border-border bg-surface-2" />;
              const dest = a.id === destacado;
              const marc = marcados.has(a.id);
              const mais = anexosVisiveis(a).filter((n) => n.tipo !== "link").length - 1;
              return (
                <div
                  key={a.id}
                  role="gridcell"
                  aria-selected={dest}
                  onClick={(e) => onClique(e, a.id)}
                  onDoubleClick={(e) => !e.shiftKey && !e.ctrlKey && !e.metaKey && onAbrir(a.id)}
                  data-item={a.id}
                  onContextMenu={(e) => {
                    if (e.shiftKey) return;
                    e.preventDefault();
                    onMenu(e, a);
                  }}
                  onMouseDown={(e) => e.shiftKey && e.preventDefault()}
                  title={[`Item #${a.id} · ${dataHora(a.ts_local)}`, nomeConversa(a), remetenteDe(a), a.tags.length ? `Marcadores: ${a.tags.join(", ")}` : ""]
                    .filter(Boolean)
                    .join("\n")}
                  className={clsx(
                    "relative flex cursor-default flex-col overflow-hidden border bg-surface-2",
                    dest ? "border-accent bg-accent-soft ring-1 ring-accent" : "border-border hover:border-border-strong",
                    marc && "shadow-[inset_0_3px_0_var(--accent)]",
                  )}
                >
                  <div className="flex shrink-0 items-center gap-1 bg-surface/80 px-1 py-0.5 text-[0.625rem] text-muted">
                    <input
                      type="checkbox"
                      className="size-3 accent-[var(--accent)]"
                      checked={marc}
                      aria-label={`Selecionar item ${a.id}`}
                      onClick={(e) => {
                        e.stopPropagation();
                        onMarcar(a.id, e.shiftKey);
                      }}
                      onChange={() => undefined}
                    />
                    <span className="tabular-nums">{num(pos + 1)}</span>
                    <QuadradoMarcadores nomes={a.tags} tamanho={10} />
                    {a.deleted && <span className="text-danger">apagado</span>}
                    <span className="ml-auto" />
                    <NaConversa a={a} className="shrink-0 rounded text-faint hover:text-accent" />
                    <span className="truncate">{mais > 0 ? `+${mais}` : nomeTipo(a.item_tipo ?? "outro", 1)}</span>
                  </div>
                  <div className="relative min-h-0 flex-1">
                    <Celula a={a} termos={termos} />
                    {(a.relevancia != null || a.llm_relevancia != null) && (
                      <div className="absolute bottom-0.5 right-0.5 flex items-center gap-0.5">
                        {a.llm_relevancia != null && (
                          <span className="flex items-center rounded bg-surface/85 px-0.5" title={a.llm_resumo ?? "Relevância da IA"}>
                            <Sparkles className="size-2.5 text-accent-2" />
                            <RelBadge n={a.llm_relevancia} compacto />
                          </span>
                        )}
                        <RelBadge n={a.relevancia} compacto />
                      </div>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        ))}
      </div>
    </div>
  );
}
