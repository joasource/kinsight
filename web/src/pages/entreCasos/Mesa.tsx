import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Ban, CircleX, Columns2, Download, RotateCcw, Rows2, Search, TriangleAlert } from "lucide-react";
import type { DockviewApi } from "dockview-react";
import { api } from "@/api/client";
import type { CasoDoCruzamento, CruzamentoEntreCasos } from "@/api/types";
import { Carregando, Erro, useToast, Vazio } from "@/components/ui";
import type { Disposicao } from "@/lib/analise";
import { useAuth } from "@/lib/auth";
import { num } from "@/lib/format";
import { definir, usePreferencias } from "@/lib/preferencias";
import { Mesa as MesaDoca, Minimizados, useEstadoMesa, type InfoPainel } from "@/pages/analise/Doca";
import { BotaoLimpar } from "@/pages/analise/PainelFiltros";
import { AVISO, casosEscolhidos, comEscolhas, type Escolhas, lerEscolhas, plural, textosDeAviso } from "./comum";
import { Descartados } from "./Descartados";
import { FiltroForca, FiltroPapel, filtrosAtivos, FiltroTipo, semFiltros } from "./Filtros";
import { Ignorados } from "./Ignorados";
import { Ligacoes } from "./Ligacoes";
import { LinhaTempo } from "./LinhaTempo";
import { Matriz } from "./Matriz";
import { type Comparando, Mensagens, SEM_COMPARACAO } from "./Mensagens";
import { GRUPOS, montar, NOMES, nomeDoPainel, VISOES_DE_CHAVES } from "./paineis";
import { Planilha } from "./Planilha";
import { Provas } from "./Provas";
import { SeletorCasos } from "./SeletorCasos";
import { SemOQueCruzar } from "./SemOQueCruzar";
import { Tabela } from "./Tabela";

const POR_PAGINA = 100;
const VISOES: readonly Escolhas["ver"][] = GRUPOS.vis;

/** A mesa do computador, com a moldura da Análise: painéis que o analista move, minimiza e maximiza. A página não rola. */
export function Mesa() {
  const { admin } = useAuth();
  const toast = useToast();
  const prefs = usePreferencias();
  const [sp, setSp] = useSearchParams();
  const e = lerEscolhas(sp);
  const mesa = useEstadoMesa(nomeDoPainel, GRUPOS, { arranjo: "entre_casos.layout", disposicao: "entre_casos.disposicao", montar });
  const ve = (id: string) => mesa.visiveis.has(id);
  /** Mostra o painel que não está à vista; o que está maximizado por cima dele volta ao tamanho. */
  const mostrar = (id: string) => {
    if (ve(id)) return;
    if (mesa.api?.hasMaximizedGroup()) mesa.api.exitMaximizedGroup();
    mesa.mostrar(id);
  };
  const mudar = (m: Partial<Escolhas>) => {
    setSp((p) => comEscolhas(p, m), { replace: true });
    if (m.ver) mostrar(m.ver);
    if (m.chave) mostrar("provas");
  };
  const [texto, setTexto] = useState("");
  const [verIgnorados, setVerIgnorados] = useState(false);
  const [verDescartados, setVerDescartados] = useState(false);
  const [verPlanilha, setVerPlanilha] = useState(false);
  const [comparando, setComparando] = useState<Comparando>(SEM_COMPARACAO);

  // A URL e as abas andam juntas. Na abertura, o ``ver`` do link vence o arranjo guardado; depois, trocar de aba
  // leva a URL junto. Um efeito só, para um lado não desfazer o outro antes de a mesa se atualizar.
  const aplicadaEm = useRef<DockviewApi | null>(null);
  useEffect(() => {
    if (!mesa.api) return;
    if (aplicadaEm.current !== mesa.api) {
      aplicadaEm.current = mesa.api;
      if (sp.has("ver")) mostrar(e.ver);
      if (e.chave) mostrar("provas");
      return;
    }
    const vista = VISOES.find(ve);
    // com o grupo da visão da URL minimizado (ou coberto por um maximizado) ela só está escondida: fica na URL
    if (!vista || ve(e.ver) || !mesa.api.getPanel(e.ver)?.group.api.isVisible) return;
    setSp((p) => comEscolhas(p, { ver: vista }), { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- só quando a mesa muda: a URL já mudada não pode ser desfeita
  }, [mesa.api, mesa.visiveis]);

  const casosQ = useQuery({ queryKey: ["entre-casos-casos"], queryFn: () => api.get<CasoDoCruzamento[]>("/entre-casos/casos") });
  const casos = casosQ.data ?? [];
  const participantes = casos.filter((c) => c.participa);
  // A consulta é da página, não de um painel: a tabela, a matriz, as ligações e a linha do tempo leem a mesma, e
  // mover ou trocar de painel não cruza (nem audita) de novo. Só com alguma delas à vista.
  const cruzamento = VISOES_DE_CHAVES.some(ve);
  const escolhidos = casosEscolhidos(
    e,
    participantes.map((c) => c.slug),
  );
  // Um só marcado: o que ele tem em comum com os outros (vão todos); dois ou mais: só entre eles.
  const foco = escolhidos.length === 1 ? escolhidos[0] : undefined;
  const escolha = escolhidos.length > 1 ? escolhidos.join(",") : undefined;
  const comparados = escolha ? participantes.filter((c) => escolhidos.includes(c.slug)) : participantes;
  // Índice refeito (ou que envelheceu) muda a chave das consultas: o resultado se atualiza sem repetir auditoria à toa.
  const versao = comparados.map((c) => `${c.slug} ${c.atualizado_em} ${c.situacao}`).join("|");
  const cruzar = participantes.length >= 2;
  const params = {
    casos: escolha,
    foco,
    tipos: e.tipos.join(",") || undefined,
    forcas: e.forcas.join(","),
    papeis: e.papeis.join(",") || undefined,
    decisao: e.decisao ?? undefined,
    incluir_circulacao: e.circulacao || undefined,
    incluir_sugestoes: e.sugestoes || undefined,
    ordenar: e.ordenar === "forca" ? undefined : e.ordenar,
    direcao: e.direcao ?? undefined,
    facetas: true,
    limite: POR_PAGINA,
    offset: (e.pagina - 1) * POR_PAGINA,
  };
  const q = useQuery({
    queryKey: ["entre-casos-cruzar", versao, params],
    queryFn: () => api.get<CruzamentoEntreCasos>("/entre-casos", params),
    enabled: cruzar && cruzamento,
    staleTime: Infinity,
    retry: false,
    placeholderData: keepPreviousData,
  });
  const r = cruzar ? q.data : undefined;
  // Descartar ou ignorar encurta a lista: a página que ficou além do fim volta para a última.
  const alem = !!r && r.offset > 0 && r.offset >= r.total;
  const ultima = r ? Math.max(1, Math.ceil(r.total / POR_PAGINA)) : 1;
  useEffect(() => {
    if (alem) setSp((p) => comEscolhas(p, { pagina: ultima }), { replace: true });
  }, [alem, ultima, setSp]);
  const nomeDoFoco = participantes.find((c) => c.slug === foco)?.nome;
  /** Da matriz (ou das ligações) para a tabela só com aqueles dois casos; o par que é o conjunto inteiro é o mesmo que todos. */
  const escolherPar = (par: string[], tipo?: string) =>
    mudar({
      casos: par.length === participantes.length ? [] : par,
      fora: [],
      chave: null,
      ver: "chaves",
      ...(tipo ? { tipos: [tipo] } : {}),
    });

  const ativos = filtrosAtivos(e);
  const info = (id: string): InfoPainel => ({
    rotulo: NOMES[id],
    nome: nomeDoPainel(id),
    filtrando: id === "tipo" ? ativos.tipo : id === "forca" ? ativos.forca : id === "papel" && ativos.papel,
  });

  /** O corpo de uma visão das chaves: cada uma com o seu carregando, erro e vazio, porque podem estar lado a lado. */
  const doCruzamento = (vazio: (r: CruzamentoEntreCasos) => boolean, desenhar: (r: CruzamentoEntreCasos) => React.ReactNode) => {
    if (q.error)
      return (
        <div className="p-4">
          <Erro erro={q.error} />
        </div>
      );
    if (!r) return <Carregando texto="Cruzando os casos…" />;
    if (vazio(r))
      return (
        <Vazio titulo="Nada em comum com esses filtros">
          {!e.forcas.includes("fraca") && r.totais.fraca > 0 && "Há coincidências fracas: marque Fraca para vê-las."}
        </Vazio>
      );
    return desenhar(r);
  };
  /** Tabela e linha do tempo: as chaves da página, com os avisos em cima e a paginação embaixo. */
  const lista = (desenhar: (r: CruzamentoEntreCasos) => React.ReactNode) => (
    <div className="flex h-full flex-col">
      {r && textosDeAviso(r).length > 0 && (
        <div className="flex-none border-b border-warn/40 px-3 py-1">
          {textosDeAviso(r).map((t) => (
            <div key={t} role="status" className="flex items-start gap-1.5 text-xs">
              <TriangleAlert className="mt-0.5 size-3.5 flex-none text-warn" /> {t}
            </div>
          ))}
        </div>
      )}
      <div className="min-h-0 flex-1 overflow-auto">{doCruzamento((x) => x.chaves.length === 0, desenhar)}</div>
      {r && r.total > POR_PAGINA && (
        <nav className="flex flex-none items-center justify-center gap-3 border-t border-border py-1 text-xs" aria-label="Páginas">
          <button type="button" className="btn py-1 text-xs" disabled={e.pagina <= 1} onClick={() => mudar({ pagina: e.pagina - 1 })}>
            Anterior
          </button>
          <span className="tabular-nums text-muted">
            {num(r.offset + 1)}–{num(Math.min(r.offset + POR_PAGINA, r.total))} de {num(r.total)}
          </span>
          <button type="button" className="btn py-1 text-xs" disabled={r.offset + POR_PAGINA >= r.total} onClick={() => mudar({ pagina: e.pagina + 1 })}>
            Próxima
          </button>
        </nav>
      )}
    </div>
  );

  const conteudo = (id: string): React.ReactNode => {
    switch (id) {
      case "tipo":
        return <FiltroTipo e={e} r={r} mudar={mudar} />;
      case "forca":
        return <FiltroForca e={e} r={r} mudar={mudar} />;
      case "papel":
        return <FiltroPapel e={e} r={r} mudar={mudar} />;
      case "chaves":
        return lista((x) => <Tabela r={x} casos={casos} e={e} mudar={mudar} />);
      case "tempo":
        return lista((x) => <LinhaTempo r={x} casos={casos} e={e} mudar={mudar} />);
      // nas visões por par, um par pode ter em comum o que o cruzamento de todos oculta
      case "matriz":
        return doCruzamento(
          (x) => !x.matriz?.length,
          (x) => <Matriz r={x} casos={casos} foco={foco} onPar={escolherPar} />,
        );
      case "ligacoes":
        return doCruzamento(
          (x) => !x.matriz?.length,
          (x) => (
            <Ligacoes r={x} casos={casos} foco={foco} onPar={escolherPar} onCaso={(slug) => mudar({ casos: [slug], fora: [], chave: null, ver: "chaves" })} />
          ),
        );
      case "mensagens":
        return (
          <div className="h-full space-y-3 overflow-y-auto p-4">
            <Mensagens casos={comparados} estado={comparando} onEstado={setComparando} />
          </div>
        );
      case "provas":
        return (
          <Provas
            consulta={e.chave ? { chave: e.chave, casos: escolha, sugestoes: e.sugestoes, versao } : null}
            escrita={new Set(casos.filter((c) => c.nivel === "escrita").map((c) => c.slug))}
            admin={admin}
            onFechar={() => mudar({ chave: null })}
          />
        );
      default:
        return null;
    }
  };

  const vertical = prefs["entre_casos.disposicao"] === "vertical";
  // Disposição padrão: monta do zero (o arranjo próprio some, mas o aviso tem Desfazer).
  const restaurar = (d: Disposicao) => {
    definir("entre_casos.disposicao", d);
    const antes = mesa.restaurar(d);
    if (antes) toast(`Disposição ${d} padrão.`, "ok", { rotulo: "Desfazer", fazer: () => mesa.desfazer(antes) });
  };
  const comMesa = !casosQ.isLoading && !casosQ.error && cruzar;
  const botao = "btn btn-ghost px-2 py-1 text-xs";

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-border px-4 py-1.5 text-sm">
        <h1 className="font-semibold" title="O que os seus casos têm em comum, com as provas.">
          Cruzamento entre casos
        </h1>
        {!casosQ.isLoading && !casosQ.error && (
          <>
            {/* as provas abertas são lidas de novo só se o analista clicar: cada leitura vai para a auditoria */}
            <SeletorCasos casos={casos} escolhidos={escolhidos} onChange={(v) => mudar({ casos: v, fora: [], chave: null })} />
            <form
              className="flex min-w-0 flex-[0_1_22rem] gap-2"
              onSubmit={(ev) => {
                ev.preventDefault();
                if (texto.trim()) mudar({ chave: texto.trim(), ver: "chaves" });
              }}
            >
              <input
                className="input min-w-0 flex-1 py-1 text-xs"
                aria-label="Onde aparece"
                placeholder="Onde aparece: número, CPF, placa, arquivo…"
                title="Número, CPF, e-mail, placa, IMEI, grupo ou arquivo. Para arquivo, o SHA-256; para grupo, o identificador que termina em @g.us. Valor ambíguo: escreva tipo:valor, como cpf:000…"
                maxLength={600}
                value={texto}
                disabled={!cruzar}
                onChange={(ev) => setTexto(ev.target.value)}
              />
              <button className="btn btn-primary py-1 text-xs" disabled={!cruzar || !texto.trim()}>
                <Search className="size-3.5" /> Procurar
              </button>
            </form>
          </>
        )}
        {cruzamento && r && (
          <span className="text-muted" role="status">
            {plural(r.total, "chave em comum", "chaves em comum")}
            {nomeDoFoco && ` entre ${nomeDoFoco} e os outros`}
          </span>
        )}
        <div className="ml-auto flex flex-wrap items-center gap-1">
          {comMesa && <BotaoLimpar n={ativos.n} onLimpar={() => mudar(semFiltros(e))} />}
          <button
            type="button"
            className={botao}
            disabled={!cruzar}
            title={cruzar ? "Baixa em XLSX o que você confirmou, com as provas" : "São precisos pelo menos dois casos participando"}
            onClick={() => setVerPlanilha(true)}
          >
            <Download className="size-3.5" /> Baixar planilha
          </button>
          <button type="button" className={botao} onClick={() => setVerDescartados(true)}>
            <CircleX className="size-3.5" /> Descartados
          </button>
          {admin && (
            <button type="button" className={botao} onClick={() => setVerIgnorados(true)}>
              <Ban className="size-3.5" /> Chaves ignoradas
            </button>
          )}
          {comMesa && (
            <>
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
                disabled={prefs["entre_casos.layout"].length === 0}
                title="Voltar os painéis à disposição padrão: lugares, tamanhos, minimizados e flutuantes"
              >
                <RotateCcw className="size-3.5" /> Restaurar
              </button>
            </>
          )}
        </div>
      </div>

      {casosQ.isLoading ? (
        <Carregando />
      ) : casosQ.error ? (
        <div className="p-4">
          <Erro erro={casosQ.error} />
        </div>
      ) : !cruzar ? (
        <div className="min-h-0 flex-1 overflow-y-auto p-4">
          <SemOQueCruzar casos={casos} seletor />
        </div>
      ) : (
        <>
          <MesaDoca conteudo={{ info, conteudo, acoes: () => null }} aoPronto={mesa.aoPronto} />
          <div className="flex min-w-0 items-center gap-4 border-t border-border bg-surface-2 px-4 py-1 text-xs text-muted">
            <Minimizados estado={mesa} nome={nomeDoPainel} />
            <span className="ml-auto flex shrink-0 items-center gap-1.5" title={AVISO}>
              <TriangleAlert className="size-3.5 flex-none text-warn" /> coincidência não prova relação
            </span>
          </div>
        </>
      )}
      {verDescartados && (
        <Descartados
          onAbrir={
            cruzar
              ? (chave) => {
                  setVerDescartados(false);
                  mudar({ chave, ver: "chaves" });
                }
              : undefined
          }
          onClose={() => setVerDescartados(false)}
        />
      )}
      {verIgnorados && <Ignorados onClose={() => setVerIgnorados(false)} />}
      {verPlanilha && cruzar && <Planilha casos={escolha} nomes={comparados.map((c) => c.nome)} onClose={() => setVerPlanilha(false)} />}
    </div>
  );
}
