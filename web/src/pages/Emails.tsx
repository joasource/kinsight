import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, Mail, Search } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "@/api/client";
import type { FiosEmail } from "@/api/types";
import AudioDrawer from "@/components/AudioDrawer";
import { Carregando, Erro, Vazio } from "@/components/ui";
import { emCampo } from "@/lib/atalhos";
import { emPacote } from "@/lib/pacote";
import { usePC } from "@/lib/celular";
import { num } from "@/lib/format";
import { useEstadoQueReinicia } from "@/lib/reinicia";
import Barra, { abasDe } from "./emails/Barra";
import Caixas, { caixaParaFiltro } from "./emails/Caixas";
import EmailsCelular from "./emails/Celular";
import Fio from "./emails/Fio";
import Lista from "./emails/Lista";
import { AJUDA, PAGINA, useAlvoDaMarca, useCaixaDeEmails } from "./emails/useCaixa";

/** Leitor de e-mails: no celular, ``emails/Celular`` (como sempre foi); no PC, o jeito do Gmail — caixas à esquerda, lista de
 *  uma linha por fio em páginas de 100 (abas de categoria só se a origem as tem) e o fio no lugar da lista. O e-mail segue
 *  sendo um item do caso (marcadores, Análise, relatório): nada aqui arquiva, apaga ou adia. */
export default function Emails() {
  return usePC() ? <EmailsPC /> : <EmailsCelular />;
}

function EmailsPC() {
  const caixaDeEmails = useCaixaDeEmails();
  const { podeEditar, params, mudar, q, caixa, conta, aberto, texto, setTexto, ancora, foco, setFoco, item, setItem } = caixaDeEmails;
  const { recorte, caixas, fio, montar, anexos, tirar } = caixaDeEmails;
  const qc = useQueryClient();
  const aba = params.get("aba") ?? "";
  const pagina = Math.max(0, Number.parseInt(params.get("pagina") ?? "0", 10) || 0);
  const [sel, setSel] = useEstadoQueReinicia(JSON.stringify([q, caixa, conta, aba, pagina]), () => new Set<string>());
  /** Ao trocar de página pelas setas do fio, qual fio abrir quando a nova página chegar. */
  const abrirAoChegar = useRef<"primeiro" | "ultimo" | null>(null);

  const abas = useMemo(() => abasDe(caixas.data), [caixas.data]);
  const filtros = { ...recorte, ...caixaParaFiltro(caixa), ...(aba ? { categoria: aba } : {}), busca: q || undefined };
  const lista = useQuery({
    queryKey: ["marcadores", "emails", "lista", filtros, pagina],
    queryFn: () => api.get<FiosEmail>("/emails", { ...filtros, inicio: pagina * PAGINA, limite: PAGINA }),
    placeholderData: keepPreviousData,
  });
  const itens = useMemo(() => lista.data?.itens ?? [], [lista.data]);
  const total = lista.data?.total ?? 0;
  const posicao = itens.findIndex((f) => f.fio === aberto);
  const irParaPagina = useCallback((p: number) => mudar({ pagina: p > 0 ? String(p) : null, fio: null }), [mudar]);
  // setas do fio: dentro da página; na borda, a página vizinha (abre o primeiro ou o último dela ao chegar)
  const vizinho = (passo: 1 | -1) => {
    const j = posicao + passo;
    if (itens[j]) return mudar({ fio: itens[j].fio });
    const p = pagina + passo;
    if (p < 0 || p * PAGINA >= total) return;
    abrirAoChegar.current = passo > 0 ? "primeiro" : "ultimo";
    mudar({ pagina: p > 0 ? String(p) : null, fio: null });
  };
  useEffect(() => {
    if (!abrirAoChegar.current || lista.isPlaceholderData || !itens.length) return;
    const f = abrirAoChegar.current === "primeiro" ? itens[0] : itens[itens.length - 1];
    abrirAoChegar.current = null;
    mudar({ fio: f.fio });
  }, [itens, lista.isPlaceholderData, mudar]);
  // ↑/↓ passam de fio em fio enquanto um está aberto (na lista, rolam a lista como sempre)
  const vizinhoRef = useRef(vizinho);
  vizinhoRef.current = vizinho;
  useEffect(() => {
    if (!aberto) return;
    const aoTeclar = (e: KeyboardEvent) => {
      if (
        (e.key !== "ArrowDown" && e.key !== "ArrowUp") ||
        e.ctrlKey ||
        e.metaKey ||
        e.altKey ||
        emCampo(e.target) ||
        document.querySelector(".k-modal, .k-popup")
      )
        return;
      e.preventDefault();
      vizinhoRef.current(e.key === "ArrowDown" ? 1 : -1);
    };
    window.addEventListener("keydown", aoTeclar);
    return () => window.removeEventListener("keydown", aoTeclar);
  }, [aberto]);

  const alvo = useAlvoDaMarca(sel, itens, fio.data, foco, podeEditar);

  const alternar = (f: { fio: string }) => {
    setSel((s) => {
      const n = new Set(s);
      if (n.has(f.fio)) n.delete(f.fio);
      else n.add(f.fio);
      return n;
    });
    ancora.current = f.fio;
  };
  const clique = (f: { fio: string }, e: React.MouseEvent) => {
    if ((e.shiftKey || e.ctrlKey || e.metaKey) && podeEditar) {
      window.getSelection()?.removeAllRanges();
      const a = ancora.current ? itens.findIndex((x) => x.fio === ancora.current) : -1;
      const b = itens.findIndex((x) => x.fio === f.fio);
      if (e.shiftKey && a >= 0 && b >= 0) {
        const faixa = itens.slice(Math.min(a, b), Math.max(a, b) + 1).map((x) => x.fio);
        setSel((s) => new Set([...s, ...faixa]));
      } else alternar(f);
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
  };
  const atualizar = () => void qc.invalidateQueries({ queryKey: ["marcadores", "emails"] });
  const filtrado = !!(q || caixa || aba);

  return (
    <div className="flex h-full" data-testid="emails-pc">
      <aside className="w-60 shrink-0 overflow-y-auto border-r border-border">
        <Caixas
          dados={caixas.data}
          caixa={caixa}
          onCaixa={(c) => mudar({ caixa: c || null, aba: null, fio: null, pagina: null })}
          conta={conta}
          onConta={(c) => mudar({ conta: c || null, fio: null, pagina: null })}
          onMontar={podeEditar && !emPacote() ? () => montar.mutate() : undefined}
          onAnexos={podeEditar && !emPacote() ? () => anexos.mutate() : undefined}
        />
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="border-b border-border p-3">
          <div className="relative max-w-3xl">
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
        {!aberto ? (
          <>
            <Barra
              itens={itens}
              sel={sel}
              onSel={setSel}
              alvo={alvo}
              total={total}
              pagina={pagina}
              porPagina={PAGINA}
              onPagina={irParaPagina}
              onAtualizar={atualizar}
              atualizando={lista.isFetching}
              abas={abas}
              aba={aba}
              onAba={(a) => mudar({ aba: a || null, caixa: caixa.startsWith("categoria:") ? null : caixa || null, pagina: null })}
              podeEditar={podeEditar}
            />
            {lista.isLoading ? (
              <Carregando />
            ) : lista.isError && !lista.data ? (
              <Erro erro={lista.error} />
            ) : itens.length === 0 ? (
              <Vazio titulo={filtrado ? "Nenhum e-mail com esse filtro" : "Este caso não tem e-mails"}>
                {filtrado ? "Tire a busca ou escolha outra caixa." : "Os e-mails entram pela importação do retorno do Google ou da Apple."}
              </Vazio>
            ) : (
              <Lista
                pc
                podeEditar={podeEditar}
                itens={itens}
                total={itens.length}
                aberto={aberto}
                marcados={sel}
                onClique={clique}
                onFim={() => undefined}
                onTirar={podeEditar ? tirar : undefined}
                onTecla={teclaLista}
                onMarcar={alternar}
                onAbrir={(f) => mudar({ fio: f.fio })}
              />
            )}
          </>
        ) : (
          <div className="flex min-h-0 flex-1 flex-col">
            <div className="flex items-center gap-1 border-b border-border px-3 py-1.5">
              <button className="btn btn-ghost px-2 py-1 text-sm" onClick={() => mudar({ fio: null })} aria-label="Voltar à lista">
                <ChevronLeft className="size-4" /> Lista
              </button>
              <span className="flex-1" />
              {posicao >= 0 && (
                <span className="text-xs text-muted" data-testid="emails-posicao">
                  {num(pagina * PAGINA + posicao + 1)} de {num(total)}
                </span>
              )}
              <button
                className="btn btn-ghost p-1.5"
                onClick={() => vizinho(-1)}
                disabled={posicao < 0 || pagina * PAGINA + posicao <= 0}
                aria-label="Fio anterior"
              >
                <ChevronLeft className="size-4" />
              </button>
              <button
                className="btn btn-ghost p-1.5"
                onClick={() => vizinho(1)}
                disabled={posicao < 0 || pagina * PAGINA + posicao + 1 >= total}
                aria-label="Próximo fio"
              >
                <ChevronRight className="size-4" />
              </button>
            </div>
            <div className="flex min-h-0 min-w-0 flex-1 flex-col">
              {fio.isLoading ? (
                <Carregando />
              ) : fio.isError && !(fio.error instanceof ApiError && fio.error.status === 404) ? (
                <Erro erro={fio.error} />
              ) : fio.data ? (
                <Fio key={fio.data.fio} fio={fio.data} foco={foco} onFoco={setFoco} podeEditar={podeEditar} onTirar={tirar} onItem={setItem} corpoHtml />
              ) : (
                <Vazio titulo="Fio não encontrado">Ele pode ter saído do recorte (fonte deixada fora do caso ou conta trocada).</Vazio>
              )}
              <p className="border-t border-border px-3 py-1 text-xs text-faint">
                <Mail className="mr-1 inline size-3" />
                Teclas {emPacote() ? "4 a 9" : "1 a 0"} marcam a mensagem em foco. ↑/↓ passam de fio.{" "}
                <Link className="text-accent hover:underline" to="/personalizar">
                  Atalhos
                </Link>
              </p>
            </div>
          </div>
        )}
      </div>
      {item != null && <AudioDrawer id={item} onClose={() => setItem(null)} onSelect={setItem} />}
    </div>
  );
}
