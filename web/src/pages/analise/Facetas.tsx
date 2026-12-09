import clsx from "clsx";
import { num } from "@/lib/format";

// Listas de filtro da coluna da esquerda, como as árvores do IPED: clicar soma a opção (OU dentro da lista),
// clicar de novo tira; listas diferentes se somam com E (é a regra dos filtros do Explorador).

export type Opcao = { valor: string; rotulo: string; n?: number | null; cor?: string; dica?: string };

export const lerLista = (v: string | undefined) => (v ? v.split(",").filter(Boolean) : []);

/** Valor novo do filtro (lista separada por vírgula) depois de pôr ou tirar ``valor``; vazio = sem filtro. */
export function alternar(atual: string | undefined, valor: string): string | undefined {
  const l = lerLista(atual);
  const nova = l.includes(valor) ? l.filter((x) => x !== valor) : [...l, valor];
  return nova.length ? nova.join(",") : undefined;
}

export function ListaFaceta({
  titulo,
  opcoes,
  selecionados,
  onAlternar,
  rodape,
}: {
  titulo: string;
  opcoes: Opcao[];
  selecionados: string[];
  onAlternar: (valor: string) => void;
  rodape?: string;
}) {
  return (
    <div className="py-1">
      <div className="px-3 pb-1 pt-1.5 text-[0.6875rem] font-medium uppercase tracking-wider text-faint">{titulo}</div>
      {opcoes.length === 0 && <div className="px-3 py-1 text-xs text-faint">Nada neste caso.</div>}
      <ul>
        {opcoes.map((o) => {
          const sel = selecionados.includes(o.valor);
          return (
            <li key={o.valor}>
              <button
                onClick={() => onAlternar(o.valor)}
                title={o.dica}
                aria-pressed={sel}
                className={clsx(
                  "flex w-full items-center gap-2 px-3 py-1 text-left text-[0.8125rem] transition",
                  sel ? "bg-accent-soft font-medium text-accent" : o.n === 0 ? "text-faint hover:bg-surface-2" : "hover:bg-surface-2",
                )}
              >
                {o.cor && <span className="size-2.5 shrink-0 rounded-[3px]" style={{ background: o.cor }} />}
                <span className="min-w-0 flex-1 truncate">{o.rotulo}</span>
                {o.n != null && <span className={clsx("text-xs tabular-nums", sel ? "text-accent" : "text-faint")}>({num(o.n)})</span>}
              </button>
            </li>
          );
        })}
      </ul>
      {rodape && <p className="px-3 pt-2 text-[0.6875rem] leading-snug text-faint">{rodape}</p>}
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
