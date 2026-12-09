// Administração → Produtos (análise por IA, síntese, vozes, decisões, PIX) e Dados (navegador de qualquer
// tabela do caso). Consultar é livre para o admin; alterar exige o modo administrador e passa pelo registro
// de operações (instantâneo + desfazer).

import clsx from "clsx";
import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, Eraser, Pencil, RotateCcw, Search, Trash2 } from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { api } from "@/api/client";
import type { PaginaDados as Pagina, ResultadoAcao, TabelaDados as InfoTabela } from "@/api/types";
import { ConfirmarAcao, useAcaoAdmin } from "@/components/AdminAcoes";
import { useModoAdmin, type OpcoesAcao } from "@/components/ModoAdmin";
import { Carregando, Vazio } from "@/components/ui";
import { num } from "@/lib/format";

type Valor = string | number | null | { blob: number };
type Linha = Record<string, Valor>;

/** Confirmação genérica: monta o corpo com motivo/sem rastro e chama a rota com "forçar" quando preciso. */
function useConfirmar() {
  const acao = useAcaoAdmin();
  const { ativo, pedirAtivacao } = useModoAdmin();
  const [pedido, setPedido] = useState<{
    titulo: string;
    texto: ReactNode;
    botao: string;
    perigo?: boolean;
    digitar?: string;
    rota: string;
    corpo?: Record<string, unknown>;
    msg: string;
    metodo?: "post" | "patch";
    extra?: ReactNode;
  } | null>(null);
  const abrir = (p: NonNullable<typeof pedido>) => (ativo ? setPedido(p) : pedirAtivacao());
  const modal = pedido && (
    <ConfirmarAcao
      titulo={pedido.titulo}
      texto={pedido.texto}
      botao={pedido.botao}
      perigo={pedido.perigo}
      digitar={pedido.digitar}
      onClose={() => setPedido(null)}
      onConfirmar={async (o: OpcoesAcao) => {
        const f = pedido.metodo === "patch" ? api.patch : api.post;
        await acao((forcar) => f<ResultadoAcao>(pedido.rota, { ...pedido.corpo, ...o, forcar }), pedido.msg);
      }}
    >
      {pedido.extra}
    </ConfirmarAcao>
  );
  return { abrir, modal };
}

// ─── Produtos da análise ─────────────────────────────────────────────────────

function Cartao({ titulo, sub, children }: { titulo: string; sub: string; children: ReactNode }) {
  return (
    <div className="card p-4">
      <div className="font-medium">{titulo}</div>
      <div className="mb-3 mt-0.5 text-xs text-muted">{sub}</div>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </div>
  );
}

function CampoConversa({ valor, onChange }: { valor: string; onChange: (v: string) => void }) {
  return (
    <input
      className="input w-44 py-1 text-xs"
      placeholder="nº da conversa (vazio = caso)"
      value={valor}
      onChange={(e) => onChange(e.target.value.replace(/\D/g, ""))}
    />
  );
}

const DECISOES: { tabela: string; rotulo: string }[] = [
  { tabela: "entidade_ids", rotulo: "Identificadores de pessoas" },
  { tabela: "resolucoes", rotulo: "Resoluções de identidade" },
  { tabela: "voz_sugestoes", rotulo: "Sugestões de voz" },
  { tabela: "fatos", rotulo: "Fatos da síntese" },
  { tabela: "fios", rotulo: "Fios (pendências das conversas)" },
];

export function ProdutosTab() {
  const { abrir, modal } = useConfirmar();
  const [convAnalise, setConvAnalise] = useState("");
  const [convSintese, setConvSintese] = useState("");
  const [comResultados, setComResultados] = useState(false);
  const [comVetores, setComVetores] = useState(false);
  const analises = useQuery({ queryKey: ["admin-dados", "analises"], queryFn: () => api.get<Pagina>("/admin/dados/analises", { limit: 200 }) });
  const pix = useQuery({ queryKey: ["admin-dados", "pix_importacoes"], queryFn: () => api.get<Pagina>("/admin/dados/pix_importacoes", { limit: 200 }) });
  const onde = (c: string) => (c ? `da conversa #${c}` : "de todo o caso");
  const escopo = (c: string) => ({ conversa_id: c ? Number(c) : null });

  return (
    <div className="space-y-4">
      <div className="text-xs text-muted">
        Apaga ou reabre o que a análise produziu. O acervo (áudios e transcrições) não é tocado; o que sair pode ser refeito rodando a tarefa de novo, e cada
        ação pode ser desfeita em Operações.
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Cartao titulo="Análise por IA" sub="Itens (resumo, relevância, categorias), menções, memória das conversas e blocos.">
          <CampoConversa valor={convAnalise} onChange={setConvAnalise} />
          <button
            className="btn text-xs text-danger"
            onClick={() =>
              abrir({
                titulo: `Zerar a análise por IA ${onde(convAnalise)}`,
                texto: (
                  <>
                    Apaga o resultado da IA {onde(convAnalise)}. {convAnalise ? "O histórico das execuções fica." : "As execuções também saem do histórico."}
                  </>
                ),
                botao: "Zerar análise",
                perigo: true,
                digitar: convAnalise ? undefined : "zerar",
                rota: "/admin/produtos/analise/zerar",
                corpo: escopo(convAnalise),
                msg: "Análise por IA zerada.",
              })
            }
          >
            <Eraser className="size-3.5" /> Zerar análise
          </button>
        </Cartao>

        <Cartao titulo="Síntese" sub="Fatos, dossiês e fios; no caso inteiro, também os temas e o cache de pedidos à IA.">
          <CampoConversa valor={convSintese} onChange={setConvSintese} />
          <button
            className="btn text-xs text-danger"
            onClick={() =>
              abrir({
                titulo: `Zerar a síntese ${onde(convSintese)}`,
                texto: <>Apaga a síntese {onde(convSintese)}, inclusive fatos e fios já decididos pelo analista.</>,
                botao: "Zerar síntese",
                perigo: true,
                digitar: convSintese ? undefined : "zerar",
                rota: "/admin/produtos/sintese/zerar",
                corpo: escopo(convSintese),
                msg: "Síntese zerada.",
              })
            }
          >
            <Eraser className="size-3.5" /> Zerar síntese
          </button>
        </Cartao>

        <Cartao titulo="Vozes" sub="Vozes, vínculos com os áudios, exclusões, separações e sugestões (inclusive as confirmadas).">
          <label className="flex items-center gap-1.5 text-xs text-muted">
            <input type="checkbox" checked={comVetores} onChange={(e) => setComVetores(e.target.checked)} />
            também as impressões de voz (recalcular leva horas)
          </label>
          <button
            className="btn text-xs text-danger"
            onClick={() =>
              abrir({
                titulo: "Zerar o agrupamento de vozes",
                texto: <>Apaga todas as vozes e o que o analista decidiu sobre elas{comVetores ? ", e as impressões de voz de cada áudio" : ""}.</>,
                botao: "Zerar vozes",
                perigo: true,
                digitar: "zerar",
                rota: "/admin/produtos/vozes/zerar",
                corpo: { com_vetores: comVetores },
                msg: "Vozes zeradas.",
              })
            }
          >
            <Eraser className="size-3.5" /> Zerar vozes
          </button>
        </Cartao>

        <Cartao titulo="Reabrir decisões" sub="Volta confirmações e descartes do analista a pendentes (a sugestão continua lá).">
          {DECISOES.map((d) => (
            <button
              key={d.tabela}
              className="btn text-xs"
              onClick={() =>
                abrir({
                  titulo: `Reabrir: ${d.rotulo.toLowerCase()}`,
                  texto: <>Todas as decisões já tomadas em “{d.rotulo}” voltam a pendentes. Para reabrir só algumas, use a aba Dados.</>,
                  botao: "Reabrir decisões",
                  rota: `/admin/produtos/decisoes/${d.tabela}/reabrir`,
                  msg: "Decisões reabertas.",
                })
              }
            >
              <RotateCcw className="size-3.5" /> {d.rotulo}
            </button>
          ))}
        </Cartao>
      </div>

      <div className="card overflow-hidden">
        <div className="flex items-center gap-3 border-b border-border px-4 py-2.5">
          <div className="font-medium">Execuções da análise por IA</div>
          <label className="ml-auto flex items-center gap-1.5 text-xs text-muted">
            <input type="checkbox" checked={comResultados} onChange={(e) => setComResultados(e.target.checked)} />
            apagar também os resultados gravados pela execução
          </label>
        </div>
        {analises.isLoading ? (
          <Carregando />
        ) : !analises.data?.linhas.length ? (
          <Vazio titulo="Nenhuma execução registrada" />
        ) : (
          <TabelaSimples
            linhas={analises.data.linhas}
            colunas={["id", "iniciado_em", "estado", "modelo", "blocos", "blocos_falha"]}
            acao={(l) =>
              abrir({
                titulo: `Apagar a execução #${l.id}`,
                texto: comResultados ? (
                  <>Apaga a execução e os itens, menções e memórias que ela gravou (o que outra execução regravou depois fica).</>
                ) : (
                  <>Apaga só o registro da execução e seus blocos; os resultados ficam, sem a referência.</>
                ),
                botao: "Apagar execução",
                perigo: true,
                rota: `/admin/produtos/analises/${l.id}/apagar`,
                corpo: { com_resultados: comResultados },
                msg: `Execução #${l.id} apagada.`,
              })
            }
          />
        )}
      </div>

      <div className="card overflow-hidden">
        <div className="border-b border-border px-4 py-2.5 font-medium">Importações de consultas PIX</div>
        {pix.isLoading ? (
          <Carregando />
        ) : !pix.data?.linhas.length ? (
          <Vazio titulo="Nenhuma consulta PIX importada" />
        ) : (
          <TabelaSimples
            linhas={pix.data.linhas}
            colunas={["id", "arquivo", "registros", "importado_em", "importado_por"]}
            acao={(l) =>
              abrir({
                titulo: `Desfazer a importação PIX #${l.id}`,
                texto: (
                  <>
                    As chaves de <span className="font-mono">{String(l.arquivo)}</span> saem, e a titularidade passa a vir só das outras importações. Titulares
                    já escolhidos e sugestões aceitas não mudam.
                  </>
                ),
                botao: "Desfazer importação",
                perigo: true,
                rota: `/admin/produtos/pix/importacoes/${l.id}/apagar`,
                msg: `Importação PIX #${l.id} desfeita.`,
              })
            }
          />
        )}
      </div>
      {modal}
    </div>
  );
}

function TabelaSimples({ linhas, colunas, acao }: { linhas: Linha[]; colunas: string[]; acao: (l: Linha) => void }) {
  return (
    <table className="w-full text-sm">
      <thead className="bg-surface-2/60 text-left">
        <tr className="[&>th]:label [&>th]:px-3 [&>th]:py-2">
          {colunas.map((c) => (
            <th key={c}>{c}</th>
          ))}
          <th />
        </tr>
      </thead>
      <tbody>
        {linhas.map((l, i) => (
          <tr key={i} className="border-t border-border/60 [&>td]:px-3 [&>td]:py-1.5">
            {colunas.map((c) => (
              <td key={c} className="max-w-72 truncate font-mono text-xs">
                {texto(l[c])}
              </td>
            ))}
            <td className="text-right">
              <button className="btn btn-ghost text-xs text-danger" onClick={() => acao(l)}>
                <Trash2 className="size-3.5" />
              </button>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

// ─── Navegador de dados ──────────────────────────────────────────────────────

const POR_PAGINA = 100;

function texto(v: Valor | undefined): string {
  if (v == null) return "";
  if (typeof v === "object") return `‹BLOB ${num(v.blob)} bytes›`;
  return String(v);
}

const chaveDe = (l: Linha, pk: string[]) => Object.fromEntries(pk.map((c) => [c, l[c]]));
const idChave = (l: Linha, pk: string[]) => JSON.stringify(pk.map((c) => l[c]));

function EditarLinha({ tabela, pk, linha, onClose }: { tabela: string; pk: string[]; linha: Linha; onClose: () => void }) {
  const [edit, setEdit] = useState<Record<string, string>>({});
  const acao = useAcaoAdmin();
  const mudancas: Record<string, string | number | null> = {};
  for (const [k, v] of Object.entries(edit)) {
    const orig = linha[k];
    if (v === texto(orig)) continue;
    mudancas[k] = v === "" ? null : typeof orig === "number" && v.trim() !== "" && !isNaN(Number(v)) ? Number(v) : v;
  }
  const n = Object.keys(mudancas).length;
  const truncado = (v: Valor) => typeof v === "string" && /… \(\+\d+ caracteres\)$/.test(v);
  return (
    <ConfirmarAcao
      titulo={`Editar ${tabela} ${JSON.stringify(chaveDe(linha, pk))}`}
      texto={
        <span className="text-muted">
          Valores como estão no banco; campo vazio grava nulo. A chave e os BLOBs não se editam aqui.
          {tabela === "audios" && " A transcrição vira a versão manual em uso (a do IPED fica guardada)."}
          {tabela === "llm_itens" && " As categorias (lista JSON) mantêm o índice de categorias em dia."}
        </span>
      }
      botao={n ? `Salvar ${n} alteração(ões)` : "Nada alterado"}
      pronto={n > 0}
      onClose={onClose}
      onConfirmar={async (o) => {
        await acao(
          (forcar) => api.patch(`/admin/dados/${tabela}`, { ...o, forcar, chave: chaveDe(linha, pk), campos: mudancas }),
          `${tabela}: linha atualizada.`,
        );
      }}
    >
      <div className="grid max-h-[50vh] grid-cols-[auto_1fr] items-center gap-x-3 gap-y-1.5 overflow-y-auto pr-1">
        {Object.keys(linha).map((k) => {
          const v0 = linha[k];
          const ro = pk.includes(k) || k === "rowid" || (v0 !== null && typeof v0 === "object") || truncado(v0);
          const v = edit[k] ?? texto(v0);
          return (
            <label key={k} className="contents">
              <span className={clsx("font-mono text-[0.6875rem]", k in mudancas ? "text-danger" : "text-muted")}>{k}</span>
              {v.length > 60 && !ro ? (
                <textarea className="input min-h-16 w-full font-mono text-xs" value={v} onChange={(e) => setEdit({ ...edit, [k]: e.target.value })} />
              ) : (
                <input
                  className={clsx("input w-full py-1 font-mono text-xs", ro && "opacity-60")}
                  disabled={ro}
                  value={v}
                  placeholder="nulo"
                  title={truncado(v0) ? "Texto longo demais para editar aqui" : undefined}
                  onChange={(e) => setEdit({ ...edit, [k]: e.target.value })}
                />
              )}
            </label>
          );
        })}
      </div>
    </ConfirmarAcao>
  );
}

export function DadosTab() {
  const { abrir, modal } = useConfirmar();
  const { ativo, pedirAtivacao } = useModoAdmin();
  const tabelas = useQuery({ queryKey: ["admin-dados"], queryFn: () => api.get<InfoTabela[]>("/admin/dados") });
  const [tabela, setTabela] = useState("audios");
  const [campo, setCampo] = useState("");
  const [valor, setValor] = useState("");
  const [busca, setBusca] = useState("");
  const [filtro, setFiltro] = useState({ campo: "", valor: "", busca: "" });
  const [offset, setOffset] = useState(0);
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [editando, setEditando] = useState<Linha | null>(null);

  useEffect(() => {
    setCampo("");
    setValor("");
    setBusca("");
    setFiltro({ campo: "", valor: "", busca: "" });
    setOffset(0);
    setSel(new Set());
  }, [tabela]);

  const params = { campo: filtro.campo || undefined, valor: filtro.campo ? filtro.valor : undefined, busca: filtro.busca || undefined };
  const pagina = useQuery({
    queryKey: ["admin-dados", tabela, filtro, offset],
    queryFn: () => api.get<Pagina>(`/admin/dados/${tabela}`, { ...params, offset, limit: POR_PAGINA }),
  });
  const info = tabelas.data?.find((t) => t.tabela === tabela);
  const grupos = useMemo(() => {
    const g: Record<string, InfoTabela[]> = {};
    for (const t of tabelas.data ?? []) (g[t.grupo] ??= []).push(t);
    return g;
  }, [tabelas.data]);

  const pk = pagina.data?.pk ?? info?.pk ?? [];
  const linhas = pagina.data?.linhas ?? [];
  const total = pagina.data?.total ?? 0;
  const colunas = linhas.length ? Object.keys(linhas[0]) : (info?.colunas ?? []);
  const selecionadas = linhas.filter((l) => sel.has(idChave(l, pk)));
  const filtrado = !!(filtro.campo || filtro.busca);

  const apagarSelecionadas = () =>
    abrir({
      titulo: `Apagar ${selecionadas.length} linha(s) de ${tabela}`,
      texto: <>Apaga as linhas marcadas e tudo o que depende delas nas outras tabelas (cascata). Pode ser desfeito em Operações.</>,
      botao: "Apagar",
      perigo: true,
      rota: `/admin/dados/${tabela}/apagar`,
      corpo: { chaves: selecionadas.map((l) => chaveDe(l, pk)) },
      msg: `${selecionadas.length} linha(s) apagada(s).`,
    });
  const apagarFiltro = () =>
    abrir({
      titulo: `Apagar ${filtrado ? "as" : "todas as"} ${num(total)} linha(s) de ${tabela}${filtrado ? " do filtro" : ""}`,
      texto: (
        <>
          Apaga {filtrado ? "todas as linhas que atendem ao filtro atual" : <b>a tabela inteira</b>} e tudo o que depende delas.
          {tabela === "auditoria" && " Por padrão fica uma linha registrando a remoção; marque “sem rastro” para não deixar nenhuma."}
        </>
      ),
      botao: "Apagar",
      perigo: true,
      digitar: String(total),
      rota: `/admin/dados/${tabela}/apagar`,
      corpo: { todas_do_filtro: true, ...params },
      msg: `${num(total)} linha(s) apagada(s).`,
    });

  return (
    <div className="flex min-h-[60vh] gap-4">
      <aside className="w-56 shrink-0 space-y-3 overflow-y-auto text-sm">
        {tabelas.isLoading && <Carregando />}
        {Object.entries(grupos).map(([g, ts]) => (
          <div key={g}>
            <div className="label mb-1 px-2">{g}</div>
            {ts.map((t) => (
              <button
                key={t.tabela}
                className={clsx(
                  "flex w-full items-center justify-between rounded-lg px-2 py-1 text-left font-mono text-xs",
                  t.tabela === tabela ? "bg-accent-soft text-accent" : "text-muted hover:bg-surface-2 hover:text-text",
                )}
                onClick={() => setTabela(t.tabela)}
              >
                <span className="truncate">{t.tabela}</span>
                <span className="text-[0.625rem] text-faint">{num(t.linhas)}</span>
              </button>
            ))}
          </div>
        ))}
      </aside>

      <section className="min-w-0 flex-1">
        <form
          className="mb-3 flex flex-wrap items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            setFiltro({ campo, valor, busca });
            setOffset(0);
            setSel(new Set());
          }}
        >
          <select className="input py-1 text-xs" value={campo} onChange={(e) => setCampo(e.target.value)}>
            <option value="">— coluna —</option>
            {(info?.colunas ?? []).map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
          {campo && <input className="input w-40 py-1 text-xs" placeholder="= valor (vazio = nulo)" value={valor} onChange={(e) => setValor(e.target.value)} />}
          <input className="input w-56 py-1 text-xs" placeholder="contém (qualquer coluna)" value={busca} onChange={(e) => setBusca(e.target.value)} />
          <button className="btn text-xs">
            <Search className="size-3.5" /> Filtrar
          </button>
          <div className="flex-1" />
          <button className="btn text-xs text-danger" disabled={!selecionadas.length} onClick={(e) => (e.preventDefault(), apagarSelecionadas())}>
            <Trash2 className="size-3.5" /> Apagar marcadas ({selecionadas.length})
          </button>
          <button className="btn text-xs text-danger" disabled={!total} onClick={(e) => (e.preventDefault(), apagarFiltro())}>
            <Trash2 className="size-3.5" /> {filtrado ? `Apagar as ${num(total)} do filtro` : "Apagar tudo"}
          </button>
        </form>

        {pagina.isLoading ? (
          <Carregando />
        ) : pagina.isError ? (
          <div className="text-sm text-danger">{(pagina.error as Error).message}</div>
        ) : !linhas.length ? (
          <Vazio titulo={filtrado ? "Nenhuma linha atende ao filtro" : "Tabela vazia"} />
        ) : (
          <div className="card overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="bg-surface-2/60 text-left">
                <tr className="[&>th]:px-2 [&>th]:py-2 [&>th]:font-mono [&>th]:text-[0.6875rem] [&>th]:font-medium [&>th]:text-muted">
                  <th>
                    <input
                      type="checkbox"
                      checked={selecionadas.length === linhas.length}
                      onChange={(e) => setSel(e.target.checked ? new Set(linhas.map((l) => idChave(l, pk))) : new Set())}
                    />
                  </th>
                  <th />
                  {colunas.map((c) => (
                    <th key={c} className={clsx(pk.includes(c) && "text-accent")}>
                      {c}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {linhas.map((l) => {
                  const k = idChave(l, pk);
                  return (
                    <tr key={k} className={clsx("border-t border-border/60 [&>td]:px-2 [&>td]:py-1", sel.has(k) && "bg-danger/5")}>
                      <td>
                        <input
                          type="checkbox"
                          checked={sel.has(k)}
                          onChange={(e) => {
                            const s = new Set(sel);
                            if (e.target.checked) s.add(k);
                            else s.delete(k);
                            setSel(s);
                          }}
                        />
                      </td>
                      <td>
                        <button className="text-faint hover:text-text" title="Editar" onClick={() => (ativo ? setEditando(l) : pedirAtivacao())}>
                          <Pencil className="size-3.5" />
                        </button>
                      </td>
                      {colunas.map((c) => (
                        <td key={c} className={clsx("max-w-64 truncate font-mono", l[c] == null && "text-faint")} title={texto(l[c])}>
                          {l[c] == null ? "nulo" : texto(l[c])}
                        </td>
                      ))}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        {total > POR_PAGINA && (
          <div className="mt-2 flex items-center justify-end gap-2 text-xs text-muted">
            {num(offset + 1)}–{num(Math.min(offset + POR_PAGINA, total))} de {num(total)}
            <button className="btn btn-ghost p-1" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - POR_PAGINA))}>
              <ChevronLeft className="size-4" />
            </button>
            <button className="btn btn-ghost p-1" disabled={offset + POR_PAGINA >= total} onClick={() => setOffset(offset + POR_PAGINA)}>
              <ChevronRight className="size-4" />
            </button>
          </div>
        )}
        {pagina.data && selecionadas.length > 0 && selecionadas.length < linhas.length && (
          <div className="mt-2 text-xs text-faint">A seleção vale só para esta página; para apagar tudo o que o filtro traz, use “Apagar as N do filtro”.</div>
        )}
      </section>
      {editando && <EditarLinha tabela={tabela} pk={pk} linha={editando} onClose={() => setEditando(null)} />}
      {modal}
    </div>
  );
}
