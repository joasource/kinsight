// A tabela das visões da mesa, no estilo da de entre casos: contagem no primeiro cabeçalho, número da linha, ordenação
// por coluna, páginas de 100 e a linha escolhida abrindo o detalhe.
import clsx from "clsx";
import { ArrowDown, ArrowUp } from "lucide-react";
import type { ReactNode } from "react";
import { num } from "@/lib/format";
import { CABECALHO } from "@/pages/entreCasos/comum";
import { CLASSE_DA_LINHA, useCursorDeLinhas } from "@/pages/entreCasos/useLinhas";
import { type Ordem, ordenar } from "./escolhas";

export const POR_PAGINA = 100;

export type Coluna<T> = {
  id: string;
  titulo: ReactNode;
  dica?: string;
  celula: (x: T) => ReactNode;
  /** Sem valor para ordenar, o cabeçalho não é clicável. */
  valor?: (x: T) => number | string | null;
  /** O primeiro clique ordena do maior para o menor (contagens e datas). */
  maiorPrimeiro?: boolean;
  classe?: string;
};

export type EstadoDaGrade = {
  ordem: Ordem | null;
  onOrdem: (o: Ordem) => void;
  pagina: number;
  onPagina: (p: number) => void;
  sel: string | null;
  onEscolher: (id: string) => void;
};

export function Grade<T>({
  rotulo,
  dica,
  linhas,
  colunas,
  chave,
  ordem,
  onOrdem,
  pagina,
  onPagina,
  sel,
  onEscolher,
  aviso,
  vazio,
}: EstadoDaGrade & {
  rotulo: string;
  /** O que a contagem do primeiro cabeçalho conta. */
  dica: string;
  linhas: T[];
  colunas: Coluna<T>[];
  chave: (x: T) => string;
  aviso?: ReactNode;
  vazio: ReactNode;
}) {
  const coluna = colunas.find((c) => c.id === ordem?.coluna);
  const ordenadas = coluna?.valor ? ordenar(linhas, coluna.valor, ordem!.desc) : linhas;
  const atual = Math.min(pagina, Math.max(1, Math.ceil(linhas.length / POR_PAGINA)));
  const inicio = (atual - 1) * POR_PAGINA;
  const visiveis = ordenadas.slice(inicio, inicio + POR_PAGINA);
  const linha = useCursorDeLinhas(visiveis.map(chave), sel, onEscolher);
  return (
    <div className="flex h-full flex-col">
      {aviso && <div className="flex-none border-b border-border px-3 py-1 text-xs text-muted">{aviso}</div>}
      <div className="min-h-0 flex-1 overflow-auto">
        {linhas.length === 0 ? (
          vazio
        ) : (
          <table className="w-full border-separate border-spacing-0 text-[0.8125rem]" aria-label={rotulo}>
            <thead className="text-xs text-muted">
              <tr>
                <th scope="col" className={clsx(CABECALHO, "w-px px-2 py-1.5 text-right text-text tabular-nums")} title={dica}>
                  {num(linhas.length)}
                </th>
                {colunas.map((c) => {
                  const ativa = ordem?.coluna === c.id;
                  const Seta = ordem?.desc ? ArrowDown : ArrowUp;
                  return (
                    <th
                      key={c.id}
                      scope="col"
                      title={c.dica}
                      aria-sort={ativa ? (ordem.desc ? "descending" : "ascending") : undefined}
                      className={clsx(CABECALHO, "h-px")}
                    >
                      {c.valor ? (
                        <button
                          type="button"
                          className={clsx("flex size-full items-center gap-1.5 px-2 py-1.5 text-left hover:text-text", ativa && "bg-accent-soft text-text")}
                          onClick={() => {
                            onOrdem({ coluna: c.id, desc: ativa ? !ordem.desc : !!c.maiorPrimeiro });
                            onPagina(1);
                          }}
                        >
                          {c.titulo}
                          {ativa && <Seta className="size-3 flex-none" aria-hidden />}
                        </button>
                      ) : (
                        <div className="px-2 py-1.5">{c.titulo}</div>
                      )}
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {visiveis.map((x, i) => {
                const id = chave(x);
                return (
                  <tr
                    key={id}
                    {...linha(id)}
                    className={clsx(
                      CLASSE_DA_LINHA,
                      "[&>td]:border-b [&>td]:border-border/50 [&>td]:px-2 [&>td]:py-1.5",
                      id === sel ? "bg-accent-soft" : "hover:bg-surface-2/70",
                    )}
                  >
                    <td className="text-right text-xs text-faint tabular-nums">{num(inicio + i + 1)}</td>
                    {colunas.map((c) => (
                      <td key={c.id} className={c.classe}>
                        {c.celula(x)}
                      </td>
                    ))}
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
      {linhas.length > POR_PAGINA && (
        <nav className="flex flex-none items-center justify-center gap-3 border-t border-border py-1 text-xs" aria-label="Páginas">
          <button type="button" className="btn py-1 text-xs" disabled={atual <= 1} onClick={() => onPagina(atual - 1)}>
            Anterior
          </button>
          <span className="tabular-nums text-muted">
            {num(inicio + 1)}–{num(inicio + visiveis.length)} de {num(linhas.length)}
          </span>
          <button type="button" className="btn py-1 text-xs" disabled={inicio + POR_PAGINA >= linhas.length} onClick={() => onPagina(atual + 1)}>
            Próxima
          </button>
        </nav>
      )}
    </div>
  );
}
