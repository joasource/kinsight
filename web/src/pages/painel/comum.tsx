import { useQueries } from "@tanstack/react-query";
import clsx from "clsx";
import { useNavigate } from "react-router-dom";
import { api } from "@/api/client";
import { filtrosParaQuery, useFiltros, type Filtros } from "@/lib/filtros";
import { num } from "@/lib/format";
import type { Largura } from "@/lib/painel";

export { emPacote } from "@/lib/pacote"; // no pacote o Painel não tem o que vem do caso inteiro (fios, PIX) nem o de camadas que ele não leva

export type Aba = "visao" | "pessoas" | "conteudo" | "tempo" | "dinheiro" | "comunicacao" | "andamento" | "custodia";

const consulta = (aba: Aba, filtros: Filtros) => ({
  queryKey: ["painel", aba, filtros],
  queryFn: () => api.get<unknown>(`/stats/painel/${aba}`, filtros as Record<string, string>),
  staleTime: 30_000,
});

/** Dados das abas dos blocos à vista (só busca o que vai aparecer; respeita os filtros da barra). A "Minha aba"
 * junta blocos de abas diferentes; cada aba é buscada uma vez e fica na mesma memória. */
export function useAbas(abas: Aba[]) {
  const { filtros } = useFiltros();
  return useQueries({
    queries: abas.map((a) => consulta(a, filtros)),
    combine: (rs) => ({
      dados: Object.fromEntries(abas.map((a, i) => [a, rs[i].data])) as Partial<Record<Aba, unknown>>,
      isLoading: rs.some((r) => r.isLoading),
      error: rs.find((r) => r.error)?.error ?? null,
    }),
  });
}

/** Um bloco do Painel: cada aba registra os seus (pages/painel/*.tsx) e a grade os monta na ordem e largura que a
 * pessoa escolheu (lib/painel.ts). O id é único entre todas as abas e fica guardado nas preferências: não renomear. */
export type BlocoDef<T = never> = {
  id: string;
  rotulo: string;
  largura: Largura;
  /** Ocupa duas linhas da grade (bloco alto ao lado de dois baixos). */
  alto?: boolean;
  /** Sem o que mostrar (ex.: só para administradores): o bloco não aparece nem ocupa lugar. */
  mostrar?: (d: T) => boolean;
  el: (p: { d: T }) => React.ReactNode;
};
export type BlocoAba = BlocoDef<unknown> & { aba: Aba };

/** Registra os blocos de uma aba (o tipo dos dados fica preso aqui; a grade só repassa). */
export const blocos = <T,>(aba: Aba, lista: BlocoDef<T>[]): BlocoAba[] => lista.map((b) => ({ ...(b as unknown as BlocoDef<unknown>), aba }));

/** Abre o Explorador com os filtros atuais mais os pedidos. */
export function useExplorar() {
  const { filtros } = useFiltros();
  const nav = useNavigate();
  return (extra: Partial<Filtros>) => nav(`/explorar${filtrosParaQuery({ ...filtros, ...extra })}`);
}

export function Bloco({
  titulo,
  sub,
  children,
  acoes,
  className,
  todoCaso,
}: {
  titulo: string;
  sub?: string;
  children: React.ReactNode;
  acoes?: React.ReactNode;
  className?: string;
  /** O bloco descreve o caso inteiro e não muda com os filtros. */
  todoCaso?: boolean;
}) {
  return (
    <div className={clsx("card fade-in min-w-0 p-4", className)}>
      <div className="mb-2 flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex items-center gap-2 text-sm font-semibold">
            {titulo}
            {todoCaso && (
              <span className="rounded-md border border-border px-1.5 py-px text-[0.625rem] font-normal text-faint" title="Não muda com os filtros">
                caso todo
              </span>
            )}
          </div>
          {sub && <div className="text-xs text-muted">{sub}</div>}
        </div>
        {acoes}
      </div>
      {children}
    </div>
  );
}

export function Nada({ texto = "Nada a mostrar." }: { texto?: string }) {
  return <div className="py-6 text-center text-sm text-muted">{texto}</div>;
}

/** Linha com barra proporcional ao fundo (listas de ranking). */
export function Linha({
  rotulo,
  valor,
  max,
  detalhe,
  onClick,
  cor = "var(--accent-soft)",
  titulo,
}: {
  rotulo: React.ReactNode;
  valor: number;
  max: number;
  detalhe?: React.ReactNode;
  onClick?: () => void;
  cor?: string;
  titulo?: string;
}) {
  const Tag = onClick ? "button" : "div";
  return (
    <Tag
      onClick={onClick}
      title={titulo}
      className={clsx("relative flex w-full items-center gap-3 overflow-hidden rounded-lg px-2 py-1.5 text-left text-sm", onClick && "hover:bg-surface-2")}
    >
      <div className="absolute inset-y-1 left-0 rounded-md transition-all" style={{ width: `${max ? (valor / max) * 100 : 0}%`, background: cor }} />
      <span className="relative min-w-0 flex-1 truncate">{rotulo}</span>
      {detalhe && <span className="relative shrink-0 text-xs text-muted">{detalhe}</span>}
      <span className="relative w-16 shrink-0 text-right font-mono text-xs tabular-nums">{num(valor)}</span>
    </Tag>
  );
}

/** Indicador compacto clicável (faixa de alertas). */
export function Sinal({
  rotulo,
  valor,
  tom,
  onClick,
  titulo,
}: {
  rotulo: string;
  valor: number;
  tom: "ok" | "warn" | "danger" | "muted";
  onClick?: () => void;
  titulo?: string;
}) {
  const ativo = valor > 0;
  const cor = !ativo ? "text-faint" : tom === "danger" ? "text-danger" : tom === "warn" ? "text-warn" : tom === "ok" ? "text-ok" : "text-muted";
  return (
    <button
      onClick={onClick}
      disabled={!onClick}
      title={titulo}
      className={clsx("card flex min-w-0 flex-col items-start px-3 py-2 text-left transition", onClick && "hover:border-border-strong")}
    >
      <span className={clsx("text-xl font-semibold tabular-nums", cor)}>{num(valor)}</span>
      <span className="truncate text-[0.6875rem] text-muted">{rotulo}</span>
    </button>
  );
}

export const reais = (v: number | null | undefined) =>
  v == null ? "—" : v.toLocaleString("pt-BR", { style: "currency", currency: "BRL", maximumFractionDigits: 0 });

/** Cor estável por tipo de item. */
export const COR_TIPO: Record<string, string> = {
  texto: "#60a5fa",
  audio: "#22d3ee",
  ligacao: "#34d399",
  imagem: "#a78bfa",
  video: "#f472b6",
  documento: "#f59e0b",
  figurinha: "#facc15",
  sistema: "#94a3b8",
  outro: "#fb7185",
};

/** "2026-03" → "mar/26" */
export function mesCurto(m: string): string {
  const [y, mm] = m.split("-").map(Number);
  return new Date(Date.UTC(y, mm - 1, 1))
    .toLocaleDateString("pt-BR", { month: "short", year: "2-digit", timeZone: "UTC" })
    .replace(". de ", "/")
    .replace(" de ", "/");
}

/** Todos os meses entre o primeiro e o último (inclusive). */
export function meses(lista: string[]): string[] {
  const ord = [...new Set(lista)].sort();
  if (!ord.length) return [];
  const out: string[] = [];
  let [y, m] = ord[0].split("-").map(Number);
  const [yf, mf] = ord[ord.length - 1].split("-").map(Number);
  while ((y < yf || (y === yf && m <= mf)) && out.length < 600) {
    out.push(`${y}-${String(m).padStart(2, "0")}`);
    if (++m > 12) {
      m = 1;
      y++;
    }
  }
  return out;
}

export function ultimoDia(mes: string): string {
  const [y, m] = mes.split("-").map(Number);
  return `${mes}-${String(new Date(Date.UTC(y, m, 0)).getUTCDate()).padStart(2, "0")}`;
}
