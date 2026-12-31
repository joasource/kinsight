import { useInfiniteQuery } from "@tanstack/react-query";
import { Mail, Menu, Search, X } from "lucide-react";
import { useCallback, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "@/api/client";
import type { FiosEmail } from "@/api/types";
import AudioDrawer from "@/components/AudioDrawer";
import { MenuMarcadores } from "@/components/AcoesLote";
import { Carregando, Erro, Vazio } from "@/components/ui";
import { emPacote } from "@/lib/pacote";
import { num } from "@/lib/format";
import { VoltarCelular } from "@/lib/celular";
import { useEstadoQueReinicia } from "@/lib/reinicia";
import Caixas, { caixaParaFiltro } from "./Caixas";
import Fio from "./Fio";
import Lista from "./Lista";
import { AJUDA, PAGINA, useAlvoDaMarca, useCaixaDeEmails } from "./useCaixa";

/** Leitor de e-mails no CELULAR (até 900 px): o layout de sempre, lista com 3 linhas e rolagem contínua. O PC é ``../Emails``.
 *  Leitor de e-mails do caso: caixas da origem, lista de fios e o fio aberto. O e-mail continua sendo um item do caso
 *  (marcadores, Análise, relatório); aqui é só a forma de ver e navegar. As marcas usam o mesmo ``/marcadores/aplicar``. */
export default function EmailsCelular() {
  const caixaDeEmails = useCaixaDeEmails();
  const { podeEditar, mudar, q, caixa, conta, aberto, texto, setTexto, ancora, foco, setFoco, item, setItem } = caixaDeEmails;
  const { recorte, caixas, fio, montar, anexos, tirar } = caixaDeEmails;
  const [sel, setSel] = useEstadoQueReinicia(JSON.stringify([q, caixa, conta]), () => new Set<string>());
  const [gaveta, setGaveta] = useState(false);

  const filtros = { ...recorte, ...caixaParaFiltro(caixa), busca: q || undefined };
  const lista = useInfiniteQuery({
    queryKey: ["marcadores", "emails", "lista", filtros],
    initialPageParam: 0,
    queryFn: ({ pageParam }) => api.get<FiosEmail>("/emails", { ...filtros, inicio: pageParam, limite: PAGINA }),
    getNextPageParam: (ult, todas) => {
      const n = todas.reduce((s, p) => s + p.itens.length, 0);
      return n < ult.total ? n : undefined;
    },
  });
  const itens = useMemo(() => lista.data?.pages.flatMap((p) => p.itens) ?? [], [lista.data]);
  const total = lista.data?.pages[0]?.total ?? 0;
  const alvo = useAlvoDaMarca(sel, itens, fio.data, foco, podeEditar);

  const alternarSel = (fio: string) =>
    setSel((s) => {
      const n = new Set(s);
      if (n.has(fio)) n.delete(fio);
      else n.add(fio);
      return n;
    });
  const clique = (f: { fio: string }, e: React.MouseEvent) => {
    // Toque (sem teclado): com fios selecionados, tocar liga/desliga o fio; o toque longo é que começa a seleção.
    if (sel.size > 0 && podeEditar && !e.shiftKey && !e.ctrlKey && !e.metaKey) {
      alternarSel(f.fio);
      ancora.current = f.fio;
      return;
    }
    if ((e.shiftKey || e.ctrlKey || e.metaKey) && podeEditar) {
      window.getSelection()?.removeAllRanges();
      const a = ancora.current ? itens.findIndex((x) => x.fio === ancora.current) : -1;
      const b = itens.findIndex((x) => x.fio === f.fio);
      if (e.shiftKey && a >= 0 && b >= 0) {
        const faixa = itens.slice(Math.min(a, b), Math.max(a, b) + 1).map((x) => x.fio);
        setSel((s) => new Set([...s, ...faixa]));
      } else {
        setSel((s) => {
          const n = new Set(s);
          if (n.has(f.fio)) n.delete(f.fio);
          else n.add(f.fio);
          return n;
        });
        ancora.current = f.fio;
      }
      return;
    }
    ancora.current = f.fio;
    mudar({ fio: f.fio });
  };
  const teclaLista = (e: React.KeyboardEvent) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a" && podeEditar) {
      e.preventDefault();
      setSel(new Set(itens.map((f) => f.fio)));
    } else if (e.key === "Escape" && sel.size) setSel(new Set());
    else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const i = itens.findIndex((f) => f.fio === aberto);
      const j = Math.min(itens.length - 1, Math.max(0, i + (e.key === "ArrowDown" ? 1 : -1)));
      if (itens[j]) mudar({ fio: itens[j].fio });
    }
  };
  const proxima = useCallback(() => lista.hasNextPage && !lista.isFetchingNextPage && !lista.isFetchNextPageError && void lista.fetchNextPage(), [lista]);

  const nomeCaixa = caixa ? caixa.slice(caixa.indexOf(":") + 1) : "Todos os e-mails";
  return (
    <div className="k-md flex h-full" data-detalhe={!!aberto}>
      {gaveta && (
        <>
          <div className="fixed inset-0 z-40 bg-black/40" onClick={() => setGaveta(false)} aria-hidden />
          <aside className="slide-in fixed inset-y-0 left-0 z-50 w-72 max-w-[85vw] overflow-y-auto border-r border-border bg-surface" aria-label="Caixas">
            <div className="flex justify-end p-2">
              <button className="btn btn-ghost p-1" onClick={() => setGaveta(false)} aria-label="Fechar as caixas" title="Fechar">
                <X className="size-4" />
              </button>
            </div>
            <Caixas
              dados={caixas.data}
              caixa={caixa}
              onCaixa={(c) => {
                mudar({ caixa: c || null, fio: null });
                setGaveta(false);
              }}
              conta={conta}
              onConta={(c) => mudar({ conta: c || null, fio: null })}
              onMontar={
                podeEditar && !emPacote()
                  ? () => {
                      montar.mutate();
                      setGaveta(false);
                    }
                  : undefined
              }
              onAnexos={
                podeEditar && !emPacote()
                  ? () => {
                      anexos.mutate();
                      setGaveta(false);
                    }
                  : undefined
              }
            />
          </aside>
        </>
      )}
      <div className="k-md-lista flex w-[26rem] shrink-0 flex-col border-r border-border">
        <div className="space-y-2 border-b border-border p-3">
          <div className="flex items-center gap-2">
            <button className="btn shrink-0 px-2 py-2" onClick={() => setGaveta(true)} aria-label="Caixas" title="Caixas, contas e marcadores">
              <Menu className="size-4" />
            </button>
            <div className="relative min-w-0 flex-1">
              <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-faint" />
              <input
                className="input w-full pl-9"
                placeholder="Buscar: de:fulano assunto:contrato tem:anexo…"
                title={AJUDA}
                aria-label="Buscar e-mails"
                value={texto}
                onChange={(e) => setTexto(e.target.value)}
              />
            </div>
          </div>
          <div className="flex items-center justify-between gap-2 text-xs text-faint">
            <span data-testid="emails-contagem" className="truncate">
              {nomeCaixa}: {num(total)} {total === 1 ? "fio" : "fios"}
            </span>
            {sel.size > 0 && (
              <span className="flex items-center gap-1.5">
                <span className="chip border-accent text-accent">
                  {num(sel.size)} {sel.size === 1 ? "selecionado" : "selecionados"}
                  <button
                    className="ml-1 opacity-70 hover:opacity-100"
                    onClick={() => setSel(new Set())}
                    aria-label="Limpar a seleção"
                    title="Limpar a seleção"
                  >
                    <X className="size-3" />
                  </button>
                </span>
                <button className="btn px-2 py-1 text-xs" onClick={() => setSel(new Set(itens.map((f) => f.fio)))}>
                  Todos
                </button>
                <MenuMarcadores ids={alvo} dica="Põe ou tira marcadores da mensagem mais recente de cada fio selecionado" />
              </span>
            )}
          </div>
        </div>
        {lista.isLoading ? (
          <Carregando />
        ) : lista.isError && !itens.length ? (
          <Erro erro={lista.error} />
        ) : itens.length === 0 ? (
          <Vazio titulo={q || caixa ? "Nenhum e-mail com esse filtro" : "Este caso não tem e-mails"}>
            {q || caixa ? "Tire a busca ou escolha outra caixa." : "Os e-mails entram pela importação do retorno do Google ou da Apple."}
          </Vazio>
        ) : (
          <Lista
            itens={itens}
            total={total}
            aberto={aberto}
            marcados={sel}
            onClique={clique}
            onFim={proxima}
            onTirar={podeEditar ? tirar : undefined}
            onTecla={teclaLista}
            onSegurar={podeEditar ? (f) => (setSel((x) => (x.has(f.fio) ? x : new Set(x).add(f.fio))), (ancora.current = f.fio)) : undefined}
          />
        )}
      </div>
      <div className="k-md-detalhe flex min-w-0 flex-1 flex-col">
        {aberto && (
          <div className="hidden px-3 pt-2 max-[900px]:block">
            <VoltarCelular rotulo="E-mails" onClick={() => mudar({ fio: null })} />
          </div>
        )}
        {!aberto ? (
          <div className="flex h-full items-center justify-center text-faint">
            <div className="text-center">
              <Mail className="mx-auto mb-2 size-8" />
              <p className="text-sm">Escolha um fio para ler.</p>
              <p className="mt-1 text-xs">
                Teclas {emPacote() ? "4 a 9" : "1 a 0"} marcam a mensagem em foco (ou os fios selecionados com Ctrl/Shift+clique).{" "}
                <Link className="text-accent hover:underline" to="/personalizar">
                  Atalhos
                </Link>
              </p>
            </div>
          </div>
        ) : fio.isLoading ? (
          <Carregando />
        ) : fio.isError && !(fio.error instanceof ApiError && fio.error.status === 404) ? (
          <Erro erro={fio.error} />
        ) : fio.data ? (
          <Fio key={fio.data.fio} fio={fio.data} foco={foco} onFoco={setFoco} podeEditar={podeEditar} onTirar={tirar} onItem={setItem} />
        ) : (
          <Vazio titulo="Fio não encontrado">Ele pode ter saído do recorte (fonte deixada fora do caso ou conta trocada).</Vazio>
        )}
      </div>
      {item != null && <AudioDrawer id={item} onClose={() => setItem(null)} onSelect={setItem} />}
    </div>
  );
}
