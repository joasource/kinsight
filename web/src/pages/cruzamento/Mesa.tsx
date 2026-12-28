import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Columns2, Copy, RotateCcw, Rows2 } from "lucide-react";
import type { DockviewApi } from "dockview-react";
import { api } from "@/api/client";
import type { Cruzamento } from "@/api/types";
import { useToast, Vazio } from "@/components/ui";
import type { Disposicao } from "@/lib/analise";
import { num } from "@/lib/format";
import { pacoteTemMomentosForaDoPadrao } from "@/lib/pacote";
import { definir, usePreferencias } from "@/lib/preferencias";
import { Mesa as MesaDoca, Minimizados, useEstadoMesa, type InfoPainel } from "@/pages/analise/Doca";
import { BotaoLimpar } from "@/pages/analise/PainelFiltros";
import { AvisosGoogle, EmailsEmContas } from "./Avisos";
import { PaginaSemCruzar } from "./Coluna";
import { CRITERIO, type Fontes, nomeF } from "./comum";
import { Detalhe, type Escolhido } from "./Detalhe";
import { MesmoAparelho } from "./Dialogos";
import {
  chaveArquivo,
  chaveDialogo,
  chaveMomento,
  chaveNumero,
  comEscolhas,
  type Escolhas,
  filtrar,
  filtrosLigados,
  lerEscolhas,
  type Ordem,
  SEM_FILTROS,
  totalDoEscopo,
} from "./escolhas";
import { PainelFiltrosDoCruzamento } from "./Filtros";
import { PainelFontes } from "./Fontes";
import type { EstadoDaGrade } from "./Grade";
import { Mapa, type Medida } from "./Mapa";
import { CONSULTA_DOS_MOMENTOS, type Tipo } from "./Momentos";
import { gruposDoCruzamento, montar, NOMES, nomeDoPainel, VISOES, type Visao } from "./paineis";
import { VisaoArquivos, VisaoDialogos, VisaoMomentos, VisaoNumeros } from "./Visoes";

const lista = (nomes: string[]) => (nomes.length > 1 ? `${nomes.slice(0, -1).join(", ")} e ${nomes.at(-1)}` : nomes[0]);

const totalDeAvisos = (c: Cruzamento) =>
  (c.emails_em_contas?.length ?? 0) +
  (c.dados_google ? c.dados_google.imeis_ufdr.length + c.dados_google.recuperacao.length : 0) +
  (c.aparelhos_google?.length ?? 0) +
  (c.mesmo_aparelho?.length ?? 0) +
  (Object.keys(c.duplicatas ?? {}).length ? 1 : 0);

function Avisos({ c, fontes }: { c: Cruzamento; fontes: Fontes }) {
  const repetidas = Object.entries(c.duplicatas ?? {});
  if (!totalDeAvisos(c)) return <Vazio titulo="Nenhum aviso" />;
  return (
    <div className="space-y-3 p-3">
      {!!c.emails_em_contas?.length && <EmailsEmContas lista={c.emails_em_contas} />}
      <AvisosGoogle c={c} />
      {!!c.mesmo_aparelho?.length && <MesmoAparelho lista={c.mesmo_aparelho} fontes={fontes} />}
      {repetidas.length > 0 && (
        <p className="text-xs text-muted">
          Mensagens repetidas entre as fontes (ficam no caso, cada uma com a sua origem, e contam uma vez):{" "}
          {repetidas.map(([k, v]) => `${num(v)} pelo ${CRITERIO[k] ?? k}`).join("; ")}.
        </p>
      )}
    </div>
  );
}

/** A mesa do computador, com a moldura da Análise: painéis que o analista move, minimiza e maximiza. A página não rola. */
export function Mesa() {
  const toast = useToast();
  const prefs = usePreferencias();
  const [sp, setSp] = useSearchParams();
  const [grupos] = useState(() => gruposDoCruzamento(pacoteTemMomentosForaDoPadrao()));
  const mesa = useEstadoMesa(nomeDoPainel, grupos, { arranjo: "cruzamento.layout", disposicao: "cruzamento.disposicao", montar });
  const ve = (id: string) => mesa.visiveis.has(id);
  /** Mostra o painel que não está à vista; o que está maximizado por cima dele volta ao tamanho. */
  const mostrar = (id: string) => {
    if (ve(id)) return;
    if (mesa.api?.hasMaximizedGroup()) mesa.api.exitMaximizedGroup();
    mesa.mostrar(id);
  };

  // A consulta é da página, não de um painel: tudo lê a mesma, e mover ou trocar de painel não consulta de novo.
  const q = useQuery({ queryKey: ["cruzamento"], queryFn: () => api.get<Cruzamento>("/cruzamento") });
  const c = q.data;
  const fontes: Fontes = new Map((c?.fontes ?? []).map((f) => [f.id, f]));
  const lidas = lerEscolhas(sp);
  const visoes = VISOES.filter((v) => grupos.vis.includes(v));
  // fonte que saiu do caso (ou marcação num caso de dois aparelhos, em que ela não filtra) deixa de valer
  const e: Escolhas = {
    ...lidas,
    ver: visoes.includes(lidas.ver) ? lidas.ver : "numeros",
    fontes: c?.pares ? lidas.fontes.filter((f) => fontes.has(f)) : [],
  };
  const mudar = (m: Partial<Escolhas>) => {
    setSp((p) => comEscolhas(p, m), { replace: true });
    if (m.ver) mostrar(m.ver);
    if (m.sel) mostrar("detalhe");
  };

  // A URL e as abas andam juntas. Na abertura, o ``ver`` do link vence o arranjo guardado; depois, trocar de aba
  // leva a URL junto. Um efeito só, para um lado não desfazer o outro antes de a mesa se atualizar.
  const aplicadaEm = useRef<DockviewApi | null>(null);
  useEffect(() => {
    if (!mesa.api) return;
    if (aplicadaEm.current !== mesa.api) {
      aplicadaEm.current = mesa.api;
      if (sp.has("ver")) mostrar(e.ver);
      if (e.sel) mostrar("detalhe");
      return;
    }
    const vista = visoes.find(ve);
    // com o grupo da visão da URL minimizado (ou coberto por um maximizado) ela só está escondida: fica na URL
    if (!vista || ve(e.ver) || !mesa.api.getPanel(e.ver)?.group.api.isVisible) return;
    setSp((p) => comEscolhas(p, { ver: vista }), { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- só quando a mesa muda: a URL já mudada não pode ser desfeita
  }, [mesa.api, mesa.visiveis]);

  // Ordem, página, medida do mapa e tipo de momento ficam aqui: o dockview desmonta o painel escondido.
  const [ordens, setOrdens] = useState<Partial<Record<Visao, Ordem>>>({});
  const filtroAtual = JSON.stringify([e.fontes, e.q, e.numeros, e.faltam, e.tipos]);
  const [paginas, setPaginas] = useState<{ filtro: string; de: Partial<Record<Visao, number>> }>({ filtro: filtroAtual, de: {} });
  // trocar filtro ou fontes volta à primeira página
  if (paginas.filtro !== filtroAtual) setPaginas({ filtro: filtroAtual, de: {} });
  const [medida, setMedida] = useState<Medida>("conversa");
  const [tipoEscolhido, setTipo] = useState<Tipo | null>(null);
  const tipo = tipoEscolhido ?? (e.sel?.startsWith("m:") ? (e.sel.slice(2).split("|")[0] as Tipo) : "pico");
  // o campo de busca guarda o que se digita; a URL mudada por fora (Limpar, um link) vence
  const [busca, setBusca] = useState({ url: e.q, texto: e.q });
  if (busca.url !== e.q) setBusca({ url: e.q, texto: e.q });

  const temMomentos = grupos.vis.includes("momentos");
  // só com a aba à vista (ou com um momento aberto no detalhe): é a consulta mais cara da página
  const momentos = useQuery({ ...CONSULTA_DOS_MOMENTOS, enabled: temMomentos && !!c?.varias && (ve("momentos") || !!e.sel?.startsWith("m:")) });

  if (q.isLoading || q.error || !c?.varias) return <PaginaSemCruzar carregando={q.isLoading} erro={q.error} c={c} />;

  const r = filtrar(c, fontes, e);
  const grade = (v: Visao): EstadoDaGrade => ({
    ordem: ordens[v] ?? null,
    onOrdem: (o) => setOrdens((x) => ({ ...x, [v]: o })),
    pagina: paginas.de[v] ?? 1,
    onPagina: (p) => setPaginas((x) => ({ ...x, de: { ...x.de, [v]: p } })),
    sel: e.sel,
    onEscolher: (sel) => mudar({ sel }),
  });

  /** A linha escolhida vem das listas inteiras: sair do filtro não fecha o detalhe. */
  const escolhido = ((): Escolhido | null => {
    if (!e.sel) return null;
    const numero = c.numeros?.find((x) => chaveNumero(x) === e.sel);
    if (numero) return { de: "numero", x: numero };
    const grupo = c.grupos?.find((x) => chaveDialogo(x) === e.sel);
    const dialogo = grupo ?? c.entre_aparelhos?.find((x) => chaveDialogo(x) === e.sel);
    if (dialogo) return { de: "dialogo", x: dialogo, grupo: !!grupo };
    const arquivo = c.arquivos?.find((x) => chaveArquivo(x) === e.sel);
    if (arquivo) return { de: "arquivo", x: arquivo };
    const m = momentos.data && [...momentos.data.pico, ...momentos.data.silencio, ...momentos.data.apagadas].find((x) => chaveMomento(x) === e.sel);
    return m ? { de: "momento", x: m } : null;
  })();

  // A contagem das abas: o total do servidor quando ele existe para o recorte; senão, o que está na lista.
  const contagem = (v: Visao | "avisos"): number | null => {
    if (v === "numeros") return (e.q.trim() || e.numeros.length ? null : totalDoEscopo(c, e.fontes, "numeros")) ?? r.achado.numeros.length;
    if (v === "arquivos") return (e.tipos.length ? null : totalDoEscopo(c, e.fontes, "arquivos")) ?? r.achado.arquivos.length;
    if (v === "grupos" || v === "entre") return r.achado[v].length;
    if (v === "avisos") return totalDeAvisos(c) || null;
    return null;
  };
  const info = (id: string): InfoPainel => {
    const n = contagem(id as Visao);
    return {
      rotulo:
        n === null ? (
          NOMES[id]
        ) : (
          <>
            {NOMES[id]}
            <span className="ml-1.5 text-muted tabular-nums">{num(n)}</span>
          </>
        ),
      nome: nomeDoPainel(id),
      filtrando: id === "fontes" ? e.fontes.length > 0 : id === "filtros" && (e.numeros.length > 0 || e.faltam || e.tipos.length > 0),
    };
  };

  const conteudo = (id: string): React.ReactNode => {
    switch (id) {
      case "fontes":
        return <PainelFontes lista={c.fontes} marcadas={e.fontes} onMarcar={c.pares ? (ids) => mudar({ fontes: ids }) : undefined} />;
      case "filtros":
        return <PainelFiltrosDoCruzamento e={e} r={r} fontes={fontes} mudar={mudar} />;
      case "numeros":
        return <VisaoNumeros c={c} linhas={r.achado.numeros} noEscopo={r.escopo.numeros.length} marcadas={e.fontes} fontes={fontes} grade={grade("numeros")} />;
      case "grupos":
      case "entre":
        return (
          <VisaoDialogos
            // cada visão com o seu cursor de linhas
            key={id}
            qual={id}
            linhas={r.achado[id]}
            noEscopo={r.escopo[id].length}
            marcadas={e.fontes}
            fontes={fontes}
            grade={grade(id)}
          />
        );
      case "arquivos":
        return (
          <VisaoArquivos c={c} linhas={r.achado.arquivos} noEscopo={r.escopo.arquivos.length} marcadas={e.fontes} fontes={fontes} grade={grade("arquivos")} />
        );
      case "mapa":
        return c.pares ? (
          <Mapa
            pares={c.pares}
            fontes={fontes}
            par={e.fontes.length === 2 ? [e.fontes[0], e.fontes[1]] : null}
            onPar={(p) => mudar({ fontes: p ?? [] })}
            emPainel={{ medida, onMedida: setMedida }}
          />
        ) : (
          <Vazio titulo="O mapa aparece com três aparelhos ou mais" />
        );
      case "momentos":
        return (
          <VisaoMomentos
            d={momentos.data}
            erro={momentos.error}
            tipo={tipo}
            onTipo={(t) => {
              setTipo(t);
              setPaginas((x) => ({ ...x, de: { ...x.de, momentos: 1 } }));
            }}
            marcadas={e.fontes}
            grade={grade("momentos")}
          />
        );
      case "detalhe":
        return <Detalhe escolhido={escolhido} fontes={fontes} onFechar={() => mudar({ sel: null })} />;
      case "avisos":
        return <Avisos c={c} fontes={fontes} />;
      default:
        return null;
    }
  };

  const vertical = prefs["cruzamento.disposicao"] === "vertical";
  // Disposição padrão: monta do zero (o arranjo próprio some, mas o aviso tem Desfazer).
  const restaurar = (d: Disposicao) => {
    definir("cruzamento.disposicao", d);
    const antes = mesa.restaurar(d);
    if (antes) toast(`Disposição ${d} padrão.`, "ok", { rotulo: "Desfazer", fazer: () => mesa.desfazer(antes) });
  };
  const botao = "btn btn-ghost px-2 py-1 text-xs";
  const repetidas = Object.values(c.duplicatas ?? {}).reduce((a, b) => a + b, 0);
  const marcadas = e.fontes.map((f) => nomeF(fontes.get(f), f));

  const resumo = marcadas.length
    ? `Mostrando só o que há em comum entre ${lista(marcadas.length > 1 ? marcadas : [...marcadas, "as outras fontes"])}`
    : `${num(c.fontes.length)} fontes`;

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-border px-4 py-1.5 text-sm">
        <h1 className="font-semibold" title="O que os aparelhos e backups do caso têm em comum: conversas entre eles, grupos, números e arquivos.">
          Cruzamento de fontes
        </h1>
        <input
          type="search"
          className="input w-48 py-1 text-xs"
          placeholder="Nome ou telefone"
          aria-label="Buscar nome ou telefone"
          value={busca.texto}
          onChange={(ev) => {
            const texto = ev.target.value;
            setBusca({ url: texto, texto });
            mudar({ q: texto, ver: "numeros" });
          }}
        />
        <span className={clsx("min-w-0 flex-1 truncate text-muted", marcadas.length > 0 && "text-xs")} role="status" title={resumo}>
          {resumo}
        </span>
        <div className="ml-auto flex flex-wrap items-center gap-1">
          <BotaoLimpar n={filtrosLigados(e)} onLimpar={() => mudar(SEM_FILTROS)} />
          <button
            type="button"
            className={botao}
            onClick={() => restaurar(vertical ? "horizontal" : "vertical")}
            title={`Montar a disposição padrão ${vertical ? "horizontal" : "vertical"} (o arranjo atual dá para desfazer)`}
          >
            {vertical ? <Columns2 className="size-3.5" /> : <Rows2 className="size-3.5" />} {vertical ? "Vertical" : "Horizontal"}
          </button>
          <button
            type="button"
            className={botao}
            onClick={() => restaurar(vertical ? "vertical" : "horizontal")}
            disabled={prefs["cruzamento.layout"].length === 0}
            title="Voltar os painéis à disposição padrão: lugares, tamanhos, minimizados e flutuantes"
          >
            <RotateCcw className="size-3.5" /> Restaurar
          </button>
        </div>
      </div>

      <MesaDoca conteudo={{ info, conteudo, acoes: () => null }} aoPronto={mesa.aoPronto} />
      <div className="flex min-w-0 items-center gap-4 border-t border-border bg-surface-2 px-4 py-1 text-xs text-muted">
        <Minimizados estado={mesa} nome={nomeDoPainel} />
        {repetidas > 0 && (
          <button type="button" className="ml-auto flex shrink-0 items-center gap-1.5 hover:text-text" onClick={() => mostrar("avisos")}>
            <Copy className="size-3.5 flex-none" /> {num(repetidas)} {repetidas === 1 ? "mensagem repetida não conta" : "mensagens repetidas não contam"} duas
            vezes
          </button>
        )}
      </div>
    </div>
  );
}
