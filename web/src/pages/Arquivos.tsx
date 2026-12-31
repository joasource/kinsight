import { ApiError } from "@/api/client";
import { ExternalLink, FolderOpen, Menu, Search, X } from "lucide-react";
import { useCallback, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { MenuMarcadores } from "@/components/AcoesLote";
import { useAplicarMarcadores } from "@/components/Marcadores";
import { Carregando, Erro, Vazio } from "@/components/ui";
import { nomeFonte, useFontes } from "@/lib/fontes";
import { usePC } from "@/lib/celular";
import { num, tamanho, TIPO_ITEM } from "@/lib/format";
import { emPacote } from "@/lib/pacote";
import { MidiaAberta } from "./analise/Midia";
import Arvore from "./arquivos/Arvore";
import Lista, { Cabecalho } from "./arquivos/Lista";
import Trilha from "./arquivos/Trilha";
import { useArquivos } from "./arquivos/useArquivos";

const TIPOS = ["imagem", "video", "audio", "documento", "outro"];

/** Arquivos do caso no estilo de um gerenciador (Drive do Google, iCloud Drive, Documents do backup, Google One e as pastas do
 *  aparelho): árvore à esquerda, lista virtual com colunas ordenáveis e o arquivo no visualizador de sempre. É só uma forma de
 *  ver: o arquivo continua sendo um item do caso (marcadores, Análise, relatório); a raiz, a pasta e o arquivo ficam na URL. */
export default function Arquivos() {
  const pc = usePC();
  const {
    podeEditar,
    ir,
    raiz,
    caminho,
    q,
    tipo,
    ordem,
    item,
    texto,
    setTexto,
    raizes,
    pasta,
    itens,
    linhas,
    total,
    sel,
    setSel,
    alvo,
    local,
    janela,
    itensJanela,
    abrirArquivo,
  } = useArquivos();
  const { porId } = useFontes();
  const { aplicar } = useAplicarMarcadores();
  const [gaveta, setGaveta] = useState(false);
  const lista = raizes.data?.raizes ?? [];
  const atual = lista.find((r) => r.id === raiz);
  const arquivos = useMemo(() => new Map(itens.map((a) => [a.id, a])), [itens]);
  const busca = !!q;
  const abrirPasta = useCallback((c: string) => ir({ caminho: c || null, item: null, q: null }), [ir]);
  const tirar = (ids: number[], nome: string) => aplicar(ids, [nome], true);
  const proxima = useCallback(() => pasta.hasNextPage && !pasta.isFetchingNextPage && !pasta.isFetchNextPageError && void pasta.fetchNextPage(), [pasta]);
  const ancora = useMemo(() => ({ id: null as number | null }), []);

  const alternar = (id: number) =>
    setSel((s) => {
      const n = new Set(s);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
  const clique = (a: { id: number }, e: React.MouseEvent) => {
    const modificador = e.shiftKey || e.ctrlKey || e.metaKey;
    // celular: com arquivos selecionados, tocar liga e desliga; o toque longo é que começa a seleção
    if ((modificador || (!pc && sel.size > 0)) && podeEditar) {
      window.getSelection()?.removeAllRanges();
      const i = itens.findIndex((x) => x.id === a.id);
      const j = ancora.id == null ? -1 : itens.findIndex((x) => x.id === ancora.id);
      if (e.shiftKey && i >= 0 && j >= 0) {
        const faixa = itens.slice(Math.min(i, j), Math.max(i, j) + 1).map((x) => x.id);
        setSel((s) => new Set([...s, ...faixa]));
      } else alternar(a.id);
      ancora.id = a.id;
      return;
    }
    ancora.id = a.id;
    if (sel.size) setSel(new Set()); // as teclas de marcador valem para o arquivo aberto, não para uma seleção antiga
    abrirArquivo(a.id);
  };
  const teclaLista = (e: React.KeyboardEvent) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a" && podeEditar) {
      e.preventDefault();
      setSel(new Set(itens.map((x) => x.id)));
    } else if (e.key === "Escape" && sel.size) setSel(new Set());
  };
  const escolherRaiz = (r: string, c: string) => {
    ir({ raiz: r, caminho: c || null, item: null, q: null, tipo: null });
    setGaveta(false);
  };

  const arvore = <Arvore raizes={lista} raiz={raiz} caminho={caminho} onIr={escolherRaiz} />;
  const pronto = item != null && itensJanela.some((x) => x.id === item);
  // Falha só de uma página seguinte não apaga o que já foi listado.
  const erroPasta = pasta.isError && !pasta.data;
  // "?item=" de arquivo que não existe (ou erro ao localizar) não é uma pasta vazia.
  const falha = raizes.error ?? (!raiz ? local.error : null) ?? (erroPasta ? pasta.error : null);
  const naoAchou = falha instanceof ApiError && falha.status === 404;

  return (
    <div className="flex h-full" data-testid={pc ? "arquivos-pc" : "arquivos-celular"}>
      {pc ? (
        <aside className="w-72 shrink-0 overflow-y-auto border-r border-border">{arvore}</aside>
      ) : (
        gaveta && (
          <>
            <div className="fixed inset-0 z-40 bg-black/40" onClick={() => setGaveta(false)} aria-hidden />
            <aside className="slide-in fixed inset-y-0 left-0 z-50 w-72 max-w-[85vw] overflow-y-auto border-r border-border bg-surface" aria-label="Pastas">
              <div className="flex justify-end p-2">
                <button className="btn btn-ghost p-1" onClick={() => setGaveta(false)} aria-label="Fechar as pastas" title="Fechar">
                  <X className="size-4" />
                </button>
              </div>
              {arvore}
            </aside>
          </>
        )
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="space-y-2 border-b border-border p-3">
          <div className="flex items-center gap-2">
            {!pc && (
              <button className="btn shrink-0 px-2 py-2" onClick={() => setGaveta(true)} aria-label="Pastas" title="Raízes e pastas">
                <Menu className="size-4" />
              </button>
            )}
            <div className="relative min-w-0 max-w-3xl flex-1">
              <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-faint" />
              <input
                className="input w-full pl-9"
                placeholder="Buscar pelo nome em toda a raiz…"
                aria-label="Buscar arquivos"
                value={texto}
                onChange={(e) => setTexto(e.target.value)}
              />
            </div>
            <select className="input w-auto" aria-label="Tipo" value={tipo} onChange={(e) => ir({ tipo: e.target.value || null }, true)}>
              <option value="">Todos os tipos</option>
              {TIPOS.map((t) => (
                <option key={t} value={t}>
                  {TIPO_ITEM[t] ?? t}
                </option>
              ))}
            </select>
          </div>
          <div className="flex items-center gap-2">
            <div className="min-w-0 flex-1">
              {busca ? (
                <span className="text-sm text-muted">Resultados da busca em {atual?.rotulo ?? "a raiz"}</span>
              ) : (
                <Trilha raiz={atual} caminho={caminho} onIr={abrirPasta} />
              )}
            </div>
            {sel.size > 0 && (
              <span className="flex items-center gap-1.5 text-xs">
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
                <MenuMarcadores ids={alvo} dica="Põe ou tira marcadores dos arquivos selecionados" />
              </span>
            )}
            <span className="shrink-0 text-xs text-muted" data-testid="arquivos-contagem">
              {num(total)} {total === 1 ? "arquivo" : "arquivos"}
              {atual && !busca && !caminho ? ` · ${tamanho(atual.tamanho)}` : ""}
            </span>
          </div>
        </div>
        <div className="@container flex min-h-0 flex-1 flex-col">
          {pc && linhas.length > 0 && <Cabecalho ordem={ordem} onOrdem={(o) => ir({ ordem: o === "nome" ? null : o }, true)} busca={busca} />}
          {raizes.isLoading || pasta.isLoading || local.isLoading ? (
            <Carregando />
          ) : falha && !naoAchou ? (
            <Erro erro={falha} />
          ) : !naoAchou && lista.length === 0 ? (
            <Vazio titulo="Este caso não tem arquivos de Drive, backup ou aparelho">
              Entram pela importação do retorno do Google (Drive e backup do Google One), da Apple (iCloud Drive e backup) ou dos arquivos do aparelho no UFDR.
            </Vazio>
          ) : naoAchou ? (
            <Vazio titulo={erroPasta ? "Pasta não encontrada" : "Arquivo não encontrado"}>
              {erroPasta ? "Ela" : "Ele"} pode ter saído do recorte (fonte deixada fora do caso).{" "}
              <Link className="text-accent hover:underline" to="/arquivos">
                Voltar às raízes
              </Link>
            </Vazio>
          ) : linhas.length === 0 ? (
            <Vazio titulo={busca || tipo ? "Nenhum arquivo com esse filtro" : "Pasta vazia"}>
              {busca || tipo ? "Tire a busca ou o tipo." : "Esta pasta só tem subpastas ou nada."}
            </Vazio>
          ) : (
            <Lista
              linhas={linhas}
              arquivos={arquivos}
              total={total}
              aberto={item}
              marcados={sel}
              pc={pc}
              podeEditar={podeEditar}
              busca={busca}
              onFim={proxima}
              onAbrirPasta={abrirPasta}
              onClique={clique}
              onMarcar={(a) => {
                alternar(a.id);
                ancora.id = a.id;
              }}
              onTirar={podeEditar ? tirar : undefined}
              onSegurar={podeEditar ? (a) => (setSel((x) => (x.has(a.id) ? x : new Set(x).add(a.id))), (ancora.id = a.id)) : undefined}
              onTecla={teclaLista}
            />
          )}
        </div>
        <p className="flex items-center gap-1 border-t border-border px-3 py-1 text-xs text-faint">
          <FolderOpen className="size-3" />
          Teclas {emPacote() ? "4 a 9" : "1 a 0"} marcam o arquivo aberto ou os selecionados.{" "}
          <Link className="text-accent hover:underline" to="/personalizar">
            Atalhos
          </Link>
        </p>
      </div>
      {pronto && item != null && (
        <MidiaAberta
          arquivo
          itens={itensJanela}
          deslocamento={janela.ini}
          aberta={{ item, k: 0 }}
          total={total}
          termos={[]}
          nomeFonte={(id) => nomeFonte(porId.get(id), id)}
          temMais={!!pasta.hasNextPage && janela.ids.length > 1}
          onMais={proxima}
          onTrocar={(n) => n.item !== item && abrirArquivo(n.item, true)}
          onClose={() => abrirArquivo(null)}
          acoes={
            <>
              <Link className="btn btn-ghost px-2 py-0.5 text-xs text-white" to={`/analise?conteudo=arquivos&audio=${item}`} title="Abrir o item na Análise">
                <ExternalLink className="size-3.5" /> Abrir na Análise
              </Link>
            </>
          }
        />
      )}
      {item != null && !pronto && <span className="sr-only">Carregando o arquivo…</span>}
    </div>
  );
}
