import { useVirtualizer } from "@tanstack/react-virtual";
import clsx from "clsx";
import { Film, Image as ImagemIcone, Landmark, MapPin, Play } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { urlMiniatura } from "@/api/client";
import type { FotoAcervo } from "@/api/types";
import { QuadradoMarcadores } from "@/components/Marcadores";
import { RelBadge } from "@/components/ui";
import { num } from "@/lib/format";
import { useToqueLongo } from "@/lib/toque";
import { maiuscula } from "@/components/ItemConversa";
import { mesExtenso } from "@/pages/calendario/dias";

type Mes = { mes: string | null; n: number };
type Linha = { tipo: "mes"; mes: string | null; n: number | null } | { tipo: "fotos"; mes: string | null; fotos: FotoAcervo[] };

const CABECALHO = 34;
// só a inicial em maiúscula ("Setembro de 2025"): o `capitalize` do CSS poria "De" também
export const rotuloDoMes = (m: string | null) => (m ? maiuscula(mesExtenso(m)) : "Sem data");

/** Agrupa as fotos já carregadas por mês (na ordem em que vieram) e quebra cada mês em linhas de ``colunas`` células. */
export function montarLinhas(fotos: FotoAcervo[], meses: Mes[], colunas: number): Linha[] {
  const total = new Map(meses.map((m) => [m.mes, m.n]));
  const linhas: Linha[] = [];
  let atual: FotoAcervo[] = [];
  let mes: string | null | undefined;
  const fechar = () => {
    for (let i = 0; i < atual.length; i += colunas) linhas.push({ tipo: "fotos", mes: mes ?? null, fotos: atual.slice(i, i + colunas) });
    atual = [];
  };
  for (const f of fotos) {
    if (mes === undefined || f.mes !== mes) {
      fechar();
      mes = f.mes;
      linhas.push({ tipo: "mes", mes: f.mes, n: total.get(f.mes) ?? null });
    }
    atual.push(f);
  }
  fechar();
  return linhas;
}

function Miniatura({ f }: { f: FotoAcervo }) {
  const [falhou, setFalhou] = useState(false);
  if (f.anexo_id == null || falhou)
    return (
      <div className="flex size-full flex-col items-center justify-center gap-1 p-1 text-center text-[0.6875rem] leading-tight text-faint">
        {f.tipo === "video" ? <Film className="size-6" /> : <ImagemIcone className="size-6" />}
        {f.anexo_id == null ? "sem arquivo no caso" : "miniatura indisponível"}
      </div>
    );
  return <img src={urlMiniatura(f.anexo_id)} alt="" loading="lazy" draggable={false} onError={() => setFalhou(true)} className="size-full object-cover" />;
}

function Celula({
  f,
  lado,
  ativa,
  marcada,
  compacta,
  podeEditar,
  onClique,
  onMarcar,
  onSegurar,
}: {
  f: FotoAcervo;
  lado: number;
  ativa: boolean;
  marcada: boolean;
  compacta: boolean;
  podeEditar: boolean;
  onClique: (e: React.MouseEvent) => void;
  onMarcar: () => void;
  onSegurar?: () => void;
}) {
  const toque = useToqueLongo(() => onSegurar?.());
  const dica = [`Item #${f.id} · ${f.nome}`, f.conta, f.marcadores.length ? `Marcadores: ${f.marcadores.join(", ")}` : ""].filter(Boolean).join("\n");
  return (
    <div
      {...(onSegurar ? toque : {})}
      role="gridcell"
      aria-selected={ativa}
      aria-label={`Foto ${f.nome}`}
      data-foto={f.id}
      data-marcada={marcada}
      title={dica}
      onClick={onClique}
      style={{ width: lado, height: lado }}
      className={clsx(
        "group relative cursor-pointer overflow-hidden border bg-surface-2",
        ativa ? "border-accent ring-1 ring-accent" : "border-border hover:border-border-strong",
        marcada && "shadow-[inset_0_3px_0_var(--accent)]",
      )}
    >
      <Miniatura f={f} />
      <div className="pointer-events-none absolute left-0 top-0 flex items-center gap-1 p-0.5">
        {f.apagado && <span className="rounded bg-danger/90 px-1 text-[0.625rem] text-white">apagada</span>}
        <QuadradoMarcadores nomes={f.marcadores} tamanho={10} />
      </div>
      <div className="pointer-events-none absolute bottom-0 left-0 flex items-center gap-1 bg-black/55 px-1 text-[0.625rem] text-white">
        {f.tipo === "video" && !f.live && <Play className="size-3" aria-label="Vídeo" />}
        {f.live && <span title="Live Photo">Live</span>}
        {f.gps && <MapPin className="size-3" aria-label="Com GPS gravado no arquivo" />}
        {f.lugar_reconhecido && <Landmark className="size-3 opacity-80" aria-label="Lugar reconhecido pelo Google na imagem (palpite, não é GPS)" />}
      </div>
      {(f.relevancia != null || f.relevancia_ia != null) && (
        <div className="pointer-events-none absolute bottom-0.5 right-0.5">
          <RelBadge n={f.relevancia ?? f.relevancia_ia} compacto />
        </div>
      )}
      {podeEditar && !compacta && (
        <input
          type="checkbox"
          className={clsx(
            "absolute right-1 top-1 size-4 cursor-pointer accent-[var(--color-accent)]",
            !marcada && "opacity-0 group-hover:opacity-100 focus:opacity-100",
          )}
          checked={marcada}
          onClick={(e) => e.stopPropagation()}
          onChange={(e) => {
            onMarcar();
            e.currentTarget.blur(); // foco num campo desligaria as teclas dos marcadores
          }}
          aria-label={`Selecionar ${f.nome}`}
        />
      )}
    </div>
  );
}

/** Galeria virtual por mês: cabeçalho de cada mês, miniaturas quadradas e o mês corrente fixo no topo ao rolar. */
export default function Grade({
  fotos,
  meses,
  total,
  aberta,
  marcadas,
  pc,
  podeEditar,
  onFim,
  onClique,
  onMarcar,
  onSegurar,
  onTecla,
}: {
  fotos: FotoAcervo[];
  meses: Mes[];
  total: number;
  aberta: number | null;
  marcadas: ReadonlySet<number>;
  pc: boolean;
  podeEditar: boolean;
  onFim: () => void;
  onClique: (f: FotoAcervo, e: React.MouseEvent) => void;
  onMarcar: (f: FotoAcervo) => void;
  onSegurar?: (f: FotoAcervo) => void;
  onTecla: (e: React.KeyboardEvent) => void;
}) {
  const caixa = useRef<HTMLDivElement>(null);
  const [largura, setLargura] = useState(0);
  useEffect(() => {
    const el = caixa.current;
    if (!el) return;
    setLargura(el.clientWidth);
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => setLargura(el.clientWidth));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  // PC: células de ~150 px; celular: grade compacta de ~110 px (quatro por linha em 500 px)
  const alvo = pc ? 150 : 110;
  const colunas = Math.max(2, Math.round((largura || 1000) / alvo));
  const lado = largura > 0 ? Math.floor(largura / colunas) : alvo;
  const linhas = useMemo(() => montarLinhas(fotos, meses, colunas), [fotos, meses, colunas]);
  const virt = useVirtualizer({
    count: linhas.length,
    getScrollElement: () => caixa.current,
    estimateSize: (i) => (linhas[i].tipo === "mes" ? CABECALHO : lado),
    overscan: 4,
  });
  useEffect(() => virt.measure(), [lado, linhas, virt]);
  const visiveis = virt.getVirtualItems();
  const ultimo = visiveis.at(-1)?.index ?? -1;
  useEffect(() => {
    if (linhas.length && ultimo >= linhas.length - 6 && fotos.length < total) onFim();
  }, [ultimo, linhas.length, fotos.length, total, onFim]);
  const primeira = visiveis[0] ? linhas[visiveis[0].index] : undefined;
  const mesFixo = primeira && primeira.tipo === "fotos" ? primeira.mes : undefined;

  return (
    <div className="relative min-h-0 flex-1">
      {mesFixo !== undefined && (
        <div
          className="pointer-events-none absolute left-0 top-0 z-10 border-b border-r border-border bg-surface-2/95 px-3 py-1 text-xs font-semibold text-muted"
          data-testid="mes-fixo"
        >
          {rotuloDoMes(mesFixo)}
        </div>
      )}
      <div
        ref={caixa}
        className="absolute inset-0 overflow-y-auto overflow-x-hidden outline-none [overflow-anchor:none]"
        role="grid"
        aria-label={`Fotos, ${num(total)}`}
        tabIndex={0}
        onKeyDown={onTecla}
      >
        <div style={{ height: virt.getTotalSize(), position: "relative" }}>
          {visiveis.map((v) => {
            const l = linhas[v.index];
            return (
              <div key={v.key} role="row" className="absolute left-0 w-full" style={{ height: v.size, transform: `translateY(${v.start}px)` }}>
                {l.tipo === "mes" ? (
                  <h3 className="flex h-full items-center border-b border-border bg-surface-2 px-3 text-xs font-semibold text-muted" data-mes={l.mes ?? ""}>
                    {rotuloDoMes(l.mes)}
                    {l.n != null && <span className="ml-2 font-normal text-faint">{num(l.n)}</span>}
                  </h3>
                ) : (
                  <div className="flex">
                    {l.fotos.map((f) => (
                      <Celula
                        key={f.id}
                        f={f}
                        lado={lado}
                        ativa={f.id === aberta}
                        marcada={marcadas.has(f.id)}
                        compacta={!pc}
                        podeEditar={podeEditar}
                        onClique={(e) => onClique(f, e)}
                        onMarcar={() => onMarcar(f)}
                        onSegurar={onSegurar ? () => onSegurar(f) : undefined}
                      />
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
