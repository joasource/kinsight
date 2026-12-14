// Administração → Dados (navegador de qualquer tabela do caso). Consultar é livre para o admin; alterar exige
// o modo administrador e passa pelo registro de operações (instantâneo + desfazer).

import clsx from "clsx";
import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, Pencil, Search, Trash2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api } from "@/api/client";
import type { PaginaDados as Pagina, TabelaDados as InfoTabela } from "@/api/types";
import { ConfirmarAcao, useAcaoAdmin } from "@/components/AdminAcoes";
import { useConfirmar } from "./admin/confirmar";
import { useModoAdmin } from "@/components/ModoAdmin";
import { Carregando, Vazio } from "@/components/ui";
import { num } from "@/lib/format";

type Valor = string | number | null | { blob: number };
type Linha = Record<string, Valor>;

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
