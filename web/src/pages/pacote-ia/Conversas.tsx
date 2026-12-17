import { useQuery } from "@tanstack/react-query";
import { useVirtualizer } from "@tanstack/react-virtual";
import { ArrowDown, ArrowUp, ArrowUpDown } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/api/client";
import type { ConversaMarkdown, OpcoesMarkdown } from "@/api/types";
import { Carregando, Erro } from "@/components/ui";
import { num } from "@/lib/format";
import type { Selecao } from "./tipos";

const ROTULO_CATEGORIA: Record<string, string> = {
  emails: "E-mail",
  arquivos: "Arquivos",
  fotos: "Fotos",
  notas: "Notas",
  calendario: "Calendário",
  atividade: "Atividade",
};

/** O que aparece na coluna Tipo: diálogo individual ou grupo, ou o acervo de onde vem (e-mail, arquivos, fotos…). */
export function rotuloTipo(c: ConversaMarkdown): string {
  return c.categoria === "conversa" ? (c.tipo === "grupo" ? "Grupo" : "Individual") : (ROTULO_CATEGORIA[c.categoria] ?? c.categoria);
}

type Coluna = "marcada" | "nome" | "conta" | "tipo" | "fonte" | "itens" | "relevantes" | "periodo";
type Ordem = { col: Coluna; asc: boolean };
type Marcacao = "todas" | "marcadas" | "nao";

const GRADE = "1.75rem minmax(11rem,2.2fr) minmax(7rem,1.2fr) 6.25rem 4.75rem 5rem minmax(10.5rem,1.2fr)";
const GRADE_FONTE = "1.75rem minmax(11rem,2.2fr) minmax(7rem,1.2fr) 6.25rem minmax(5rem,0.8fr) 4.75rem 5rem minmax(10.5rem,1.2fr)";

function dia(iso: string | null): string {
  if (!iso) return "";
  const [a, m, d] = iso.slice(0, 10).split("-");
  return `${d}/${m}/${a}`;
}

/** Lista única das conversas, no estilo planilha: cada coluna ordena ao clicar no título e filtra pela caixa logo abaixo. A marcação é a seleção. */
export function Conversas({ sel, mudar, opcoes }: { sel: Selecao; mudar: (p: Partial<Selecao>) => void; opcoes: OpcoesMarkdown | undefined }) {
  const lista = useQuery({ queryKey: ["markdown-conversas"], queryFn: () => api.get<{ itens: ConversaMarkdown[] }>("/markdown/conversas") });
  const itens = useMemo(() => lista.data?.itens ?? [], [lista.data]);
  const fontes = opcoes?.fontes ?? [];
  const comFonte = fontes.length > 1;
  const rotuloFonte = (c: ConversaMarkdown) => c.fontes.map((id) => fontes.find((f) => f.id === id)?.rotulo ?? `#${id}`).join(", ");

  const [fNome, setFNome] = useState("");
  const [fConta, setFConta] = useState("");
  const [fTipo, setFTipo] = useState("");
  const [fFonte, setFFonte] = useState("");
  const [fItens, setFItens] = useState("");
  const [fRel, setFRel] = useState("");
  const [fMarca, setFMarca] = useState<Marcacao>("todas");
  const [ordem, setOrdem] = useState<Ordem>({ col: "nome", asc: true });
  const marcadas = useMemo(() => new Set(sel.conversas), [sel.conversas]);

  // Ao abrir, valem todas as conversas de diálogo (o que o pacote levava sem marcar nada); um modelo antigo, que listava acervos,
  // marca também as linhas desses acervos. Depois que o analista esvazia a seleção, ela fica vazia.
  const esvaziou = useRef(false);
  useEffect(() => {
    if (!itens.length || sel.conversas.length || esvaziou.current) return;
    const cats = new Set(["conversa", ...sel.acervos]);
    mudar({ conversas: itens.filter((c) => cats.has(c.categoria)).map((c) => c.id) });
  }, [itens, sel.conversas.length, sel.acervos, mudar]);
  const definir = (ids: number[]) => {
    esvaziou.current = ids.length === 0;
    mudar({ conversas: ids });
  };

  const contas = useMemo(() => [...new Set(itens.map((c) => c.conta ?? "").filter(Boolean))].sort((a, b) => a.localeCompare(b, "pt")), [itens]);
  const tipos = useMemo(() => [...new Set(itens.map(rotuloTipo))].sort((a, b) => a.localeCompare(b, "pt")), [itens]);
  const fontesUsadas = useMemo(() => [...new Set(itens.map(rotuloFonte))].sort((a, b) => a.localeCompare(b, "pt")), [itens, fontes]); // eslint-disable-line react-hooks/exhaustive-deps

  const visiveis = useMemo(() => {
    const q = fNome.trim().toLowerCase();
    const minI = fItens === "" ? null : Number(fItens);
    const minR = fRel === "" ? null : Number(fRel);
    const f = itens.filter(
      (c) =>
        (!q || c.nome.toLowerCase().includes(q)) &&
        (!fConta || (c.conta ?? "") === fConta) &&
        (!fTipo || rotuloTipo(c) === fTipo) &&
        (!fFonte || rotuloFonte(c) === fFonte) &&
        (minI === null || Number.isNaN(minI) || c.itens >= minI) &&
        (minR === null || Number.isNaN(minR) || c.relevantes >= minR) &&
        (fMarca === "todas" || (fMarca === "marcadas") === marcadas.has(c.id)),
    );
    const chave = (c: ConversaMarkdown): string | number => {
      switch (ordem.col) {
        case "marcada":
          return marcadas.has(c.id) ? 0 : 1;
        case "nome":
          return c.nome.toLowerCase();
        case "conta":
          return (c.conta ?? "").toLowerCase();
        case "tipo":
          return rotuloTipo(c);
        case "fonte":
          return rotuloFonte(c);
        case "itens":
          return c.itens;
        case "relevantes":
          return c.relevantes;
        case "periodo":
          return c.inicio ?? "";
      }
    };
    // vazio sempre no fim; empate pelo id, para a ordem não mudar de uma vez para outra
    return f.sort((a, b) => {
      const x = chave(a);
      const y = chave(b);
      const vazioX = x === "";
      const vazioY = y === "";
      if (vazioX !== vazioY) return vazioX ? 1 : -1;
      const r = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y), "pt", { numeric: true });
      return (ordem.asc ? r : -r) || a.id - b.id;
    });
  }, [itens, fNome, fConta, fTipo, fFonte, fItens, fRel, fMarca, ordem, marcadas, fontes]); // eslint-disable-line react-hooks/exhaustive-deps

  const rolagem = useRef<HTMLDivElement>(null);
  const virtual = useVirtualizer({ count: visiveis.length, getScrollElement: () => rolagem.current, estimateSize: () => 32, overscan: 12 });
  const grade = comFonte ? GRADE_FONTE : GRADE;
  const largura = comFonte ? "58rem" : "52rem";
  const marcadasVisiveis = visiveis.filter((c) => marcadas.has(c.id)).length;
  const todasMarcadas = visiveis.length > 0 && marcadasVisiveis === visiveis.length;
  const filtrando = !!(fNome || fConta || fTipo || fFonte || fItens || fRel || fMarca !== "todas");
  const limparFiltros = () => {
    setFNome("");
    setFConta("");
    setFTipo("");
    setFFonte("");
    setFItens("");
    setFRel("");
    setFMarca("todas");
  };
  const alternar = (id: number) => definir(marcadas.has(id) ? sel.conversas.filter((x) => x !== id) : [...sel.conversas, id]);
  const marcarVisiveis = (marcar: boolean) => {
    const ids = new Set(visiveis.map((c) => c.id));
    definir(marcar ? [...new Set([...sel.conversas, ...ids])] : sel.conversas.filter((x) => !ids.has(x)));
  };

  const Titulo = ({ col, texto, direita }: { col: Coluna; texto: string; direita?: boolean }) => {
    const ativa = ordem.col === col;
    const Seta = !ativa ? ArrowUpDown : ordem.asc ? ArrowUp : ArrowDown;
    return (
      <button
        type="button"
        className={`flex min-w-0 items-center gap-1 text-left font-medium hover:text-fg ${direita ? "justify-end" : ""} ${ativa ? "text-fg" : "text-muted"}`}
        onClick={() => setOrdem({ col, asc: ativa ? !ordem.asc : col !== "itens" && col !== "relevantes" })}
        aria-label={`Ordenar por ${texto}`}
        aria-sort={ativa ? (ordem.asc ? "ascending" : "descending") : "none"}
      >
        <span className="truncate">{texto}</span>
        <Seta className={`size-3 shrink-0 ${ativa ? "" : "opacity-40"}`} />
      </button>
    );
  };
  const Seleciona = ({ valor, set, rotulo, opcoes: ops }: { valor: string; set: (v: string) => void; rotulo: string; opcoes: string[] }) => (
    <select className="input w-full min-w-0 px-1 py-0.5 text-[0.6875rem]" value={valor} onChange={(e) => set(e.target.value)} aria-label={`Filtrar ${rotulo}`}>
      <option value="">Todos</option>
      {ops.map((o) => (
        <option key={o} value={o}>
          {o}
        </option>
      ))}
    </select>
  );

  return (
    <div className="card space-y-3 p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div className="text-sm font-medium">Conversas</div>
        <div className="text-xs text-muted">
          Clique no título para ordenar; use a caixa abaixo de cada título para filtrar. Marcar a linha é o que entra no pacote.
        </div>
      </div>

      <div className="grid grid-cols-2 gap-2">
        <label className="block text-xs text-muted">
          Período — de (no fuso do caso)
          <input type="date" className="input mt-1 block w-full text-sm" value={sel.de} onChange={(e) => mudar({ de: e.target.value })} />
        </label>
        <label className="block text-xs text-muted">
          Período — até (inclusive)
          <input type="date" className="input mt-1 block w-full text-sm" value={sel.ate} onChange={(e) => mudar({ ate: e.target.value })} />
        </label>
        <div className="col-span-2 -mt-1 text-xs text-faint">O período corta os itens dentro de cada conversa; as contagens da lista são do caso todo.</div>
      </div>

      {lista.isLoading ? (
        <Carregando />
      ) : lista.error ? (
        <Erro erro={lista.error} />
      ) : (
        <div className="overflow-x-auto rounded-lg border border-border">
          <div style={{ minWidth: largura }}>
            <div className="grid items-center gap-x-2 border-b border-border bg-surface-2 px-2 pt-1.5 text-xs" style={{ gridTemplateColumns: grade }}>
              <input
                type="checkbox"
                className="accent-[var(--accent)]"
                checked={todasMarcadas}
                ref={(el) => {
                  if (el) el.indeterminate = marcadasVisiveis > 0 && !todasMarcadas;
                }}
                onChange={() => marcarVisiveis(!todasMarcadas)}
                aria-label="Marcar ou desmarcar as listadas"
                title="Marca ou desmarca todas as linhas listadas"
              />
              <Titulo col="nome" texto="Conversa" />
              <Titulo col="conta" texto="Conta" />
              <Titulo col="tipo" texto="Tipo" />
              {comFonte && <Titulo col="fonte" texto="Fonte" />}
              <Titulo col="itens" texto="Itens" direita />
              <Titulo col="relevantes" texto="Relevantes" direita />
              <Titulo col="periodo" texto="Período" />
            </div>
            <div className="grid items-center gap-x-2 border-b border-border bg-surface-2 px-2 pb-1.5 pt-1" style={{ gridTemplateColumns: grade }}>
              <button
                type="button"
                className="text-[0.625rem] text-faint underline"
                title="Ordenar pelas marcadas primeiro"
                aria-label="Ordenar pelas marcadas"
                onClick={() => setOrdem({ col: "marcada", asc: true })}
              >
                ✓
              </button>
              <input
                className="input w-full min-w-0 px-1.5 py-0.5 text-[0.6875rem]"
                placeholder="contém…"
                value={fNome}
                onChange={(e) => setFNome(e.target.value)}
                aria-label="Filtrar Conversa"
              />
              <Seleciona valor={fConta} set={setFConta} rotulo="Conta" opcoes={contas} />
              <Seleciona valor={fTipo} set={setFTipo} rotulo="Tipo" opcoes={tipos} />
              {comFonte && <Seleciona valor={fFonte} set={setFFonte} rotulo="Fonte" opcoes={fontesUsadas} />}
              <input
                type="number"
                min={0}
                className="input w-full min-w-0 px-1.5 py-0.5 text-right text-[0.6875rem]"
                placeholder="mín."
                value={fItens}
                onChange={(e) => setFItens(e.target.value)}
                aria-label="Filtrar Itens (mínimo)"
              />
              <input
                type="number"
                min={0}
                className="input w-full min-w-0 px-1.5 py-0.5 text-right text-[0.6875rem]"
                placeholder="mín."
                value={fRel}
                onChange={(e) => setFRel(e.target.value)}
                aria-label="Filtrar Relevantes (mínimo)"
              />
              <span />
            </div>
            <div ref={rolagem} className="h-80 overflow-y-auto" data-testid="lista-conversas">
              {visiveis.length === 0 ? (
                <div className="p-4 text-center text-xs text-muted">Nenhuma conversa com esses filtros.</div>
              ) : (
                <div style={{ height: virtual.getTotalSize(), position: "relative" }}>
                  {virtual.getVirtualItems().map((v) => {
                    const c = visiveis[v.index];
                    const marcada = marcadas.has(c.id);
                    return (
                      <label
                        key={c.id}
                        className={`absolute left-0 grid w-full cursor-pointer items-center gap-x-2 px-2 text-xs hover:bg-surface-2 ${marcada ? "bg-accent/5" : ""}`}
                        style={{ top: 0, height: v.size, transform: `translateY(${v.start}px)`, gridTemplateColumns: grade }}
                      >
                        <input type="checkbox" className="accent-[var(--accent)]" checked={marcada} onChange={() => alternar(c.id)} />
                        <span className="truncate" title={c.nome}>
                          {c.nome}
                        </span>
                        <span className="truncate text-faint" title={c.conta ?? ""}>
                          {c.conta}
                        </span>
                        <span className="truncate">{rotuloTipo(c)}</span>
                        {comFonte && (
                          <span className="truncate text-faint" title={rotuloFonte(c)}>
                            {rotuloFonte(c)}
                          </span>
                        )}
                        <span className="text-right tabular-nums">{num(c.itens)}</span>
                        <span className="text-right tabular-nums">{num(c.relevantes)}</span>
                        <span className="truncate text-faint">{c.inicio ? `${dia(c.inicio)} – ${dia(c.fim)}` : ""}</span>
                      </label>
                    );
                  })}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
        <span className="flex flex-wrap items-center gap-2">
          <select className="input px-1 py-0.5 text-xs" value={fMarca} onChange={(e) => setFMarca(e.target.value as Marcacao)} aria-label="Filtrar marcação">
            <option value="todas">Mostrar: marcadas e não</option>
            <option value="marcadas">Mostrar: só as marcadas</option>
            <option value="nao">Mostrar: só as não marcadas</option>
          </select>
          <span>
            {num(sel.conversas.length)} marcada(s) de {num(itens.length)}
            {filtrando && ` · ${num(visiveis.length)} na lista filtrada`}
          </span>
        </span>
        <span className="flex gap-3">
          {filtrando && (
            <button type="button" className="underline" onClick={limparFiltros}>
              limpar filtros
            </button>
          )}
          <button type="button" className="underline" onClick={() => marcarVisiveis(true)}>
            marcar as listadas
          </button>
          <button type="button" className="underline" onClick={() => marcarVisiveis(false)}>
            desmarcar as listadas
          </button>
          <button type="button" className="underline" onClick={() => definir([])}>
            limpar marcação
          </button>
        </span>
      </div>
      {sel.conversas.length === 0 && !lista.isLoading && <div className="text-xs text-warn">Marque ao menos uma conversa.</div>}
    </div>
  );
}
