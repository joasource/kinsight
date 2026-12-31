import clsx from "clsx";
import { ChevronLeft, MapPin, Search, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import AudioDrawer from "@/components/AudioDrawer";
import { MenuMarcadores } from "@/components/AcoesLote";
import { useAplicarMarcadores } from "@/components/Marcadores";
import { Carregando, Erro, Vazio } from "@/components/ui";
import { usePC } from "@/lib/celular";
import { num } from "@/lib/format";
import { emPacote } from "@/lib/pacote";
import Linha, { GRUPOS } from "./atividade/Linha";
import Registro from "./atividade/Registro";
import { useAtividade } from "./atividade/useAtividade";

/** Atividade registrada nas contas do Google (Minha Atividade): a linha do tempo por dia, com resumo por produto e filtros por
 *  produto, grupo, datas e texto. Por padrão esconde navegação, uso de apps e vídeos (o mesmo corte da triagem pela IA); "Mostrar
 *  tudo" traz de volta. É só uma forma de ver: o registro continua sendo um item do caso (marcadores, Análise, relatório). */
export default function Atividade() {
  const pc = usePC();
  const a = useAtividade();
  const {
    podeEditar,
    ir,
    produto,
    grupo,
    de,
    ate,
    lugares,
    todos,
    item,
    texto,
    setTexto,
    lista,
    itens,
    total,
    produtos,
    grupos,
    escondidos,
    aberto,
    sel,
    setSel,
    alvo,
    alternar,
  } = a;
  const { aplicar } = useAplicarMarcadores();
  const [info, setInfo] = useState(false);
  const filtrado = !!(produto || grupo || de || ate || a.q || lugares);
  const vazio = lista.isSuccess && total === 0 && !filtrado && !todos && escondidos === 0;
  const abrir = (id: number | null) => ir({ item: id ? String(id) : null });
  const clique = (r: { id: number }, ev: React.MouseEvent) => {
    if ((ev.ctrlKey || ev.metaKey || (!pc && sel.size > 0)) && podeEditar) alternar(r.id);
    else abrir(r.id);
  };

  const barra = (
    <div className="space-y-2 border-b border-border p-3">
      <div className="relative">
        <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-faint" />
        <input
          className="input w-full pl-9"
          placeholder="Buscar no texto da atividade…"
          aria-label="Buscar atividade"
          value={texto}
          onChange={(e) => setTexto(e.target.value)}
        />
      </div>
      <div className="flex flex-wrap gap-1.5" role="group" aria-label="Produtos" data-testid="atividade-produtos">
        {produtos.map((p) => (
          <button
            key={p.produto}
            className={clsx("chip cursor-pointer", produto === p.produto ? "border-accent bg-accent-soft text-accent" : "hover:bg-surface-3")}
            aria-pressed={produto === p.produto}
            onClick={() => ir({ produto: produto === p.produto ? null : p.produto, item: null }, true)}
          >
            {p.produto} <span className="text-faint">{num(p.n)}</span>
          </button>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <select className="input w-auto min-w-0" aria-label="Grupo" value={grupo} onChange={(e) => ir({ grupo: e.target.value || null, item: null }, true)}>
          <option value="">Todos os grupos</option>
          {grupos.map((g) => (
            <option key={g.grupo} value={g.grupo}>
              {GRUPOS[g.grupo] ?? g.grupo} ({num(g.n)})
            </option>
          ))}
        </select>
        <label className="flex items-center gap-1 text-muted">
          De
          <input type="date" className="input w-auto" aria-label="De" value={de} onChange={(e) => ir({ de: e.target.value || null, item: null }, true)} />
        </label>
        <label className="flex items-center gap-1 text-muted">
          até
          <input type="date" className="input w-auto" aria-label="Até" value={ate} onChange={(e) => ir({ ate: e.target.value || null, item: null }, true)} />
        </label>
        {(de || ate) && (
          <button className="btn btn-ghost px-2 py-1 text-xs" onClick={() => ir({ de: null, ate: null, item: null })}>
            <X className="size-3.5" /> Limpar datas
          </button>
        )}
        <label className="flex items-center gap-1 text-muted" title="Só os registros do Maps que trazem um lugar consultado">
          <input type="checkbox" checked={lugares} onChange={(e) => ir({ lugares: e.target.checked ? "1" : null, item: null }, true)} />
          <MapPin className="size-3.5" /> Lugares consultados
        </label>
        <label
          className="flex items-center gap-1 text-muted"
          title="Navegação, uso de apps e vídeos assistidos ficam escondidos por padrão, como na triagem pela IA"
        >
          <input type="checkbox" checked={todos} onChange={(e) => ir({ todos: e.target.checked ? "1" : null, item: null }, true)} />
          Mostrar tudo
        </label>
        {sel.size > 0 && (
          <span className="flex items-center gap-1.5">
            <span className="chip border-accent text-accent">
              {num(sel.size)} {sel.size === 1 ? "selecionado" : "selecionados"}
              <button className="ml-1 opacity-70 hover:opacity-100" onClick={() => setSel(new Set())} aria-label="Limpar a seleção" title="Limpar a seleção">
                <X className="size-3" />
              </button>
            </span>
            <MenuMarcadores ids={alvo} dica="Põe ou tira marcadores dos registros selecionados" />
          </span>
        )}
        <span className="ml-auto shrink-0 text-muted" data-testid="atividade-contagem">
          {num(total)} {total === 1 ? "registro" : "registros"}
        </span>
      </div>
      {!todos && escondidos > 0 && (
        <p className="text-xs text-faint" data-testid="atividade-escondidos">
          {num(escondidos)} {escondidos === 1 ? "registro escondido" : "registros escondidos"} (navegação, uso de apps e vídeos).{" "}
          <button className="text-accent hover:underline" onClick={() => ir({ todos: "1", item: null }, true)}>
            Mostrar tudo
          </button>
        </p>
      )}
    </div>
  );

  const corpo = lista.isLoading ? (
    <Carregando />
  ) : lista.isError && !itens.length ? (
    <Erro erro={lista.error} />
  ) : itens.length === 0 ? (
    <Vazio titulo="Nenhum registro com esse filtro">
      {!todos && escondidos > 0 ? "Navegação, uso de apps e vídeos estão escondidos: marque “Mostrar tudo”." : "Tire a busca, as datas ou o produto."}
    </Vazio>
  ) : (
    <>
      <Linha
        registros={itens}
        aberto={item}
        marcados={sel}
        podeEditar={podeEditar}
        onClique={clique}
        onSegurar={(r) => setSel((x) => (x.has(r.id) ? x : new Set(x).add(r.id)))}
      />
      {lista.hasNextPage && (
        <button className="btn m-2 w-[calc(100%-1rem)]" onClick={() => void lista.fetchNextPage()} disabled={lista.isFetchingNextPage}>
          {lista.isFetchingNextPage ? "Carregando…" : "Mostrar mais registros"}
        </button>
      )}
    </>
  );

  const painel =
    item == null ? null : (
      <div className={clsx("flex min-w-0 flex-col", pc ? "w-[28rem] max-w-[45%] shrink-0 border-l border-border" : "flex-1")}>
        {!pc ? (
          <div className="border-b border-border px-3 py-2">
            <button className="flex items-center gap-0.5 text-sm font-medium text-accent" onClick={() => abrir(null)}>
              <ChevronLeft className="size-5" /> Atividade
            </button>
          </div>
        ) : (
          <div className="flex justify-end border-b border-border px-2 py-1">
            <button className="btn btn-ghost p-1" onClick={() => abrir(null)} aria-label="Fechar o registro" title="Fechar">
              <X className="size-4" />
            </button>
          </div>
        )}
        {aberto ? (
          <Registro r={aberto} podeEditar={podeEditar} onTirar={(nome) => aplicar([aberto.id], [nome], true)} onInfo={() => setInfo(true)} />
        ) : lista.isLoading || a.local.isLoading ? (
          <Carregando />
        ) : (
          <Vazio titulo="Registro não encontrado">
            Ele pode estar escondido pelo corte padrão, fora do filtro ou ter saído do caso.{" "}
            <Link className="text-accent hover:underline" to="/atividade?todos=1">
              Ver tudo
            </Link>
          </Vazio>
        )}
      </div>
    );

  return (
    <div className="flex h-full" data-testid={pc ? "atividade-pc" : "atividade-celular"}>
      {vazio ? (
        <div className="flex-1">
          <Vazio titulo="Este caso não tem atividade do Google">Entra pela importação do retorno do Google (Minha Atividade).</Vazio>
        </div>
      ) : (
        <>
          {(pc || item == null) && (
            <div className="flex min-w-0 flex-1 flex-col">
              {barra}
              <div className="min-h-0 flex-1 overflow-y-auto">{corpo}</div>
              <p className="border-t border-border px-3 py-1 text-xs text-faint">
                Teclas {emPacote() ? "4 a 9" : "1 a 0"} marcam o registro aberto ou os selecionados. O lugar consultado não é a localização do aparelho.{" "}
                <Link className="text-accent hover:underline" to="/personalizar">
                  Atalhos
                </Link>
              </p>
            </div>
          )}
          {painel}
        </>
      )}
      {info && item != null && <AudioDrawer id={item} onClose={() => setInfo(false)} onSelect={() => undefined} />}
    </div>
  );
}
