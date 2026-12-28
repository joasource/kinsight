import clsx from "clsx";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Ban, CircleX, Download, Search, TriangleAlert } from "lucide-react";
import { api } from "@/api/client";
import type { CasoDoCruzamento, CruzamentoEntreCasos } from "@/api/types";
import { Cabecalho } from "@/components/Layout";
import { Carregando, Erro, Vazio } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { num } from "@/lib/format";
import { AVISO, casosEscolhidos, comEscolhas, type Escolhas, lerEscolhas, plural, textosDeAviso } from "./comum";
import { Descartados } from "./Descartados";
import { Filtros } from "./Filtros";
import { Ignorados } from "./Ignorados";
import { Ligacoes } from "./Ligacoes";
import { LinhaTempo } from "./LinhaTempo";
import { Matriz } from "./Matriz";
import { type Comparando, Mensagens, SEM_COMPARACAO } from "./Mensagens";
import { Planilha } from "./Planilha";
import { Provas } from "./Provas";
import { SeletorCasos } from "./SeletorCasos";
import { SemOQueCruzar } from "./SemOQueCruzar";
import { Tabela } from "./Tabela";

const POR_PAGINA = 100;
const ABAS = [
  { valor: "chaves", rotulo: "Tabela" },
  { valor: "matriz", rotulo: "Matriz" },
  { valor: "ligacoes", rotulo: "Ligações" },
  { valor: "tempo", rotulo: "Linha do tempo" },
  { valor: "mensagens", rotulo: "Mensagens em comum" },
] as const;

/** A mesa do computador: filtros à esquerda, o resultado no meio e as provas embaixo (uma faixa até abrir). A página não rola. */
export function Mesa() {
  const { admin } = useAuth();
  const [sp, setSp] = useSearchParams();
  const e = lerEscolhas(sp);
  const mudar = (m: Partial<Escolhas>) => setSp((p) => comEscolhas(p, m), { replace: true });
  const [texto, setTexto] = useState("");
  const [verIgnorados, setVerIgnorados] = useState(false);
  const [verDescartados, setVerDescartados] = useState(false);
  const [verPlanilha, setVerPlanilha] = useState(false);
  const [comparando, setComparando] = useState<Comparando>(SEM_COMPARACAO);

  const casosQ = useQuery({ queryKey: ["entre-casos-casos"], queryFn: () => api.get<CasoDoCruzamento[]>("/entre-casos/casos") });
  const casos = casosQ.data ?? [];
  const participantes = casos.filter((c) => c.participa);
  // a tabela, a matriz, as ligações e a linha do tempo leem a mesma consulta: trocar de aba não cruza (nem audita) de novo
  const cruzamento = e.ver !== "mensagens";
  const escolhidos = casosEscolhidos(
    e,
    participantes.map((c) => c.slug),
  );
  // Um só marcado: o que ele tem em comum com os outros (vão todos); dois ou mais: só entre eles.
  const foco = escolhidos.length === 1 ? escolhidos[0] : undefined;
  const escolha = escolhidos.length > 1 ? escolhidos.join(",") : undefined;
  const comparados = escolha ? participantes.filter((c) => escolhidos.includes(c.slug)) : participantes;
  // Índice refeito (ou que envelheceu) muda a chave das consultas: o resultado se atualiza sem repetir auditoria à toa.
  const versao = comparados.map((c) => `${c.slug} ${c.atualizado_em} ${c.situacao}`).join("|");
  const cruzar = participantes.length >= 2;
  const params = {
    casos: escolha,
    foco,
    tipos: e.tipos.join(",") || undefined,
    forcas: e.forcas.join(","),
    papeis: e.papeis.join(",") || undefined,
    decisao: e.decisao ?? undefined,
    incluir_circulacao: e.circulacao || undefined,
    incluir_sugestoes: e.sugestoes || undefined,
    ordenar: e.ordenar === "forca" ? undefined : e.ordenar,
    direcao: e.direcao ?? undefined,
    facetas: true,
    limite: POR_PAGINA,
    offset: (e.pagina - 1) * POR_PAGINA,
  };
  const q = useQuery({
    queryKey: ["entre-casos-cruzar", versao, params],
    queryFn: () => api.get<CruzamentoEntreCasos>("/entre-casos", params),
    enabled: cruzar && cruzamento,
    staleTime: Infinity,
    retry: false,
    placeholderData: keepPreviousData,
  });
  const r = cruzar ? q.data : undefined;
  // Descartar ou ignorar encurta a lista: a página que ficou além do fim volta para a última.
  const alem = !!r && r.offset > 0 && r.offset >= r.total;
  const ultima = r ? Math.max(1, Math.ceil(r.total / POR_PAGINA)) : 1;
  useEffect(() => {
    if (alem) setSp((p) => comEscolhas(p, { pagina: ultima }), { replace: true });
  }, [alem, ultima, setSp]);
  const nomeDoFoco = participantes.find((c) => c.slug === foco)?.nome;
  // as visões por par não têm páginas nem provas
  const porPar = e.ver === "matriz" || e.ver === "ligacoes";
  // nelas, um par pode ter em comum o que o cruzamento de todos oculta
  const vazio = !!r && (porPar ? !r.matriz?.length : r.chaves.length === 0);
  /** Da matriz (ou das ligações) para a tabela só com aqueles dois casos; o par que é o conjunto inteiro é o mesmo que todos. */
  const escolherPar = (par: string[], tipo?: string) =>
    mudar({
      casos: par.length === participantes.length ? [] : par,
      fora: [],
      chave: null,
      ver: "chaves",
      ...(tipo ? { tipos: [tipo] } : {}),
    });

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <Cabecalho titulo="Cruzamento entre casos" sub="O que os seus casos têm em comum, com as provas.">
        <button
          type="button"
          className="btn text-xs"
          disabled={!cruzar}
          title={cruzar ? "Baixa em XLSX o que você confirmou, com as provas" : "São precisos pelo menos dois casos participando"}
          onClick={() => setVerPlanilha(true)}
        >
          <Download className="size-3.5" /> Baixar planilha
        </button>
        <button type="button" className="btn text-xs" onClick={() => setVerDescartados(true)}>
          <CircleX className="size-3.5" /> Descartados
        </button>
        {admin && (
          <button type="button" className="btn text-xs" onClick={() => setVerIgnorados(true)}>
            <Ban className="size-3.5" /> Chaves ignoradas
          </button>
        )}
      </Cabecalho>
      {casosQ.isLoading ? (
        <Carregando />
      ) : casosQ.error ? (
        <div className="p-4">
          <Erro erro={casosQ.error} />
        </div>
      ) : (
        <>
          <div className="flex flex-none flex-wrap items-center gap-2 border-b border-border px-4 py-2">
            {/* as provas abertas são lidas de novo só se o analista clicar: cada leitura vai para a auditoria */}
            <SeletorCasos casos={casos} escolhidos={escolhidos} onChange={(v) => mudar({ casos: v, fora: [], chave: null })} />
            <form
              className="flex min-w-0 flex-[0_1_28rem] gap-2"
              onSubmit={(ev) => {
                ev.preventDefault();
                if (texto.trim()) mudar({ chave: texto.trim(), ver: "chaves" });
              }}
            >
              <input
                className="input min-w-0 flex-1 py-1.5 text-sm"
                aria-label="Onde aparece"
                placeholder="Onde aparece: número, CPF, placa, arquivo…"
                title="Número, CPF, e-mail, placa, IMEI, grupo ou arquivo. Para arquivo, o SHA-256; para grupo, o identificador que termina em @g.us. Valor ambíguo: escreva tipo:valor, como cpf:000…"
                maxLength={600}
                value={texto}
                disabled={!cruzar}
                onChange={(ev) => setTexto(ev.target.value)}
              />
              <button className="btn btn-primary text-xs" disabled={!cruzar || !texto.trim()}>
                <Search className="size-3.5" /> Procurar
              </button>
            </form>
            <span className="ml-auto flex items-center gap-1.5 text-xs text-muted" title={AVISO}>
              <TriangleAlert className="size-3.5 flex-none text-warn" /> coincidência não prova relação
            </span>
          </div>
          {!cruzar ? (
            <div className="min-h-0 flex-1 overflow-y-auto p-4">
              <SemOQueCruzar casos={casos} seletor />
            </div>
          ) : (
            <div className="flex min-h-0 flex-1">
              {cruzamento && <Filtros e={e} r={r} mudar={mudar} />}
              <div className="flex min-w-0 flex-1 flex-col">
                <div className="flex flex-none flex-wrap items-center gap-1 border-b border-border px-3 py-1">
                  {ABAS.map((a) => (
                    <button
                      key={a.valor}
                      type="button"
                      aria-pressed={e.ver === a.valor}
                      onClick={() => mudar({ ver: a.valor })}
                      className={clsx("btn btn-ghost py-1 text-xs", e.ver === a.valor ? "bg-surface-3 text-accent" : "text-muted")}
                    >
                      {a.rotulo}
                    </button>
                  ))}
                  {cruzamento && r && (
                    <span className="ml-auto text-xs text-muted" role="status">
                      {plural(r.total, "chave em comum", "chaves em comum")}
                      {nomeDoFoco && ` entre ${nomeDoFoco} e os outros`}
                    </span>
                  )}
                </div>
                {e.ver === "mensagens" ? (
                  <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4">
                    <Mensagens casos={comparados} estado={comparando} onEstado={setComparando} />
                  </div>
                ) : (
                  <>
                    <div className={clsx("flex min-h-0 flex-col", e.chave && !porPar ? "flex-[9_1_0]" : "flex-1")}>
                      {r && textosDeAviso(r).length > 0 && (
                        <div className="flex-none border-b border-warn/40 px-3 py-1">
                          {textosDeAviso(r).map((t) => (
                            <div key={t} role="status" className="flex items-start gap-1.5 text-xs">
                              <TriangleAlert className="mt-0.5 size-3.5 flex-none text-warn" /> {t}
                            </div>
                          ))}
                        </div>
                      )}
                      <div className="min-h-0 flex-1 overflow-auto">
                        {q.isLoading ? (
                          <Carregando texto="Cruzando os casos…" />
                        ) : q.error ? (
                          <div className="p-4">
                            <Erro erro={q.error} />
                          </div>
                        ) : r && vazio ? (
                          <Vazio titulo="Nada em comum com esses filtros">
                            {!e.forcas.includes("fraca") && r.totais.fraca > 0 && "Há coincidências fracas: marque Fraca para vê-las."}
                          </Vazio>
                        ) : (
                          r &&
                          (e.ver === "matriz" ? (
                            <Matriz r={r} casos={casos} foco={foco} onPar={escolherPar} />
                          ) : e.ver === "ligacoes" ? (
                            <Ligacoes
                              r={r}
                              casos={casos}
                              foco={foco}
                              onPar={escolherPar}
                              onCaso={(slug) => mudar({ casos: [slug], fora: [], chave: null, ver: "chaves" })}
                            />
                          ) : e.ver === "tempo" ? (
                            <LinhaTempo r={r} casos={casos} e={e} mudar={mudar} />
                          ) : (
                            <Tabela r={r} casos={casos} e={e} mudar={mudar} />
                          ))
                        )}
                      </div>
                      {!porPar && r && r.total > POR_PAGINA && (
                        <nav className="flex flex-none items-center justify-center gap-3 border-t border-border py-1 text-xs" aria-label="Páginas">
                          <button type="button" className="btn py-1 text-xs" disabled={e.pagina <= 1} onClick={() => mudar({ pagina: e.pagina - 1 })}>
                            Anterior
                          </button>
                          <span className="tabular-nums text-muted">
                            {num(r.offset + 1)}–{num(Math.min(r.offset + POR_PAGINA, r.total))} de {num(r.total)}
                          </span>
                          <button
                            type="button"
                            className="btn py-1 text-xs"
                            disabled={r.offset + POR_PAGINA >= r.total}
                            onClick={() => mudar({ pagina: e.pagina + 1 })}
                          >
                            Próxima
                          </button>
                        </nav>
                      )}
                    </div>
                    {!porPar && (
                      <Provas
                        consulta={e.chave ? { chave: e.chave, casos: escolha, sugestoes: e.sugestoes, versao } : null}
                        escrita={new Set(casos.filter((c) => c.nivel === "escrita").map((c) => c.slug))}
                        admin={admin}
                        onFechar={() => mudar({ chave: null })}
                      />
                    )}
                  </>
                )}
              </div>
            </div>
          )}
        </>
      )}
      {verDescartados && (
        <Descartados
          onAbrir={
            cruzar
              ? (chave) => {
                  setVerDescartados(false);
                  mudar({ chave, ver: "chaves" });
                }
              : undefined
          }
          onClose={() => setVerDescartados(false)}
        />
      )}
      {verIgnorados && <Ignorados onClose={() => setVerIgnorados(false)} />}
      {verPlanilha && cruzar && <Planilha casos={escolha} nomes={comparados.map((c) => c.nome)} onClose={() => setVerPlanilha(false)} />}
    </div>
  );
}
