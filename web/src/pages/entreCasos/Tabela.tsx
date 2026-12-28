import clsx from "clsx";
import { ArrowDown, ArrowUp } from "lucide-react";
import type { CasoDoCruzamento, ChaveCruzada, CruzamentoEntreCasos } from "@/api/types";
import { num } from "@/lib/format";
import { CABECALHO, DadoDaChave, emPalavras, type Escolhas, FORCA, type Ordem, ORDENS_DESCENDENTES, resumoDoPapel, SINAIS } from "./comum";
import { Bolinha, corDoCaso } from "./SeletorCasos";
import { CLASSE_DA_LINHA, useLinhas } from "./useLinhas";

/** Até quantos casos comparados cada um ganha a sua coluna. */
const MAX_COLUNAS = 4;

type Papel = ChaveCruzada["casos"][number]["papeis"][number];
/** O papel que mais pesa; no empate, o primeiro. */
const maisForte = (papeis: Papel[]) => papeis.reduce((a, b) => (b.peso > a.peso ? b : a));

function Titulo({
  ordem,
  e,
  mudar,
  marca = true,
  children,
}: {
  ordem: Ordem;
  e: Escolhas;
  mudar: (m: Partial<Escolhas>) => void;
  marca?: boolean;
  children: React.ReactNode;
}) {
  const ativa = marca && e.ordenar === ordem;
  const sentido = e.direcao ?? (ORDENS_DESCENDENTES.includes(ordem) ? "desc" : "asc");
  const Seta = sentido === "asc" ? ArrowUp : ArrowDown;
  return (
    <th scope="col" aria-sort={ativa ? (sentido === "asc" ? "ascending" : "descending") : undefined} className={clsx(CABECALHO, "h-px")}>
      <button
        type="button"
        // o fundo da coluna ordenada vai no botão: translúcido no próprio cabeçalho fixo, deixaria ver as linhas
        className={clsx("flex size-full items-center gap-1.5 px-2 py-1.5 text-left hover:text-text", ativa && "bg-accent-soft text-text")}
        onClick={() => mudar(e.ordenar === ordem ? { direcao: sentido === "asc" ? "desc" : "asc" } : { ordenar: ordem, direcao: null })}
      >
        {children}
        {ativa && <Seta className="size-3" aria-hidden />}
      </button>
    </th>
  );
}

export function Tabela({ r, casos, e, mudar }: { r: CruzamentoEntreCasos; casos: CasoDoCruzamento[]; e: Escolhas; mudar: (m: Partial<Escolhas>) => void }) {
  const linha = useLinhas(r, e, mudar);
  const info = new Map(r.casos.map((c) => [c.slug, c]));
  const nome = (s: string) => info.get(s)?.nome ?? s;
  const emColunas = r.casos.length <= MAX_COLUNAS;
  return (
    <table className="w-full border-separate border-spacing-0 text-[0.8125rem]">
      <thead className="text-xs text-muted">
        <tr>
          <th scope="col" className={clsx(CABECALHO, "w-px px-2 py-1.5 text-right text-text tabular-nums")} title="Chaves no resultado">
            {num(r.total)}
          </th>
          <Titulo ordem="dado" e={e} mudar={mudar}>
            Dado em comum
          </Titulo>
          <Titulo ordem="forca" e={e} mudar={mudar}>
            Força
          </Titulo>
          {emColunas ? (
            r.casos.map((c, i) => (
              <Titulo key={c.slug} ordem="casos" e={e} mudar={mudar} marca={i === 0}>
                <Bolinha cor={corDoCaso(casos, c.slug)} />
                {c.nome}
              </Titulo>
            ))
          ) : (
            <Titulo ordem="casos" e={e} mudar={mudar}>
              Aparece em
            </Titulo>
          )}
          <th scope="col" className={clsx(CABECALHO, "px-2 py-1.5")}>
            Decisão
          </th>
        </tr>
      </thead>
      <tbody>
        {r.chaves.map((c, i) => {
          const porCaso = new Map(c.casos.map((b) => [b.slug, b]));
          const confirmados = c.pares.filter((p) => p.decisao === "confirmado");
          return (
            <tr
              key={c.uso}
              {...linha(c.uso)}
              className={clsx(
                CLASSE_DA_LINHA,
                "[&>td]:border-b [&>td]:border-border/50 [&>td]:px-2 [&>td]:py-1.5",
                c.uso === e.chave ? "bg-accent-soft" : "hover:bg-surface-2/70",
              )}
            >
              <td className="text-right text-xs text-faint tabular-nums">{num(r.offset + i + 1)}</td>
              <td className="min-w-48">
                <DadoDaChave c={c} />
              </td>
              <td>
                <span className={clsx("chip", FORCA[c.forca].cor)} title={FORCA[c.forca].dica}>
                  {FORCA[c.forca].rotulo}
                </span>
              </td>
              {emColunas ? (
                r.casos.map((x) => {
                  const b = porCaso.get(x.slug);
                  const p = b && maisForte(b.papeis);
                  return (
                    <td key={x.slug}>
                      {p ? (
                        <>
                          <div className="font-medium">
                            {emPalavras(p.papel)}
                            {p.sinal && <span className="text-warn"> ({SINAIS[p.sinal]})</span>}
                          </div>
                          <div className="text-[0.6875rem] text-muted tabular-nums">{resumoDoPapel(p, x.fuso)}</div>
                        </>
                      ) : (
                        <span className="text-faint">—</span>
                      )}
                    </td>
                  );
                })
              ) : (
                <td>
                  <div className="flex flex-wrap gap-1">
                    {c.casos.map((b) => {
                      const p = maisForte(b.papeis);
                      return (
                        <span key={b.slug} className="chip text-text" title={resumoDoPapel(p, info.get(b.slug)?.fuso)}>
                          <Bolinha cor={corDoCaso(casos, b.slug)} />
                          {nome(b.slug)} <span className="text-muted">{emPalavras(p.papel)}</span>
                        </span>
                      );
                    })}
                  </div>
                </td>
              )}
              <td>
                {confirmados.length > 0 ? (
                  <span
                    className="font-medium text-ok"
                    title={confirmados.map((p) => `${p.casos.map(nome).join(" e ")}${p.nota ? `: ${p.nota}` : ""}`).join("\n")}
                  >
                    confirmado
                  </span>
                ) : (
                  <span className="text-faint">—</span>
                )}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
