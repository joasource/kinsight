import clsx from "clsx";
import { LoaderCircle, TriangleAlert, X } from "lucide-react";
import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import { marcasTermos, RELEVANCIA, STATUS } from "@/lib/format";
import type { StatusTranscricao } from "@/api/types";

export function Carregando({ tela, texto = "Carregando…" }: { tela?: boolean; texto?: string }) {
  return (
    <div className={clsx("flex items-center justify-center gap-2 text-muted text-sm", tela ? "h-full" : "py-10")}>
      <LoaderCircle className="size-4 animate-spin text-accent" /> {texto}
    </div>
  );
}

export function Vazio({ titulo, children }: { titulo: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center py-14 text-center">
      <div className="text-sm font-medium">{titulo}</div>
      {children && <div className="mt-1 text-sm text-muted max-w-md">{children}</div>}
    </div>
  );
}

export function Erro({ erro }: { erro: unknown }) {
  return (
    <div className="card flex items-center gap-2 border-danger/40 p-4 text-sm text-danger">
      <TriangleAlert className="size-4" /> {erro instanceof Error ? erro.message : "Erro inesperado."}
    </div>
  );
}

export function Kpi({
  rotulo,
  valor,
  detalhe,
  icone,
  tom = "accent",
  onClick,
}: {
  rotulo: string;
  valor: ReactNode;
  detalhe?: ReactNode;
  icone?: ReactNode;
  tom?: "accent" | "ok" | "warn" | "danger" | "accent-2";
  /** Com ``onClick`` o cartão vira botão (ex.: leva ao bloco da própria página). */
  onClick?: () => void;
}) {
  const cores = {
    accent: "text-accent bg-accent-soft",
    ok: "text-ok bg-ok/10",
    warn: "text-warn bg-warn/10",
    danger: "text-danger bg-danger/10",
    "accent-2": "text-accent-2 bg-accent-2/10",
  };
  const Caixa = onClick ? "button" : "div";
  return (
    <Caixa
      type={onClick ? "button" : undefined}
      onClick={onClick}
      className={clsx("card p-4 fade-in", onClick && "block w-full cursor-pointer text-left hover:border-accent/50")}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="label">{rotulo}</div>
        {icone && <div className={clsx("rounded-lg p-1.5 [&>svg]:size-4", cores[tom])}>{icone}</div>}
      </div>
      <div className="mt-2 text-2xl font-semibold tracking-tight tabular-nums">{valor}</div>
      {detalhe && <div className="mt-1 text-xs text-muted">{detalhe}</div>}
    </Caixa>
  );
}

export function RelBadge({ n, compacto }: { n: number | null | undefined; compacto?: boolean }) {
  if (n == null) return null;
  return (
    <span
      className="chip"
      style={{
        color: `var(--rel-${n})`,
        borderColor: `color-mix(in srgb, var(--rel-${n}) 45%, transparent)`,
        background: `color-mix(in srgb, var(--rel-${n}) 12%, transparent)`,
      }}
      title={`Relevância (analista): ${RELEVANCIA[n]}`}
    >
      <span className="size-1.5 rounded-full" style={{ background: `var(--rel-${n})` }} />
      {compacto ? n : RELEVANCIA[n]}
    </span>
  );
}

/** Situação da transcrição de um áudio; nada quando está ok ou quando o item não tem transcrição (textos do UFDR). */
export function StatusBadge({ s }: { s: StatusTranscricao | null }) {
  if (!s || s === "ok") return null;
  return <span className={clsx("chip", ["vazia", "pendente", "sem_arquivo"].includes(s) ? "text-faint" : "text-warn border-warn/40")}>{STATUS[s]}</span>;
}

/** Destaca termos da busca ignorando acentos e caixa. */
export function Destaque({ texto, termos }: { texto: string; termos: string[] }) {
  const marcas = texto ? marcasTermos(texto, termos) : [];
  if (!marcas.length) return <>{texto}</>;
  const partes: ReactNode[] = [];
  let pos = 0;
  marcas.forEach(([ini, fim], k) => {
    partes.push(texto.slice(pos, ini), <mark key={k}>{texto.slice(ini, fim)}</mark>);
    pos = fim;
  });
  partes.push(texto.slice(pos));
  return <>{partes}</>;
}

export function Segmentado<T extends string>({ valor, opcoes, onChange }: { valor: T; opcoes: { valor: T; rotulo: ReactNode }[]; onChange: (v: T) => void }) {
  return (
    <div className="k-seg inline-flex rounded-[10px] border border-border bg-surface-2 p-0.5">
      {opcoes.map((o) => (
        <button
          type="button"
          key={o.valor}
          aria-pressed={valor === o.valor}
          onClick={() => onChange(o.valor)}
          className={clsx(
            "rounded-lg px-2.5 py-1 text-xs font-medium transition",
            valor === o.valor ? "bg-surface-3 text-text shadow-sm" : "text-muted hover:text-text",
          )}
        >
          {o.rotulo}
        </button>
      ))}
    </div>
  );
}

export function Modal({ titulo, onClose, children, largura = "max-w-lg" }: { titulo: string; onClose: () => void; children: ReactNode; largura?: string }) {
  return (
    // Fecha só pelo X: um clique fora por engano não pode descartar o que foi preenchido.
    // O envio de um formulário de dentro não sobe para um formulário de fora (ex.: seletor de pasta dentro de "Novo caso").
    <div className="k-modal fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm" onSubmit={(e) => e.stopPropagation()}>
      <div className={clsx("k-modal-card card flex max-h-[calc(100dvh-2rem)] w-full flex-col fade-in", largura)} style={{ boxShadow: "var(--shadow)" }}>
        <div className="k-modal-cab flex flex-none items-center justify-between border-b border-border px-5 py-3">
          <div className="font-semibold">{titulo}</div>
          <button type="button" className="btn btn-ghost p-1" onClick={onClose} aria-label="Fechar">
            <X className="size-4" />
          </button>
        </div>
        <div className="k-modal-corpo min-h-0 overflow-y-auto p-5">{children}</div>
      </div>
    </div>
  );
}

// ─── Notificações ────────────────────────────────────────────────────────────

interface Toast {
  id: number;
  texto: string;
  tipo: "ok" | "erro";
  acao?: AcaoToast;
}
/** Botão no aviso (ex.: Desfazer); com ele, o aviso fica mais tempo na tela. */
export type AcaoToast = { rotulo: string; fazer: () => void };
const ToastCtx = createContext<(texto: string, tipo?: "ok" | "erro", acao?: AcaoToast) => void>(() => undefined);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const tirar = useCallback((id: number) => setToasts((t) => t.filter((x) => x.id !== id)), []);
  const add = useCallback(
    (texto: string, tipo: "ok" | "erro" = "ok", acao?: AcaoToast) => {
      const id = Date.now() + Math.random();
      setToasts((t) => [...t, { id, texto, tipo, acao }]);
      setTimeout(() => tirar(id), acao ? 8000 : 3500);
    },
    [tirar],
  );
  return (
    <ToastCtx.Provider value={add}>
      {children}
      <div className="k-toasts pointer-events-none fixed bottom-4 right-4 z-[60] flex flex-col gap-2">
        {toasts.map((t) => (
          <div
            key={t.id}
            className={clsx("card fade-in flex items-center gap-3 px-4 py-2.5 text-sm", t.tipo === "erro" ? "border-danger/50 text-danger" : "border-ok/40")}
            style={{ boxShadow: "var(--shadow)" }}
          >
            {t.texto}
            {t.acao && (
              <button
                type="button"
                className="btn pointer-events-auto px-2 py-0.5 text-xs"
                onClick={() => {
                  t.acao!.fazer();
                  tirar(t.id);
                }}
              >
                {t.acao.rotulo}
              </button>
            )}
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

export const useToast = () => useContext(ToastCtx);
