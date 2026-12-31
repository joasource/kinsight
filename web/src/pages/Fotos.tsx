import { ExternalLink, Landmark, MapPin, Search, X } from "lucide-react";
import { useCallback, useState } from "react";
import { Link } from "react-router-dom";
import AudioDrawer from "@/components/AudioDrawer";
import { MenuMarcadores } from "@/components/AcoesLote";
import { Carregando, Erro, Vazio } from "@/components/ui";
import { usePC } from "@/lib/celular";
import { nomeFonte, useFontes } from "@/lib/fontes";
import { num } from "@/lib/format";
import { emPacote } from "@/lib/pacote";
import { MidiaAberta } from "./analise/Midia";
import Grade from "./fotos/Grade";
import { POR_PAGINA, useFotos } from "./fotos/useFotos";

/** Fotos e vídeos da nuvem (iCloud e Google Fotos): galeria por mês, com filtros por origem, conta, álbum, tipo, datas e lugar, e
 *  o visualizador da Análise (zoom, setas, informações). "GPS" é a coordenada gravada no arquivo; o "lugar reconhecido" do Google
 *  é um palpite pelo conteúdo da imagem e nunca é tratado como localização. É só uma forma de ver: a foto continua sendo um item
 *  do caso (marcadores, Análise, relatório). */
export default function Fotos() {
  const pc = usePC();
  const f = useFotos();
  const {
    podeEditar,
    ir,
    origem,
    conta,
    album,
    tipo,
    de,
    ate,
    gps,
    lugar,
    apagadas,
    ordem,
    item,
    texto,
    setTexto,
    filtros,
    lista,
    fotos,
    total,
    meses,
    sel,
    setSel,
    alvo,
    alternar,
  } = f;
  const { porId } = useFontes();
  const ancora = useState({ id: null as number | null })[0];
  const fil = filtros.data;
  const contas = fil?.contas ?? [];
  const origens = [...new Set(contas.map((c) => c.app))];
  const filtrado = !!(origem || conta || album || tipo || de || ate || gps || lugar || apagadas || f.q);
  const vazio = !filtros.isLoading && (fil?.total ?? 0) === 0;
  const aberta = item != null ? fotos.find((x) => x.id === item) : undefined;
  const proxima = useCallback(() => lista.hasNextPage && !lista.isFetchingNextPage && !lista.isFetchNextPageError && void lista.fetchNextPage(), [lista]);
  // a foto sem arquivo no caso não tem o que ampliar: abre a gaveta de informações do item
  const noVisualizador = item != null && (aberta ? aberta.anexo_id != null : true);

  const clique = (x: { id: number }, e: React.MouseEvent) => {
    const modificador = e.shiftKey || e.ctrlKey || e.metaKey;
    if ((modificador || (!pc && sel.size > 0)) && podeEditar) {
      window.getSelection()?.removeAllRanges();
      const i = fotos.findIndex((y) => y.id === x.id);
      const j = ancora.id == null ? -1 : fotos.findIndex((y) => y.id === ancora.id);
      if (e.shiftKey && i >= 0 && j >= 0) {
        const faixa = fotos.slice(Math.min(i, j), Math.max(i, j) + 1).map((y) => y.id);
        setSel((s) => new Set([...s, ...faixa]));
      } else alternar(x.id);
      ancora.id = x.id;
      return;
    }
    ancora.id = x.id;
    if (sel.size) setSel(new Set()); // as teclas de marcador valem para a foto aberta, não para uma seleção antiga
    f.abrirFoto(x.id);
  };
  const teclaGrade = (e: React.KeyboardEvent) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a" && podeEditar) {
      e.preventDefault();
      setSel(new Set(fotos.map((x) => x.id)));
    } else if (e.key === "Escape" && sel.size) setSel(new Set());
  };
  const filtro = (novo: Record<string, string | null>) => ir({ ...novo, item: null }, true);

  const barra = (
    <div className="space-y-2 border-b border-border p-3">
      <div className="relative">
        <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-faint" />
        <input
          className="input w-full pl-9"
          placeholder="Buscar pelo nome do arquivo…"
          aria-label="Buscar fotos"
          value={texto}
          onChange={(e) => setTexto(e.target.value)}
        />
      </div>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        {origens.length > 1 && (
          <select
            className="input w-auto min-w-0"
            aria-label="Origem"
            value={origem}
            onChange={(e) => filtro({ origem: e.target.value || null, conta: null, album: null })}
          >
            <option value="">Todas as origens</option>
            {origens.map((o) => (
              <option key={o} value={o}>
                {contas.find((c) => c.app === o)?.origem ?? o}
              </option>
            ))}
          </select>
        )}
        {contas.length > 1 && (
          <select className="input w-auto min-w-0" aria-label="Conta" value={conta} onChange={(e) => filtro({ conta: e.target.value || null })}>
            <option value="">Todas as contas</option>
            {contas
              .filter((c) => !origem || c.app === origem)
              .map((c) => (
                <option key={`${c.app}:${c.id}`} value={c.id ?? ""}>
                  {c.rotulo} ({num(c.n)})
                </option>
              ))}
          </select>
        )}
        {(fil?.albuns.length ?? 0) > 0 && (
          <select className="input w-auto min-w-0" aria-label="Álbum" value={album} onChange={(e) => filtro({ album: e.target.value || null })}>
            <option value="">Todos os álbuns</option>
            {fil!.albuns.map((x) => (
              <option key={x.nome} value={x.nome}>
                {x.nome} ({num(x.n)})
              </option>
            ))}
          </select>
        )}
        <select className="input w-auto" aria-label="Tipo" value={tipo} onChange={(e) => filtro({ tipo: e.target.value || null })}>
          <option value="">Fotos e vídeos</option>
          <option value="foto">Só fotos</option>
          <option value="video">Só vídeos</option>
          <option value="live">Live Photos</option>
        </select>
        <select className="input w-auto" aria-label="Ordem" value={ordem} onChange={(e) => filtro({ ordem: e.target.value === "antigas" ? "antigas" : null })}>
          <option value="recentes">Mais recentes primeiro</option>
          <option value="antigas">Mais antigas primeiro</option>
        </select>
      </div>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <label className="flex items-center gap-1 text-muted">
          De
          <input type="date" className="input w-auto" aria-label="De" value={de} onChange={(e) => filtro({ de: e.target.value || null })} />
        </label>
        <label className="flex items-center gap-1 text-muted">
          até
          <input type="date" className="input w-auto" aria-label="Até" value={ate} onChange={(e) => filtro({ ate: e.target.value || null })} />
        </label>
        {(de || ate) && (
          <button className="btn btn-ghost px-2 py-1 text-xs" onClick={() => filtro({ de: null, ate: null })}>
            <X className="size-3.5" /> Limpar datas
          </button>
        )}
        {(fil?.com_gps ?? 0) > 0 && (
          <label
            className="flex items-center gap-1 text-muted"
            title="Fotos com a coordenada gravada no próprio arquivo (EXIF), segundo a ficha do Google Fotos"
          >
            <input type="checkbox" checked={gps} onChange={(e) => filtro({ gps: e.target.checked ? "1" : null })} />
            <MapPin className="size-3.5" /> Com GPS ({num(fil!.com_gps)})
          </label>
        )}
        {(fil?.com_lugar ?? 0) > 0 && (
          <label
            className="flex items-center gap-1 text-muted"
            title="O Google reconheceu um lugar pelo conteúdo da imagem: é um palpite, não diz onde a foto foi feita"
          >
            <input type="checkbox" checked={lugar} onChange={(e) => filtro({ lugar: e.target.checked ? "1" : null })} />
            <Landmark className="size-3.5" /> Lugar reconhecido ({num(fil!.com_lugar)})
          </label>
        )}
        {(fil?.apagadas ?? 0) > 0 && (
          <label className="flex items-center gap-1 text-muted">
            <input type="checkbox" checked={apagadas} onChange={(e) => filtro({ apagadas: e.target.checked ? "1" : null })} />
            Só apagadas ({num(fil!.apagadas)})
          </label>
        )}
        {sel.size > 0 && (
          <span className="flex items-center gap-1.5">
            <span className="chip border-accent text-accent">
              {num(sel.size)} {sel.size === 1 ? "selecionada" : "selecionadas"}
              <button className="ml-1 opacity-70 hover:opacity-100" onClick={() => setSel(new Set())} aria-label="Limpar a seleção" title="Limpar a seleção">
                <X className="size-3" />
              </button>
            </span>
            <MenuMarcadores ids={alvo} dica="Põe ou tira marcadores das fotos selecionadas" />
          </span>
        )}
        <span className="ml-auto shrink-0 text-muted" data-testid="fotos-contagem">
          {num(total)} {total === 1 ? "foto ou vídeo" : "fotos e vídeos"}
        </span>
      </div>
    </div>
  );

  const corpo =
    lista.isLoading || f.local.isLoading ? (
      <Carregando />
    ) : lista.isError && !fotos.length ? (
      <Erro erro={lista.error} />
    ) : fotos.length === 0 ? (
      <Vazio titulo="Nenhuma foto com esse filtro">Tire a busca, as datas ou os filtros.</Vazio>
    ) : (
      <Grade
        fotos={fotos}
        meses={meses}
        total={total}
        aberta={item}
        marcadas={sel}
        pc={pc}
        podeEditar={podeEditar}
        onFim={proxima}
        onClique={clique}
        onMarcar={(x) => {
          alternar(x.id);
          ancora.id = x.id;
        }}
        onSegurar={podeEditar ? (x) => (setSel((s) => (s.has(x.id) ? s : new Set(s).add(x.id))), (ancora.id = x.id)) : undefined}
        onTecla={teclaGrade}
      />
    );

  const nomeDaFonte = (id: number) => nomeFonte(porId.get(id), id);
  const pronto = noVisualizador && f.itensJanela.some((x) => x.id === item);
  return (
    <div className="flex h-full flex-col" data-testid={pc ? "fotos-pc" : "fotos-celular"}>
      {filtros.isError && !fil ? (
        <Erro erro={filtros.error} />
      ) : vazio ? (
        <Vazio titulo="Este caso não tem fotos da nuvem">Entram pela importação do retorno da Apple (fototeca do iCloud) e do Google (Google Fotos).</Vazio>
      ) : (
        <>
          {barra}
          {corpo}
          <p className="border-t border-border px-3 py-1 text-xs text-faint">
            Teclas {emPacote() ? "4 a 9" : "1 a 0"} marcam a foto aberta ou as selecionadas. GPS é a coordenada gravada no arquivo; o lugar reconhecido pelo
            Google é palpite.{" "}
            <Link className="text-accent hover:underline" to="/personalizar">
              Atalhos
            </Link>
            {filtrado && fotos.length > 0 && ` · mostrando ${num(fotos.length)} de ${num(total)} (${POR_PAGINA} por página)`}
          </p>
        </>
      )}
      {pronto && item != null && (
        <MidiaAberta
          itens={f.itensJanela}
          deslocamento={f.janela.ini}
          aberta={{ item, k: f.k }}
          total={total}
          termos={[]}
          nomeFonte={nomeDaFonte}
          temMais={!!lista.hasNextPage && f.janela.ids.length > 1}
          onMais={proxima}
          onTrocar={(n) => {
            f.setK(n);
            if (n.item !== item) f.abrirFoto(n.item);
          }}
          onClose={() => f.abrirFoto(null)}
          acoes={
            <>
              <Link className="btn btn-ghost px-2 py-0.5 text-xs text-white" to={`/analise?conteudo=fotos&audio=${item}`} title="Abrir o item na Análise">
                <ExternalLink className="size-3.5" /> Abrir na Análise
              </Link>
            </>
          }
        />
      )}
      {item != null && !noVisualizador && <AudioDrawer id={item} onClose={() => f.abrirFoto(null)} onSelect={(id) => f.abrirFoto(id)} />}
      {pronto === false && noVisualizador && item != null && <span className="sr-only">Carregando a foto…</span>}
    </div>
  );
}
