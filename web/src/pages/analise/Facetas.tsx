import clsx from "clsx";
import { BotoesEstado } from "@/components/BotoesEstado";
import type { Estado } from "@/lib/filtros";
import { num } from "@/lib/format";

// Listas de filtro da coluna da esquerda, como as árvores do IPED: clicar soma a opção (OU dentro da lista),
// clicar de novo tira; listas diferentes se somam com E (é a regra dos filtros do Explorador). Nas listas marcáveis, cada
// valor também pode ser E (o item tem que ter) ou NÃO (não pode ter).

export type Opcao = { valor: string; rotulo: string; n?: number | null; cor?: string; dica?: string };

export const lerLista = (v: string | undefined) => (v ? v.split(",").filter(Boolean) : []);

/** Valor novo do filtro (lista separada por vírgula) depois de pôr ou tirar ``valor``; vazio = sem filtro. */
export function alternar(atual: string | undefined, valor: string): string | undefined {
  const l = lerLista(atual);
  const nova = l.includes(valor) ? l.filter((x) => x !== valor) : [...l, valor];
  return nova.length ? nova.join(",") : undefined;
}

/** Texto miúdo de explicação: o de uma lista e o da aba toda. */
export function Rodape({ children }: { children: string }) {
  return <p className="px-3 pt-2 text-[0.6875rem] leading-snug text-faint">{children}</p>;
}

export function ListaFaceta({
  titulo,
  opcoes,
  selecionados,
  onAlternar,
  rodape,
  estados,
  vazio = "Nada neste caso.",
}: {
  titulo: string;
  opcoes: Opcao[];
  selecionados: string[];
  onAlternar: (valor: string) => void;
  rodape?: string;
  /** Valores em E e NÃO; sem ``e``, a lista só tem o NÃO. ``fixos`` são as opções sem esses botões. */
  estados?: { e?: string[]; nao: string[]; onMarcar: (valor: string, estado: Estado) => void; fixos?: string[] };
  /** Texto da lista sem opções (fora de um caso, "neste caso" não serve). */
  vazio?: string;
}) {
  return (
    <div className="py-1">
      <div className="px-3 pb-1 pt-1.5 text-[0.6875rem] font-medium uppercase tracking-wider text-faint">{titulo}</div>
      {opcoes.length === 0 && <div className="px-3 py-1 text-xs text-faint">{vazio}</div>}
      <ul>
        {opcoes.map((o) => {
          const sel = selecionados.includes(o.valor);
          const exigido = !!estados?.e?.includes(o.valor);
          const excluido = !!estados?.nao.includes(o.valor);
          const marcavel = !!estados && !estados.fixos?.includes(o.valor);
          return (
            <li
              key={o.valor}
              className={clsx(
                "group flex items-center transition",
                marcavel && "pr-2",
                excluido ? "bg-danger/10 text-danger" : sel || exigido ? "bg-accent-soft text-accent" : "hover:bg-surface-2",
              )}
            >
              <button
                onClick={() => onAlternar(o.valor)}
                title={o.dica}
                aria-pressed={sel}
                className={clsx(
                  "flex min-w-0 flex-1 items-center gap-2 px-3 py-1 text-left text-[0.8125rem]",
                  sel || exigido || excluido ? "font-medium" : o.n === 0 && "text-faint",
                )}
              >
                {o.cor && <span className="size-2.5 shrink-0 rounded-[3px]" style={{ background: o.cor }} />}
                <span className={clsx("min-w-0 flex-1 truncate", excluido && "line-through")}>{o.rotulo}</span>
                {o.n != null && (
                  <span className={clsx("text-xs tabular-nums", excluido ? "text-danger" : sel || exigido ? "text-accent" : "text-faint")}>({num(o.n)})</span>
                )}
              </button>
              {marcavel && (
                <BotoesEstado
                  recolhe
                  rotulo={o.rotulo}
                  e={exigido}
                  nao={excluido}
                  onE={estados.e && (() => estados.onMarcar(o.valor, "e"))}
                  onNao={() => estados.onMarcar(o.valor, "nao")}
                />
              )}
            </li>
          );
        })}
      </ul>
      {rodape && <Rodape>{rodape}</Rodape>}
    </div>
  );
}

/** Opções a partir das conhecidas no caso (ordem estável) e das contadas no resultado: a que não está no resultado
 *  aparece com (0), apagada; a que só a contagem conhece entra no fim. Sem contagem ainda, sem número. */
export function comContagem(conhecidas: Opcao[], contagem: Map<string, number> | undefined): Opcao[] {
  const vistas = new Set(conhecidas.map((o) => o.valor));
  const extras = [...(contagem?.keys() ?? [])].filter((v) => !vistas.has(v)).map((v) => ({ valor: v, rotulo: v }));
  return [...conhecidas, ...extras].map((o) => ({ ...o, n: contagem ? (contagem.get(o.valor) ?? 0) : undefined }));
}

/** Filtro "este nível ou maior" (relevâncias): clicar escolhe o mínimo, que fica marcado com os de cima; clicar no
 *  mínimo de novo tira o filtro. */
export function ListaNivel({
  titulo,
  niveis,
  minimo,
  onMinimo,
  rodape,
}: {
  titulo: string;
  niveis: Opcao[];
  minimo: string | undefined;
  onMinimo: (v: string | undefined) => void;
  rodape?: string;
}) {
  const min = minimo != null ? Number(minimo) : null;
  return (
    <ListaFaceta
      titulo={titulo}
      opcoes={[...niveis].sort((a, b) => Number(b.valor) - Number(a.valor))}
      selecionados={min == null ? [] : niveis.filter((o) => Number(o.valor) >= min).map((o) => o.valor)}
      onAlternar={(v) => onMinimo(v === minimo ? undefined : v)}
      rodape={rodape}
    />
  );
}
