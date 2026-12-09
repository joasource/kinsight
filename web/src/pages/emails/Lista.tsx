import { useVirtualizer } from "@tanstack/react-virtual";
import clsx from "clsx";
import { Mail, Paperclip, Search } from "lucide-react";
import { useEffect, useRef } from "react";
import { useToqueLongo } from "@/lib/toque";
import { Link } from "react-router-dom";
import type { FioEmail } from "@/api/types";
import { MenuMarcadores } from "@/components/AcoesLote";
import { ChipsMarcadores } from "@/components/Marcadores";
import { RelBadge } from "@/components/ui";
import { data, dataCurta, dicaUtc } from "@/lib/format";
import { useMarcadores } from "@/lib/marcadores";

const ALTURA_CELULAR = 84;
const ALTURA_PC = 40;

/** Selos de origem (cinza, com contorno: é o que a origem informa) — nunca se misturam com os marcadores do analista. */
export function SeloOrigem({ children, titulo, tom }: { children: React.ReactNode; titulo?: string; tom?: "perigo" | "aviso" }) {
  return (
    <span
      className={clsx(
        "chip border",
        tom === "perigo" ? "border-red-500/50 text-red-500" : tom === "aviso" ? "border-amber-500/50 text-amber-500" : "border-border-strong text-muted",
      )}
      title={titulo}
    >
      {children}
    </span>
  );
}

function LinhaCelular({
  f,
  ativa,
  marcada,
  onClique,
  onTirar,
  onSegurar,
}: {
  f: FioEmail;
  ativa: boolean;
  marcada: boolean;
  onClique: (e: React.MouseEvent) => void;
  onTirar?: (ids: number[], nome: string) => void;
  /** Toque longo na linha (celular): liga a seleção. */
  onSegurar?: () => void;
}) {
  const toque = useToqueLongo(() => onSegurar?.());
  return (
    <div
      {...(onSegurar ? toque : {})}
      role="option"
      aria-selected={ativa}
      data-fio={f.fio}
      data-marcada={marcada}
      onClick={onClique}
      className={clsx(
        "flex h-full cursor-pointer flex-col justify-center gap-0.5 border-b border-border/50 px-3 text-left transition",
        marcada ? "bg-accent/15" : ativa ? "bg-accent-soft" : "hover:bg-surface-3",
      )}
    >
      <div className="flex items-baseline gap-2">
        <span className={clsx("min-w-0 flex-1 truncate text-sm", f.nao_lido ? "font-semibold" : "font-medium")}>{f.correspondentes.join(", ")}</span>
        {f.mensagens > 1 && <span className="font-mono text-xs text-faint">{f.mensagens}</span>}
        {f.tem_anexo && <Paperclip className="size-3.5 shrink-0 text-faint" aria-label="Tem anexo" />}
        <span className="shrink-0 font-mono text-xs tabular-nums text-faint" title={dicaUtc(f.ts_utc)}>
          {data(f.ts_utc)}
        </span>
      </div>
      <div className={clsx("truncate text-sm", f.nao_lido ? "font-semibold" : "font-medium text-muted")}>{f.assunto || "(sem assunto)"}</div>
      <div className="truncate text-xs text-faint">{f.trecho}</div>
      <div className="flex items-center gap-1 overflow-hidden whitespace-nowrap">
        {f.apagado && <SeloOrigem tom="perigo">apagado</SeloOrigem>}
        {f.spam && <SeloOrigem tom="aviso">Spam</SeloOrigem>}
        {f.nao_lido && <SeloOrigem titulo="A origem informa que o e-mail não foi aberto">não aberto</SeloOrigem>}
        {f.so_cabecalho && <SeloOrigem titulo="A origem só entregou o cabeçalho: não há corpo">só cabeçalho</SeloOrigem>}
        {f.por_assunto && <SeloOrigem titulo="Fio montado pelo assunto e pelos participantes, não pelos cabeçalhos">fio pelo assunto</SeloOrigem>}
        {f.rotulos.slice(0, 2).map((r) => (
          <SeloOrigem key={r}>{r}</SeloOrigem>
        ))}
        <RelBadge n={f.relevancia ?? f.relevancia_ia} compacto />
        <ChipsMarcadores nomes={f.marcadores} onTirar={onTirar ? (n) => onTirar(f.ids, n) : undefined} />
      </div>
    </div>
  );
}

/** Linha de uma só linha do PC (estilo Gmail): caixa, marcador, remetente, [chips] assunto - trecho, clipe e data. */
function LinhaPC({
  f,
  ativa,
  marcada,
  onClique,
  onMarcar,
  onAbrir,
  onTirar,
  podeEditar,
}: {
  f: FioEmail;
  ativa: boolean;
  marcada: boolean;
  onClique: (e: React.MouseEvent) => void;
  onMarcar: () => void;
  onAbrir: () => void;
  onTirar?: (ids: number[], nome: string) => void;
  podeEditar: boolean;
}) {
  const m = useMarcadores();
  const cor = f.marcadores.length ? m.cor(f.marcadores[0]) : undefined;
  const origem = [...(f.pastas.length === 1 && f.pastas[0] !== "entrada" ? [f.pastas[0]] : []), ...f.rotulos.slice(0, 2)];
  return (
    <div
      role="option"
      aria-selected={ativa}
      data-fio={f.fio}
      data-marcada={marcada}
      data-nao-lido={f.nao_lido}
      onClick={onClique}
      className={clsx(
        "group flex h-full cursor-pointer items-center gap-2 border-b border-border/50 px-3 text-left text-sm transition",
        marcada ? "bg-accent/15" : ativa ? "bg-accent-soft" : f.nao_lido ? "bg-surface hover:bg-surface-3" : "bg-surface-2 hover:bg-surface-3",
        f.nao_lido ? "font-semibold" : "text-muted",
      )}
    >
      <input
        type="checkbox"
        className="size-4 shrink-0 cursor-pointer accent-[var(--color-accent)]"
        checked={marcada}
        disabled={!podeEditar}
        onClick={(e) => e.stopPropagation()}
        onChange={(e) => {
          onMarcar();
          e.currentTarget.blur(); // foco num campo desligaria as teclas 1 a 0 dos marcadores
        }}
        aria-label={`Selecionar o fio ${f.assunto || "(sem assunto)"}`}
      />
      {podeEditar ? (
        <span onClick={(e) => e.stopPropagation()}>
          <MenuMarcadores ids={f.ids_recente} compacto cor={cor} dica="Marcadores da mensagem mais recente do fio" />
        </span>
      ) : (
        <span className="size-6 shrink-0" />
      )}
      <span className="flex w-48 shrink-0 items-baseline gap-1">
        <span className="truncate">{f.correspondentes.join(", ")}</span>
        {f.mensagens > 1 && <span className="font-mono text-xs font-normal text-faint">{f.mensagens}</span>}
      </span>
      {f.apagado && <SeloOrigem tom="perigo">apagado</SeloOrigem>}
      {f.spam && <SeloOrigem tom="aviso">Spam</SeloOrigem>}
      {f.so_cabecalho && <SeloOrigem titulo="A origem só entregou o cabeçalho: não há corpo">só cabeçalho</SeloOrigem>}
      {f.por_assunto && <SeloOrigem titulo="Fio montado pelo assunto e pelos participantes, não pelos cabeçalhos">fio pelo assunto</SeloOrigem>}
      {origem.map((r) => (
        <SeloOrigem key={r}>{r}</SeloOrigem>
      ))}
      <RelBadge n={f.relevancia ?? f.relevancia_ia} compacto />
      <ChipsMarcadores nomes={f.marcadores} onTirar={onTirar ? (n) => onTirar(f.ids, n) : undefined} />
      <span className="min-w-0 flex-1 truncate">
        <span className={f.nao_lido ? "font-semibold" : undefined}>{f.assunto || "(sem assunto)"}</span>
        {f.trecho && <span className="font-normal text-faint"> - {f.trecho}</span>}
      </span>
      {f.tem_anexo && <Paperclip className="size-3.5 shrink-0 text-faint" aria-label="Tem anexo" />}
      <span className="relative flex h-7 w-28 shrink-0 items-center justify-end">
        <span className="font-mono text-xs tabular-nums group-hover:hidden group-focus-within:hidden" title={dicaUtc(f.ts_utc)}>
          {dataCurta(f.ts_utc)}
        </span>
        <span className="hidden items-center gap-0.5 group-hover:flex group-focus-within:flex" onClick={(e) => e.stopPropagation()}>
          <Link
            className="btn btn-ghost p-1"
            to={`/analise?audio=${f.ids_recente[0]}`}
            title="Abre a mensagem mais recente na Análise"
            aria-label="Abrir na Análise"
          >
            <Search className="size-3.5" />
          </Link>
          <button className="btn btn-ghost p-1" onClick={onAbrir} title="Abrir o fio" aria-label="Abrir o fio">
            <Mail className="size-3.5" />
          </button>
        </span>
      </span>
    </div>
  );
}

/** Lista virtual dos fios; o servidor entrega por páginas e a próxima vem ao chegar perto do fim. */
export default function Lista({
  itens,
  total,
  aberto,
  marcados,
  onClique,
  onFim,
  onTirar,
  onTecla,
  pc = false,
  podeEditar = false,
  onMarcar,
  onAbrir,
  onSegurar,
}: {
  itens: FioEmail[];
  total: number;
  aberto: string | null;
  marcados: ReadonlySet<string>;
  onClique: (f: FioEmail, e: React.MouseEvent) => void;
  onFim: () => void;
  onTirar?: (ids: number[], nome: string) => void;
  onTecla: (e: React.KeyboardEvent) => void;
  /** PC: linhas de uma linha só (estilo Gmail). Celular: as de 3 linhas, como sempre foram. */
  pc?: boolean;
  podeEditar?: boolean;
  onMarcar?: (f: FioEmail) => void;
  onAbrir?: (f: FioEmail) => void;
  onSegurar?: (f: FioEmail) => void;
}) {
  const ALTURA = pc ? ALTURA_PC : ALTURA_CELULAR;
  const caixa = useRef<HTMLDivElement>(null);
  const virt = useVirtualizer({ count: itens.length, getScrollElement: () => caixa.current, estimateSize: () => ALTURA, overscan: 8 });
  useEffect(() => virt.measure(), [ALTURA, virt]);
  const ultimo = virt.getVirtualItems().at(-1)?.index ?? -1;
  useEffect(() => {
    if (itens.length && ultimo >= itens.length - 15 && itens.length < total) onFim();
  }, [ultimo, itens.length, total, onFim]);
  const i = itens.findIndex((f) => f.fio === aberto);
  useEffect(() => {
    if (i >= 0) virt.scrollToIndex(i, { align: "auto" });
  }, [i, virt]);
  return (
    <div
      ref={caixa}
      className="min-h-0 flex-1 overflow-y-auto outline-none [overflow-anchor:none]"
      role="listbox"
      aria-label="Fios de e-mail"
      tabIndex={0}
      onKeyDown={onTecla}
    >
      <div style={{ height: virt.getTotalSize(), position: "relative" }}>
        {virt.getVirtualItems().map((v) => {
          const f = itens[v.index];
          return (
            <div
              key={f.fio}
              className="focus-within:z-20 hover:z-20"
              style={{ position: "absolute", top: 0, left: 0, width: "100%", height: ALTURA, transform: `translateY(${v.start}px)` }}
            >
              {pc ? (
                <LinhaPC
                  f={f}
                  ativa={f.fio === aberto}
                  marcada={marcados.has(f.fio)}
                  onClique={(e) => onClique(f, e)}
                  onMarcar={() => onMarcar?.(f)}
                  onAbrir={() => onAbrir?.(f)}
                  onTirar={onTirar}
                  podeEditar={podeEditar}
                />
              ) : (
                <LinhaCelular
                  f={f}
                  ativa={f.fio === aberto}
                  marcada={marcados.has(f.fio)}
                  onClique={(e) => onClique(f, e)}
                  onTirar={onTirar}
                  onSegurar={onSegurar ? () => onSegurar(f) : undefined}
                />
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
