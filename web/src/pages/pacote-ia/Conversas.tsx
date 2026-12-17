import { useQuery } from "@tanstack/react-query";
import { useVirtualizer } from "@tanstack/react-virtual";
import { useMemo, useRef, useState } from "react";
import { api } from "@/api/client";
import type { ConversaMarkdown, OpcoesMarkdown } from "@/api/types";
import { Carregando, Erro } from "@/components/ui";
import { num } from "@/lib/format";
import { Fichas } from "./Fichas";
import type { Selecao } from "./tipos";

const ROTULO_CATEGORIA: Record<string, string> = {
  conversa: "Conversa",
  emails: "E-mails",
  arquivos: "Arquivos",
  fotos: "Fotos",
  notas: "Notas",
  calendario: "Calendário",
  atividade: "Atividade",
};

/** Quais conversas entram: todas as que passam nos filtros (mais os acervos ligados) ou só as marcadas uma a uma. */
export function Conversas({
  sel,
  mudar,
  escolher,
  setEscolher,
  opcoes,
}: {
  sel: Selecao;
  mudar: (p: Partial<Selecao>) => void;
  escolher: boolean;
  setEscolher: (v: boolean) => void;
  opcoes: OpcoesMarkdown | undefined;
}) {
  const lista = useQuery({
    queryKey: ["markdown-conversas"],
    queryFn: () => api.get<{ itens: ConversaMarkdown[] }>("/markdown/conversas"),
    enabled: escolher,
  });
  const participantes = useQuery({
    queryKey: ["markdown-participantes"],
    queryFn: () => api.get<{ itens: { id: string; nome: string; n: number }[] }>("/markdown/participantes"),
  });
  const [busca, setBusca] = useState("");
  const [categoria, setCategoria] = useState("");
  const visiveis = useMemo(() => {
    const q = busca.trim().toLowerCase();
    return (lista.data?.itens ?? []).filter((c) => (!categoria || c.categoria === categoria) && (!q || `${c.nome} ${c.conta ?? ""}`.toLowerCase().includes(q)));
  }, [lista.data, busca, categoria]);
  const rolagem = useRef<HTMLDivElement>(null);
  const virtual = useVirtualizer({ count: visiveis.length, getScrollElement: () => rolagem.current, estimateSize: () => 36, overscan: 10 });
  const marcadas = new Set(sel.conversas);
  const alternarConversa = (id: number) => mudar({ conversas: marcadas.has(id) ? sel.conversas.filter((x) => x !== id) : [...sel.conversas, id] });

  return (
    <div className="card space-y-3 p-4">
      <div className="text-sm font-medium">Quais conversas</div>
      <label className="flex items-start gap-2 text-sm">
        <input type="radio" name="conversas-md" className="mt-1" checked={!escolher} onChange={() => setEscolher(false)} />
        <span>
          Todas as conversas que passam nos filtros
          <span className="block text-xs text-muted">Mais os acervos ligados em “O que levar” (e-mails, arquivos, fotos…).</span>
        </span>
      </label>
      <label className="flex items-start gap-2 text-sm">
        <input type="radio" name="conversas-md" className="mt-1" checked={escolher} onChange={() => setEscolher(true)} />
        <span>
          Só as que eu marcar
          <span className="block text-xs text-muted">Vale para qualquer conversa, inclusive e-mail e acervo; os filtros e o recorte continuam valendo.</span>
        </span>
      </label>

      {escolher && (
        <div className="rounded-lg border border-border">
          <div className="flex flex-wrap gap-2 border-b border-border p-2">
            <input
              className="input min-w-40 flex-1 text-xs"
              placeholder="Filtrar a lista…"
              value={busca}
              onChange={(e) => setBusca(e.target.value)}
              aria-label="Filtrar a lista"
            />
            <select className="input text-xs" value={categoria} onChange={(e) => setCategoria(e.target.value)} aria-label="Categoria">
              <option value="">Todas as categorias</option>
              {Object.entries(ROTULO_CATEGORIA).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </div>
          {lista.isLoading ? (
            <Carregando />
          ) : lista.error ? (
            <Erro erro={lista.error} />
          ) : (
            <div ref={rolagem} className="h-64 overflow-y-auto" data-testid="lista-conversas">
              <div style={{ height: virtual.getTotalSize(), position: "relative" }}>
                {virtual.getVirtualItems().map((v) => {
                  const c = visiveis[v.index];
                  return (
                    <label
                      key={c.id}
                      className="absolute left-0 flex w-full items-center gap-2 px-2 text-xs hover:bg-surface-2"
                      style={{ top: 0, height: v.size, transform: `translateY(${v.start}px)` }}
                    >
                      <input type="checkbox" className="accent-[var(--accent)]" checked={marcadas.has(c.id)} onChange={() => alternarConversa(c.id)} />
                      <span className="min-w-0 flex-1 truncate">
                        {c.nome}
                        <span className="ml-2 text-faint">{c.conta}</span>
                      </span>
                      {c.categoria !== "conversa" && <span className="chip py-0 text-[0.625rem]">{ROTULO_CATEGORIA[c.categoria] ?? c.categoria}</span>}
                      <span className="text-faint">{num(c.itens)} itens</span>
                    </label>
                  );
                })}
              </div>
            </div>
          )}
          <div className="flex items-center justify-between border-t border-border px-2 py-1 text-[0.6875rem] text-faint">
            <span>
              {sel.conversas.length} marcada(s) de {num(lista.data?.itens.length)}
            </span>
            <span className="flex gap-3">
              <button type="button" className="underline" onClick={() => mudar({ conversas: [...new Set([...sel.conversas, ...visiveis.map((c) => c.id)])] })}>
                marcar as listadas
              </button>
              <button type="button" className="underline" onClick={() => mudar({ conversas: [] })}>
                limpar
              </button>
            </span>
          </div>
          {sel.conversas.length === 0 && <div className="px-2 pb-2 text-xs text-warn">Marque ao menos uma conversa (ou volte para “todas”).</div>}
        </div>
      )}

      <details
        className="text-sm"
        open={sel.contas.length + sel.fontes.length + sel.participantes.length > 0 || sel.tipo_conversa !== "todas" || !!sel.de || !!sel.ate}
      >
        <summary className="cursor-pointer text-xs text-muted">Filtros de conversa e de período</summary>
        <div className="mt-2 space-y-3">
          <label className="block text-xs text-muted">
            Tipo de conversa
            <select
              className="input mt-1 block w-full text-sm"
              value={sel.tipo_conversa}
              onChange={(e) => mudar({ tipo_conversa: e.target.value as Selecao["tipo_conversa"] })}
            >
              <option value="todas">Individuais e grupos</option>
              <option value="individual">Só individuais</option>
              <option value="grupo">Só grupos</option>
            </select>
          </label>
          {!!opcoes?.contas.length && (
            <div className="space-y-1">
              <div className="text-xs text-muted">Contas (vazio: todas)</div>
              <Fichas
                rotulo="Contas"
                opcoes={opcoes.contas.map((c) => ({ valor: c.id, rotulo: c.rotulo }))}
                valor={sel.contas}
                onChange={(contas) => mudar({ contas })}
              />
            </div>
          )}
          {!!opcoes && opcoes.fontes.length > 1 && (
            <div className="space-y-1">
              <div className="text-xs text-muted">Fontes / extrações (vazio: todas as ativas)</div>
              <Fichas
                rotulo="Fontes"
                opcoes={opcoes.fontes.map((f) => ({ valor: f.id, rotulo: f.rotulo }))}
                valor={sel.fontes}
                onChange={(fontes) => mudar({ fontes })}
              />
            </div>
          )}
          {!!participantes.data?.itens.length && (
            <div className="space-y-1">
              <div className="text-xs text-muted">Participantes (só conversas em que algum deles fala)</div>
              <Fichas
                rotulo="Participantes"
                opcoes={participantes.data.itens.slice(0, 40).map((p) => ({ valor: p.id, rotulo: `${p.nome} · ${num(p.n)}` }))}
                valor={sel.participantes}
                onChange={(p) => mudar({ participantes: p })}
              />
            </div>
          )}
          <div className="grid grid-cols-2 gap-2">
            <label className="block text-xs text-muted">
              De (no fuso do caso)
              <input type="date" className="input mt-1 block w-full text-sm" value={sel.de} onChange={(e) => mudar({ de: e.target.value })} />
            </label>
            <label className="block text-xs text-muted">
              Até (inclusive)
              <input type="date" className="input mt-1 block w-full text-sm" value={sel.ate} onChange={(e) => mudar({ ate: e.target.value })} />
            </label>
          </div>
        </div>
      </details>
    </div>
  );
}
