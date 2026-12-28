import clsx from "clsx";
import {
  DockviewReact,
  type AddPanelPositionOptions,
  type DockviewApi,
  type DockviewGroupPanel,
  type DockviewTheme,
  type IDockviewHeaderActionsProps,
  type IDockviewPanelHeaderProps,
  type IDockviewPanelProps,
  type SerializedDockview,
} from "dockview-react";
import "dockview-react/dist/styles/dockview.css";
import { Maximize2, Minimize2, Minus, PictureInPicture2, SquareArrowDownLeft } from "lucide-react";
import { createContext, useContext, useEffect, useMemo, useReducer, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import { GRUPOS_PADRAO, guardarArranjo, lerArranjo, paineisNovos, PROPORCOES, type Disposicao } from "@/lib/analise";
import { definir, lerPreferencias } from "@/lib/preferencias";

// Mesa da Análise com o dockview: cada aba é um painel que se arrasta para outro grupo ou para a borda de um (divide),
// solta numa janela flutuante, minimiza (o grupo vai para a barra de baixo, no mesmo lugar ao voltar) ou maximiza.
// O conteúdo, o nome e as ações de cada painel vêm da página (pages/Analise.tsx) pelo contexto, então os painéis
// acompanham o estado dela sem passar nada pelo dockview.

export type InfoPainel = {
  rotulo: ReactNode;
  /** Nome em texto (lista de abas escondidas, barra das minimizadas). */
  nome: string;
  dica?: string;
  /** O painel está restringindo o resultado (aba vermelha, como no IPED). */
  filtrando?: boolean;
};
export type ConteudoMesa = {
  info: (id: string) => InfoPainel;
  conteudo: (id: string) => ReactNode;
  /** Botões do painel à vista, na barra do grupo dele. */
  acoes: (id: string) => ReactNode;
};

const Ctx = createContext<ConteudoMesa | null>(null);
const useMesa = () => useContext(Ctx)!;

const TEMA: DockviewTheme = { name: "kinsight", className: "dockview-theme-kinsight" };

type Disposable = { dispose: () => void };
const juntar = (ds: Disposable[]) => () => ds.forEach((d) => d.dispose());

/** Grupos da grade à vista (minimizar o último deixaria a mesa vazia). */
const visiveisNaGrade = (api: DockviewApi) => api.groups.filter((g) => g.api.location.type === "grid" && g.api.isVisible).length;

export function alternarMaximizado(g: DockviewGroupPanel) {
  if (g.api.location.type !== "grid") return;
  if (g.api.isMaximized()) g.api.exitMaximized();
  else g.api.maximize();
}

function Painel({ api }: IDockviewPanelProps) {
  const m = useMesa();
  const visivel = useSyncExternalStore(
    (f) => {
      const d = api.onDidVisibilityChange(f);
      return () => d.dispose();
    },
    () => api.isVisible,
  );
  // Só o painel à vista desenha (como as abas de antes): tabela, gráficos e consultas dos escondidos não rodam.
  return visivel ? <div className="relative h-full min-h-0 overflow-auto">{m.conteudo(api.id)}</div> : null;
}

function Aba({ api }: IDockviewPanelHeaderProps) {
  const i = useMesa().info(api.id);
  return (
    <div
      className={clsx("k-aba", i.filtrando && "k-aba-filtrando")}
      title={[i.dica, i.filtrando && "Este painel está filtrando o resultado", "Arraste para mover · duplo clique maximiza"].filter(Boolean).join("\n")}
      onDoubleClick={() => alternarMaximizado(api.group)}
    >
      {i.rotulo}
    </div>
  );
}

function Acoes({ group, containerApi, activePanel }: IDockviewHeaderActionsProps) {
  const m = useMesa();
  const [, redesenhar] = useReducer((x: number) => x + 1, 0);
  useEffect(
    () => juntar([containerApi.onDidMaximizedGroupChange(redesenhar), containerApi.onDidLayoutChange(redesenhar), group.api.onDidLocationChange(redesenhar)]),
    [containerApi, group],
  );
  const flutuante = group.api.location.type === "floating";
  const maximizado = !flutuante && group.api.isMaximized();
  const podeMinimizar = !flutuante && !maximizado && visiveisNaGrade(containerApi) > 1;
  return (
    <div className="flex h-full items-center gap-0.5 pr-1" onDoubleClick={(e) => e.stopPropagation()}>
      {activePanel && m.acoes(activePanel.id)}
      {!flutuante && (
        <button
          className="btn btn-ghost p-1"
          disabled={!podeMinimizar}
          onClick={() => group.api.setVisible(false)}
          title="Minimizar o grupo (volta pela barra de baixo, no mesmo lugar)"
        >
          <Minus className="size-3.5" />
        </button>
      )}
      <button
        className="btn btn-ghost p-1"
        onClick={() => (flutuante ? group.api.moveTo({ position: "right" }) : containerApi.addFloatingGroup(group, FLUTUANTE))}
        title={flutuante ? "Encaixar de volta na mesa (à direita; ou arraste a aba para onde quiser)" : "Soltar numa janela flutuante"}
      >
        {flutuante ? <SquareArrowDownLeft className="size-3.5" /> : <PictureInPicture2 className="size-3.5" />}
      </button>
      {!flutuante && (
        <button
          className="btn btn-ghost p-1"
          onClick={() => alternarMaximizado(group)}
          title={maximizado ? "Restaurar (duplo clique na aba)" : "Maximizar (duplo clique na aba)"}
        >
          {maximizado ? <Minimize2 className="size-3.5" /> : <Maximize2 className="size-3.5" />}
        </button>
      )}
    </div>
  );
}

const COMPONENTES = { painel: Painel };
/** Tamanho com que um grupo solto abre (depois arrasta e redimensiona à vontade). */
const FLUTUANTE = { width: 560, height: 400, x: 80, y: 60 };
const ABAS = { aba: Aba };

/** Os painéis de cada grupo da mesa (o Caso portátil leva só alguns). */
export type Grupos = Record<keyof typeof GRUPOS_PADRAO, readonly string[]>;

/** Cria um grupo da mesa: o primeiro painel à vista e os demais como abas dele. */
export function criadorDeGrupo(api: DockviewApi, titulo: (id: string) => string) {
  return (ids: readonly string[], position?: AddPanelPositionOptions): DockviewGroupPanel => {
    const [primeiro, ...resto] = ids;
    const p = api.addPanel({ id: primeiro, component: "painel", tabComponent: "aba", title: titulo(primeiro), position });
    for (const id of resto)
      api.addPanel({
        id,
        component: "painel",
        tabComponent: "aba",
        title: titulo(id),
        inactive: true,
        position: { referencePanel: primeiro, direction: "within" },
      });
    return p.group;
  };
}

/** Monta a disposição padrão (horizontal ou vertical) do zero. */
export function montarPadrao(api: DockviewApi, disposicao: Disposicao, titulo: (id: string) => string, grupos: Grupos = GRUPOS_PADRAO) {
  api.clear();
  const grupo = criadorDeGrupo(api, titulo);
  const vis = grupo(grupos.vis);
  let rel: DockviewGroupPanel, ver: DockviewGroupPanel;
  if (disposicao === "vertical") {
    ver = grupo(grupos.ver, { referenceGroup: vis, direction: "right" });
    rel = grupo(grupos.rel, { referenceGroup: vis, direction: "below" });
  } else {
    rel = grupo(grupos.rel, { referenceGroup: vis, direction: "below" });
    ver = grupo(grupos.ver, { referenceGroup: rel, direction: "right" });
  }
  // A coluna da esquerda pega a altura toda: vai na borda da mesa, não ao lado de um grupo.
  const esqA = grupo(grupos.esqA, { direction: "left" });
  grupo(grupos.esqB, { referenceGroup: esqA, direction: "below" });

  const { width: w, height: h } = api;
  if (w > 0 && h > 0) {
    const P = PROPORCOES;
    const centro = w * (1 - P.esq);
    esqA.api.setSize({ width: w * P.esq });
    esqA.api.setSize({ height: h * P.esqA });
    if (disposicao === "vertical") {
      ver.api.setSize({ width: centro * P.verV });
      vis.api.setSize({ height: h * P.visV });
    } else {
      vis.api.setSize({ height: h * P.vis });
      rel.api.setSize({ width: centro * P.rel });
    }
  }
  vis.api.setActive();
}

/** Disposição das mesas de cruzamento: filtros em coluna à esquerda, as visões no centro e o detalhe embaixo
 * (horizontal) ou à direita (vertical). */
export function montarTresPartes(
  api: DockviewApi,
  disposicao: Disposicao,
  titulo: (id: string) => string,
  grupos: Record<"esqA" | "esqB" | "vis" | "det", readonly string[]>,
  P: { esq: number; esqA: number; detH: number; detV: number },
) {
  api.clear();
  const grupo = criadorDeGrupo(api, titulo);
  const vis = grupo(grupos.vis);
  const det = grupo(grupos.det, { referenceGroup: vis, direction: disposicao === "vertical" ? "right" : "below" });
  // A coluna da esquerda pega a altura toda: vai na borda da mesa, não ao lado de um grupo.
  const esqA = grupo(grupos.esqA, { direction: "left" });
  grupo(grupos.esqB, { referenceGroup: esqA, direction: "below" });

  const { width: w, height: h } = api;
  if (w > 0 && h > 0) {
    esqA.api.setSize({ width: w * P.esq });
    esqA.api.setSize({ height: h * P.esqA });
    if (disposicao === "vertical") det.api.setSize({ width: w * (1 - P.esq) * P.detV });
    else det.api.setSize({ height: h * P.detH });
  }
  vis.api.setActive();
}

export type EstadoMesa = {
  api: DockviewApi | null;
  /** Painéis à vista agora (aba ativa de um grupo que não está minimizado). */
  visiveis: Set<string>;
  /** Grupos minimizados, com os painéis de cada um. */
  minimizados: { grupo: DockviewGroupPanel; paineis: string[] }[];
  /** Mostra o painel (restaura o grupo dele, se minimizado, e ativa a aba). */
  mostrar: (id: string) => void;
  /** Volta à disposição padrão; devolve o arranjo de antes, para desfazer. */
  restaurar: (d: Disposicao) => SerializedDockview | null;
  /** Põe de volta um arranjo guardado por ``restaurar``. */
  desfazer: (a: SerializedDockview) => void;
};

/** O que muda de uma página para outra: onde o arranjo é guardado e como se monta a disposição padrão. A Análise é o padrão. */
export type OpcoesMesa<G> = {
  arranjo?: "analise.layout" | "entre_casos.layout" | "cruzamento.layout";
  disposicao?: "analise.disposicao" | "entre_casos.disposicao" | "cruzamento.disposicao";
  montar?: (api: DockviewApi, disposicao: Disposicao, titulo: (id: string) => string, grupos: G) => void;
};

/** Estado da mesa para a página: o que está à vista e o que está minimizado, recalculado a cada mudança no arranjo. */
export function useEstadoMesa<G extends Record<string, readonly string[]> = Grupos>(
  titulo: (id: string) => string,
  grupos: G = GRUPOS_PADRAO as Grupos as unknown as G,
  {
    arranjo = "analise.layout",
    disposicao = "analise.disposicao",
    montar = montarPadrao as unknown as NonNullable<OpcoesMesa<G>["montar"]>,
  }: OpcoesMesa<G> = {},
): EstadoMesa & { aoPronto: (api: DockviewApi) => void } {
  const [api, setApi] = useState<DockviewApi | null>(null);
  const [versao, mudou] = useReducer((x: number) => x + 1, 0);
  // Depois de montar ou desfazer, o dockview avisa das mudanças com atraso: até este instante, não grava.
  const semGravarAte = useRef(0);
  const tituloRef = useRef(titulo);
  tituloRef.current = titulo;

  useEffect(() => {
    if (!api) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const aoMudar = () => {
      mudou();
      // Grava depois de uma pausa (arrastar a divisória não vira dezenas de gravações).
      clearTimeout(timer);
      if (Date.now() < semGravarAte.current) return;
      timer = setTimeout(() => definir(arranjo, guardarArranjo(api.toJSON())), 500);
    };
    const parar = juntar([api.onDidLayoutChange(aoMudar), api.onDidActivePanelChange(mudou), api.onDidMaximizedGroupChange(mudou)]);
    return () => {
      parar();
      clearTimeout(timer);
    };
  }, [api, arranjo]);

  // Com um grupo maximizado, os outros também ficam escondidos: a lista de minimizados é a de antes de maximizar.
  const minimizadosAntes = useRef<EstadoMesa["minimizados"]>([]);
  const derivado = useMemo(() => {
    void versao;
    const maximizado = !!api?.hasMaximizedGroup();
    const visiveis = new Set<string>();
    const minimizados: EstadoMesa["minimizados"] = [];
    for (const g of api?.groups ?? []) {
      if (maximizado ? g.api.isMaximized() || g.api.location.type !== "grid" : g.api.isVisible) {
        if (g.activePanel) visiveis.add(g.activePanel.id);
      } else if (!maximizado) minimizados.push({ grupo: g, paineis: g.panels.map((p) => p.id) });
    }
    if (maximizado) return { visiveis, minimizados: minimizadosAntes.current };
    minimizadosAntes.current = minimizados;
    return { visiveis, minimizados };
  }, [api, versao]);

  const semGravar = (f: () => void) => {
    semGravarAte.current = Date.now() + 400;
    f();
  };

  return {
    api,
    ...derivado,
    aoPronto: (a) => {
      const guardado = lerArranjo(lerPreferencias()[arranjo], tituloRef.current, Object.values(grupos).flat()) as SerializedDockview | null;
      semGravar(() => {
        try {
          if (guardado) {
            a.fromJSON(guardado);
            // Painel novo desta versão: entra (sem ficar à vista) no grupo de um vizinho; sem vizinho, à direita.
            for (const { id, vizinho } of paineisNovos(
              a.panels.map((p) => p.id),
              grupos,
            ))
              a.addPanel({
                id,
                component: "painel",
                tabComponent: "aba",
                title: tituloRef.current(id),
                inactive: !!vizinho,
                position: vizinho ? { referencePanel: vizinho, direction: "within" } : { direction: "right" },
              });
            return;
          }
        } catch {
          /* arranjo de outra versão do dockview: volta ao padrão */
        }
        montar(a, lerPreferencias()[disposicao], tituloRef.current, grupos);
      });
      setApi(a);
    },
    mostrar: (id) => {
      const p = api?.getPanel(id);
      if (!p) return;
      if (!p.group.api.isVisible) p.group.api.setVisible(true);
      p.api.setActive();
    },
    restaurar: (d) => {
      if (!api) return null;
      const antes = api.toJSON();
      semGravar(() => montar(api, d, tituloRef.current, grupos));
      definir(arranjo, []);
      return antes;
    },
    desfazer: (a) => {
      if (!api) return;
      semGravar(() => api.fromJSON(a));
      definir(arranjo, guardarArranjo(api.toJSON()));
    },
  };
}

/** A mesa: os painéis no dockview, com o conteúdo vindo da página. */
export function Mesa({ conteudo, aoPronto }: { conteudo: ConteudoMesa; aoPronto: (api: DockviewApi) => void }) {
  const caixa = useRef<HTMLDivElement>(null);
  return (
    <Ctx.Provider value={conteudo}>
      {/* isolation: as camadas do dockview (flutuantes, arraste) ficam abaixo dos menus e janelas da página */}
      <div ref={caixa} className="relative min-h-0 flex-1 [isolation:isolate]">
        <DockviewReact
          className="absolute inset-0"
          theme={TEMA}
          components={COMPONENTES}
          tabComponents={ABAS}
          defaultTabComponent={Aba}
          rightHeaderActionsComponent={Acoes}
          onReady={(e) => {
            // mede antes de montar, para a disposição padrão sair já nas proporções certas
            if (caixa.current) e.api.layout(caixa.current.clientWidth, caixa.current.clientHeight);
            aoPronto(e.api);
          }}
          singleTabMode="default"
          // arrastar por eventos do ponteiro: funciona igual com mouse, caneta e toque (o HTML5 falha em alguns navegadores no Linux)
          dndStrategy="pointer"
        />
      </div>
    </Ctx.Provider>
  );
}

/** Barra das minimizadas (na barra de status): um botão por grupo, que o põe de volta no mesmo lugar. */
export function Minimizados({ estado, nome }: { estado: EstadoMesa; nome: (id: string) => string }) {
  if (!estado.minimizados.length) return null;
  return (
    <span className="flex min-w-0 shrink items-center gap-1 overflow-x-auto [scrollbar-width:none]">
      <span className="shrink-0">Minimizados:</span>
      {estado.minimizados.map(({ grupo, paineis }) => (
        <button
          key={grupo.id}
          className="btn btn-ghost shrink-0 border border-border px-1.5 py-0 text-xs"
          onClick={() => grupo.api.setVisible(true)}
          title="Mostrar de novo, no mesmo lugar"
        >
          {paineis.map(nome).join(" · ")}
        </button>
      ))}
    </span>
  );
}
