import clsx from "clsx";
import { ArrowDown, ArrowUp } from "lucide-react";
import { useState } from "react";
import type { CasoDoCruzamento, ChaveCruzada, CruzamentoEntreCasos } from "@/api/types";
import { emPalavras, type Escolhas, FORCA, IconeTipo, type Ordem, ORDENS_DESCENDENTES, resumoDoPapel, rotuloTipo, SINAIS, valorDaChave } from "./comum";
import { Bolinha, corDoCaso } from "./SeletorCasos";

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
    <th
      scope="col"
      aria-sort={ativa ? (sentido === "asc" ? "ascending" : "descending") : undefined}
      className="sticky top-0 z-10 border-b border-border-strong bg-surface px-2.5 py-1.5 text-left font-semibold"
    >
      <button
        type="button"
        className={clsx("inline-flex items-center gap-1.5 text-left hover:text-text", ativa && "text-text")}
        onClick={() => mudar(e.ordenar === ordem ? { direcao: sentido === "asc" ? "desc" : "asc" } : { ordenar: ordem, direcao: null })}
      >
        {children}
        {ativa && <Seta className="size-3" aria-hidden />}
      </button>
    </th>
  );
}

export function Tabela({ r, casos, e, mudar }: { r: CruzamentoEntreCasos; casos: CasoDoCruzamento[]; e: Escolhas; mudar: (m: Partial<Escolhas>) => void }) {
  // O cursor das setas é só da tela: ler provas grava auditoria, então isso fica para o clique e o Enter.
  const [cursor, setCursor] = useState<string | null>(null);
  const info = new Map(r.casos.map((c) => [c.slug, c]));
  const nome = (s: string) => info.get(s)?.nome ?? s;
  const emColunas = r.casos.length <= MAX_COLUNAS;
  const atual = [cursor, e.chave].find((u) => r.chaves.some((c) => c.uso === u)) ?? r.chaves[0]?.uso;
  const abrir = (uso: string) => {
    setCursor(uso);
    mudar({ chave: uso });
  };
  const teclas = (ev: React.KeyboardEvent<HTMLTableRowElement>, uso: string) => {
    if (ev.key === "Enter") abrir(uso);
    else if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
      const vizinha = (ev.key === "ArrowDown" ? ev.currentTarget.nextElementSibling : ev.currentTarget.previousElementSibling) as HTMLElement | null;
      vizinha?.focus();
    } else return;
    ev.preventDefault();
  };
  return (
    <table className="w-full border-separate border-spacing-0 text-xs">
      <thead className="text-muted">
        <tr>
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
          <th scope="col" className="sticky top-0 z-10 border-b border-border-strong bg-surface px-2.5 py-1.5 text-left font-semibold">
            Decisão
          </th>
        </tr>
      </thead>
      <tbody>
        {r.chaves.map((c) => {
          const v = valorDaChave(c);
          const porCaso = new Map(c.casos.map((b) => [b.slug, b]));
          const confirmados = c.pares.filter((p) => p.decisao === "confirmado");
          return (
            <tr
              key={c.uso}
              data-chave={c.uso}
              tabIndex={c.uso === atual ? 0 : -1}
              aria-current={c.uso === e.chave || undefined}
              onClick={() => abrir(c.uso)}
              onFocus={() => setCursor(c.uso)}
              onKeyDown={(ev) => teclas(ev, c.uso)}
              className={clsx(
                "cursor-pointer align-top focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent [&>td]:border-b [&>td]:border-border [&>td]:px-2.5 [&>td]:py-1.5",
                c.uso === e.chave ? "bg-accent-soft" : "hover:bg-surface-2",
              )}
            >
              <td className="min-w-48">
                <div className="flex items-start gap-2">
                  <IconeTipo tipo={c.tipo} className="mt-0.5 size-3.5 flex-none text-accent" />
                  <div className="min-w-0">
                    <div className="text-[0.8125rem] font-semibold [overflow-wrap:anywhere]">{v.titulo}</div>
                    <div className="text-[0.6875rem] text-muted [overflow-wrap:anywhere]">
                      {rotuloTipo(c.tipo)}
                      {v.sub && ` · ${v.sub}`}
                    </div>
                  </div>
                </div>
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
