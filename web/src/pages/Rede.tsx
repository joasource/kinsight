import cytoscape, { type Core } from "cytoscape";
import fcose from "cytoscape-fcose";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Bookmark, Crosshair, Download, Focus, Layers, LoaderCircle, Route, RotateCcw, Search, Share2, Sparkles, UsersRound, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, urlExportRede } from "@/api/client";
import type { ArestaRede, CamadaRede, EstadoVisaoRede, VisaoRede, Rede as DadosRede } from "@/api/types";
import FilterBar from "@/components/FilterBar";
import { Cabecalho } from "@/components/Layout";
import { MAX_ESCOLHIDOS, PainelIA, RelacaoIA } from "./rede/IA";
import { Carregando, Erro, Vazio } from "@/components/ui";
import { useCaso } from "@/lib/caso";
import { emPacote, pacoteTemIaDaRede, pacoteTemIntermediarios } from "@/lib/pacote";
import { type Filtros, filtrosParaQuery, useFiltros, useLembrarFiltros } from "@/lib/filtros";
import { type FocoRede, recortarRede } from "@/lib/rede";
import { data as dataCurta, num } from "@/lib/format";
import { cor, PALETA, useVersaoTema } from "@/lib/theme";
import { PainelCaminho } from "./rede/PainelCaminho";
import { PainelComunidades } from "./rede/PainelComunidades";
import { PainelIntermediarios } from "./rede/PainelIntermediarios";
import { PainelNo } from "./rede/PainelNo";
import { PainelVinculo } from "./rede/PainelVinculo";
import { PainelVisoes } from "./rede/PainelVisoes";
import { type EscolhaContas, type EstadoConta, EscolhaRede, MenuAparelhos, comEscolha, escolherConta, paramContas, todasDoAparelho } from "./rede/Aparelhos";
import {
  CAMADAS,
  COM_SETA,
  EscolherNo,
  Gaveta,
  NOS,
  PADRAO,
  TIPOS_GOOGLE,
  type TipoNo,
  apagarForaDe,
  chaveAresta,
  corComunidade,
  tipoNo,
  traco,
} from "./rede/comum";

cytoscape.use(fcose);

// No Caso portátil não há servidor para refazer a rede com outros filtros, aparelhos ou exportações: a página abre a rede do recorte e
// as visões salvas, e o resto da figura (camadas, mínimo, rede de uma pessoa, comunidade) continua no navegador.
const PACOTE = emPacote();
// Pentágono (conta Google) e triângulo (aparelho Android) na legenda, como no gráfico.
const FORMA_LEGENDA: Record<string, string | undefined> = {
  conta_google: "polygon(50% 0, 100% 38%, 82% 100%, 18% 100%, 0 38%)",
  aparelho_android: "polygon(50% 0, 100% 100%, 0 100%)",
};

export default function Rede() {
  const { filtros, set, limpar } = useFiltros();
  const { caso: casoAberto } = useCaso();
  useLembrarFiltros("rede", casoAberto?.slug, filtros, set);
  // Aparelhos com as contas em nós separados (por padrão ficam juntas num titular só) e contas com o estado escolhido
  // (junta, separada, oculta), que vale sobre o do aparelho; a escolha vai junto na visão salva.
  const [separar, setSeparar] = useState<number[]>([]);
  const [contas, setContas] = useState<EscolhaContas>({});
  const query = comEscolha(filtrosParaQuery(filtros), separar, contas);
  // Ao mudar uma conta ou um aparelho, a rede anterior fica na tela (e o menu Aparelhos aberto) até a nova chegar.
  const { data, isLoading, isPlaceholderData, error } = useQuery({
    queryKey: ["rede", query],
    queryFn: () => api.get<DadosRede>(`/rede${query}`),
    placeholderData: keepPreviousData,
  });
  // Aparelhos com as contas juntas por padrão (as escolhas de cada conta vão à parte, em ``contas``).
  const juntar = useMemo(
    () => (data?.aparelhos ?? []).filter((a) => (a.junto || a.nos > 1) && !separar.includes(a.fonte_id)).map((a) => a.fonte_id),
    [data, separar],
  );
  const escolha = useMemo(() => ({ juntar, contas }), [juntar, contas]);
  const box = useRef<HTMLDivElement>(null);
  const cy = useRef<Core | null>(null);
  const porComunidadeRef = useRef(false);
  const destaqueRef = useRef<number | null>(null);
  const [camadas, setCamadas] = useState<Set<CamadaRede>>(new Set(PADRAO));
  const [min, setMin] = useState(1);
  const [busca, setBusca] = useState("");
  const [sel, setSel] = useState<
    | { no: string }
    | { aresta: string }
    | { comunidades: true }
    | { intermediarios: true }
    | { caminho: string | null; ate?: string }
    | { visoes: true }
    | { ia: true }
    | { relacao: [string, string] }
    | null
  >(null);
  // Pessoas escolhidas para a IA: com a gaveta IA aberta, clicar numa pessoa no gráfico marca ou desmarca.
  const [escolhidos, setEscolhidos] = useState<string[]>([]);
  const modoIA = useRef(false);
  modoIA.current = !!sel && "ia" in sel;
  // Com a gaveta Caminho aberta, clicar num nó preenche De, depois Até (clicar de novo tira; com os dois, troca o Até).
  const caminhoRef = useRef<{ caminho: string | null; ate?: string } | null>(null);
  caminhoRef.current = sel && "caminho" in sel ? sel : null;
  const [visaoAberta, setVisaoAberta] = useState<{ id: number; nome: string } | null>(null);
  // Visão sendo aberta: as posições valem quando a rede do recorte dela chegar.
  const pendente = useRef<{ query: string; posicoes: Record<string, number[]> | null } | null>(null);
  const [aplicar, setAplicar] = useState(0);
  const [porComunidade, setPorComunidade] = useState(false);
  const [destaque, setDestaque] = useState<number | null>(null);
  // titular = atravessar o titular do aparelho (vizinho de todos) no 2º passo
  const [foco, setFoco] = useState<FocoRede | null>(null);
  // Celular: a legenda (cores e camadas) fica recolhida num botão sobre o gráfico.
  const [legenda, setLegenda] = useState(false);
  const noAberto = useRef<string | null>(null);
  noAberto.current = sel && "no" in sel ? sel.no : null;
  const versao = useVersaoTema();

  const porId = useMemo(() => new Map((data?.nos ?? []).map((n) => [n.id, n])), [data]);
  const porAresta = useMemo(() => new Map((data?.arestas ?? []).map((e) => [chaveAresta(e), e])), [data]);
  const contagem = useMemo(() => {
    const m = new Map<CamadaRede, number>();
    for (const e of data?.arestas ?? []) m.set(e.camada, (m.get(e.camada) ?? 0) + 1);
    return m;
  }, [data]);

  const grafo = useMemo(() => (data ? recortarRede(data, camadas, min, foco) : null), [data, camadas, min, foco]);

  const visiveisPorComunidade = useMemo(() => {
    const m = new Map<number, number>();
    for (const n of grafo?.nos ?? []) if (n.comunidade != null) m.set(n.comunidade, (m.get(n.comunidade) ?? 0) + 1);
    return m;
  }, [grafo]);

  useEffect(() => {
    if (!box.current || !grafo) return;
    const maxN = Math.max(1, ...grafo.nos.map((n) => n.itens));
    cy.current?.destroy();
    const c = cytoscape({
      container: box.current,
      wheelSensitivity: 0.25,
      minZoom: 0.05,
      maxZoom: 4,
      elements: [
        ...grafo.nos.map((n) => ({
          data: {
            id: n.id,
            label: n.label,
            tipo: tipoNo(n),
            tam: n.tipo === "conteudo" ? 14 : 14 + 46 * Math.sqrt(n.itens / maxN),
            // Titular fica fora da detecção: mantém a cor do tipo.
            corCom: n.titular ? cor(NOS[tipoNo(n)].cor) : corComunidade(n.comunidade),
            com: n.comunidade ?? 0,
          },
          classes: porComunidadeRef.current ? "porcom" : "",
        })),
        ...grafo.arestas.map((e) => ({
          data: {
            id: chaveAresta(e),
            source: e.source,
            target: e.target,
            camada: e.camada,
            ex: e.saiu ? 1 : 0,
            w: Math.max(1, Math.log2(e.n + 1)),
            seta: COM_SETA.has(e.camada) ? (e.ab > 0 && e.ba > 0 ? "ambos" : e.ba > 0 ? "origem" : "alvo") : "",
            corSeta: cor(CAMADAS[e.camada].cor),
          },
        })),
      ],
      style: [
        {
          selector: "node",
          style: {
            width: "data(tam)",
            height: "data(tam)",
            "background-color": (el: cytoscape.NodeSingular) => cor(NOS[el.data("tipo") as TipoNo]?.cor ?? "accent"),
            "border-width": 2,
            "border-color": cor("surface"),
            label: (el: cytoscape.NodeSingular) =>
              el.data("tam") >= 24 || el.data("tipo") === "titular" || el.data("tipo") === "alvo" ? el.data("label") : "",
            "font-size": 9,
            "font-family": "Inter Variable, sans-serif",
            color: cor("muted"),
            "text-valign": "bottom",
            "text-margin-y": 4,
            "min-zoomed-font-size": 7,
          },
        },
        { selector: "node[tipo='grupo']", style: { shape: "round-rectangle" } },
        { selector: "node[tipo='conteudo']", style: { shape: "diamond", label: "", "border-width": 1 } },
        {
          selector: "node[tipo='titular'], node[tipo='alvo']",
          style: { "font-size": 12, "font-weight": 700, color: cor("text"), "border-color": cor("text"), "border-width": 2 },
        },
        { selector: "edge", style: { width: "data(w)", "line-color": cor("border-strong"), "curve-style": "haystack", opacity: 0.7 } },
        { selector: "edge[camada='grupo']", style: { "line-color": cor("ok"), opacity: 0.45 } },
        { selector: "edge[camada='membro']", style: { "line-color": cor("ok"), "line-style": "dotted", width: 1, opacity: 0.35 } },
        // ex-membro (saiu ou foi removido antes da extração): tracejado, na cor neutra
        { selector: "edge[camada='membro'][ex = 1]", style: { "line-color": cor("muted"), "line-style": "dashed", opacity: 0.3 } },
        {
          selector: "edge[camada='resposta']",
          style: { "line-color": cor("accent"), "curve-style": "bezier", "target-arrow-shape": "none", opacity: 0.6 },
        },
        {
          selector: "edge[camada='conteudo']",
          style: { "line-style": "dashed", "line-color": cor("accent-2"), opacity: 0.35, width: 1, "curve-style": "bezier" },
        },
        {
          selector: "edge[camada='circulacao']",
          style: { "line-style": "dotted", "line-color": cor("accent-2"), opacity: 0.3, width: 1, "curve-style": "bezier" },
        },
        { selector: "node[tipo='financeiro']", style: { shape: "hexagon", label: "data(label)" } },
        { selector: "node[tipo='conta_google']", style: { shape: "pentagon", label: "data(label)" } },
        { selector: "node[tipo='aparelho_android']", style: { shape: "round-triangle", label: "data(label)" } },
        { selector: "node[tipo='citado']", style: { shape: "ellipse", "border-style": "dashed", "border-color": cor("warn"), "border-width": 1 } },
        { selector: "edge[camada='mencao']", style: { "line-color": cor("accent"), "line-style": "dotted", "curve-style": "bezier", opacity: 0.7 } },
        { selector: "edge[camada='citou']", style: { "line-color": cor("accent"), "line-style": "dashed", "curve-style": "bezier", opacity: 0.55 } },
        { selector: "edge[camada='repasse']", style: { "line-color": cor("danger"), "curve-style": "bezier", opacity: 0.75 } },
        { selector: "edge[camada='agenda']", style: { "line-color": cor("muted"), "line-style": "dotted", width: 1, "curve-style": "bezier", opacity: 0.4 } },
        { selector: "edge[camada='pix']", style: { "line-color": cor("rel-1"), "curve-style": "bezier", width: 2, opacity: 0.8 } },
        { selector: "edge[camada='google']", style: { "line-color": cor("accent-2"), "curve-style": "bezier", width: 1.5, opacity: 0.6 } },
        { selector: "edge[camada='citacao']", style: { "line-color": cor("warn"), "line-style": "dashed", "curve-style": "bezier", opacity: 0.55 } },
        { selector: "edge[camada='fato']", style: { "line-color": cor("warn"), "curve-style": "bezier", opacity: 0.7 } },
        {
          selector: "edge[seta='alvo'], edge[seta='ambos']",
          style: { "target-arrow-shape": "triangle", "target-arrow-color": "data(corSeta)", "arrow-scale": 0.8 },
        },
        {
          selector: "edge[seta='origem'], edge[seta='ambos']",
          style: { "source-arrow-shape": "triangle", "source-arrow-color": "data(corSeta)", "arrow-scale": 0.8 },
        },
        { selector: "node.porcom", style: { "background-color": "data(corCom)" } },
        { selector: "node.caminho", style: { label: "data(label)", color: cor("text"), "border-color": cor("text"), "border-width": 3 } },
        { selector: "edge.caminho", style: { "line-color": cor("text"), opacity: 1, width: 4 } },
        { selector: ".apagado", style: { opacity: 0.08 } },
        {
          selector: "node.escolhido",
          style: { label: "data(label)", color: cor("text"), "border-color": cor("warn"), "border-width": 5, opacity: 1 },
        },
        { selector: "node:selected", style: { "border-color": cor("text"), "border-width": 3, label: "data(label)" } },
        { selector: "edge:selected", style: { "line-color": cor("text"), opacity: 1 } },
        { selector: "node.vizinho", style: { label: "data(label)", color: cor("text") } },
      ],
      layout: {
        name: "fcose",
        animate: false,
        quality: "default",
        nodeRepulsion: () => 9000,
        idealEdgeLength: () => 90,
        randomize: true,
      } as cytoscape.LayoutOptions,
    });
    c.on("tap", "node", (e) => {
      const tipo = e.target.data("tipo");
      const cm = caminhoRef.current;
      if (cm) {
        const id: string = e.target.id();
        const de = cm.caminho === id ? null : cm.caminho;
        const ate = cm.ate === id ? undefined : cm.ate;
        if (de !== cm.caminho || ate !== cm.ate) return setSel({ caminho: de, ate });
        return setSel(de == null ? { caminho: id, ate } : { caminho: de, ate: id });
      }
      if (!modoIA.current) return focar(c, e.target.id());
      if (tipo !== "pessoa" && tipo !== "titular" && tipo !== "alvo") return;
      const id: string = e.target.id();
      setEscolhidos((o) => (o.includes(id) ? o.filter((x) => x !== id) : o.length >= MAX_ESCOLHIDOS ? o : [...o, id]));
    });
    c.on("tap", "edge", (e) => setSel({ aresta: e.target.id() }));
    c.on("tap", (e) => {
      if (e.target === c) {
        if (modoIA.current || caminhoRef.current) return; // escolhendo pessoas: clicar no vazio não fecha a gaveta
        setSel(null);
        setDestaque(null);
        destaqueRef.current = null;
        c.elements().removeClass("apagado vizinho");
      }
    });
    cy.current = c;
    // O grafo foi refeito (camadas, mínimo, filtros): mantém a comunidade destacada.
    if (destaqueRef.current != null) apagarForaDe(c, destaqueRef.current, false);
    return () => c.destroy();
  }, [grafo, versao]);

  // Celular: a gaveta abre na metade de baixo e a tela gira; o gráfico acompanha o novo tamanho e traz de volta
  // à vista a pessoa aberta, se ela ficou atrás da gaveta.
  useEffect(() => {
    const el = box.current;
    if (!el || !window.matchMedia?.("(max-width: 900px)").matches) return;
    const obs = new ResizeObserver(() => {
      const c = cy.current;
      if (!c) return;
      c.resize();
      const n = noAberto.current ? c.getElementById(noAberto.current) : null;
      if (!n || n.empty()) return;
      const { x, y } = n.renderedPosition();
      if (x < 0 || y < 0 || x > el.clientWidth || y > el.clientHeight) c.animate({ center: { eles: n } }, { duration: 200 });
    });
    obs.observe(el);
    return () => obs.disconnect();
  }, []);

  useEffect(() => {
    const c = cy.current;
    const p = pendente.current;
    if (!c || !grafo || !p || p.query !== query || isPlaceholderData) return;
    pendente.current = null;
    if (p.posicoes)
      c.nodes().forEach((n) => {
        const xy = p.posicoes![n.id()];
        if (xy) n.position({ x: xy[0], y: xy[1] });
      });
    c.elements().removeClass("apagado vizinho caminho");
    if (destaqueRef.current != null) apagarForaDe(c, destaqueRef.current, false);
    else c.fit(undefined, 30);
  }, [grafo, query, aplicar, isPlaceholderData]);

  const [exportar, setExportar] = useState(false);
  const paramsExportar = {
    ...filtros,
    camadas: [...camadas].join(","),
    minimo: min,
    foco: foco?.no,
    saltos: foco?.saltos,
    foco_titular: foco?.titular || undefined,
    comunidade: destaque ?? undefined,
    separar: separar.length ? separar.join(",") : undefined,
    contas: paramContas(contas),
  };

  function baixarFigura() {
    const c = cy.current;
    if (!c) return;
    const a = document.createElement("a");
    a.href = c.png({ full: true, scale: 2, bg: cor("bg") });
    a.download = `rede-de-vinculos${visaoAberta ? `-${visaoAberta.nome.replace(/[^\w-]+/g, "_")}` : ""}.png`;
    a.click();
  }

  function estadoAtual(): EstadoVisaoRede {
    return {
      filtros: filtros as Record<string, string>,
      camadas: [...camadas],
      minimo: min,
      foco: foco ? { no: foco.no, saltos: foco.saltos, titular: !!foco.titular } : null,
      cor: porComunidade ? "comunidade" : "tipo",
      comunidade: destaque,
      juntar,
      contas: Object.keys(contas).length ? Object.fromEntries(Object.entries(contas)) : null,
    };
  }

  function posicoesAtuais(): Record<string, number[]> {
    const m: Record<string, number[]> = {};
    cy.current?.nodes().forEach((n) => {
      const p = n.position();
      m[n.id()] = [Math.round(p.x * 10) / 10, Math.round(p.y * 10) / 10];
    });
    return m;
  }

  function abrirVisao(v: VisaoRede) {
    const e = v.estado;
    set(e.filtros as Partial<Filtros>, true);
    setCamadas(new Set(e.camadas));
    setMin(e.minimo);
    setFoco(e.foco ? { no: e.foco.no, saltos: e.foco.saltos, titular: !!e.foco.titular } : null);
    setPorComunidade(e.cor === "comunidade");
    porComunidadeRef.current = e.cor === "comunidade";
    setDestaque(e.comunidade ?? null);
    destaqueRef.current = e.comunidade ?? null;
    const juntas = new Set(e.juntar ?? []);
    const s = (data?.aparelhos ?? [])
      .filter((a) => a.nos > 1 && !juntas.has(a.fonte_id))
      .map((a) => a.fonte_id)
      .sort((a, b) => a - b);
    const c: EscolhaContas = Object.fromEntries(Object.entries(e.contas ?? {}).map(([k, x]) => [Number(k), x]));
    setSeparar(s);
    setContas(c);
    pendente.current = { query: comEscolha(filtrosParaQuery(e.filtros as Filtros), s, c), posicoes: v.posicoes ?? null };
    setAplicar((x) => x + 1);
    setVisaoAberta({ id: v.id, nome: v.nome });
  }

  useEffect(() => {
    porComunidadeRef.current = porComunidade;
    const c = cy.current;
    if (!c) return;
    if (porComunidade) c.nodes().addClass("porcom");
    else c.nodes().removeClass("porcom");
  }, [porComunidade]);

  // Vem depois do efeito que monta o grafo: quando ele é refeito, as escolhidas voltam a ser marcadas.
  const iaAberta = !!sel && "ia" in sel;
  const caminhoDe = sel && "caminho" in sel ? sel.caminho : null;
  const caminhoAte = sel && "caminho" in sel ? (sel.ate ?? null) : null;
  useEffect(() => {
    const c = cy.current;
    if (!c) return;
    c.nodes().removeClass("escolhido");
    if (iaAberta) for (const id of escolhidos) c.getElementById(id).addClass("escolhido");
    for (const id of [caminhoDe, caminhoAte]) if (id) c.getElementById(id).addClass("escolhido");
  }, [escolhidos, iaAberta, caminhoDe, caminhoAte, grafo, versao]);

  const destacarCaminho = useCallback((nos: string[] | null) => {
    const c = cy.current;
    if (!c) return;
    c.elements().removeClass("apagado vizinho caminho");
    if (!nos || nos.length === 0) return;
    const pares = new Set(nos.slice(1).map((b, i) => [nos[i], b].sort().join("|")));
    const els = c.collection();
    for (const id of nos) els.merge(c.getElementById(id));
    els.merge(c.edges().filter((e) => pares.has([e.data("source"), e.data("target")].sort().join("|"))));
    c.elements().addClass("apagado");
    els.removeClass("apagado").addClass("caminho");
    if (els.nonempty()) c.animate({ fit: { eles: els, padding: 80 } }, { duration: 300 });
  }, []);

  function destacarComunidade(id: number | null) {
    setDestaque(id);
    destaqueRef.current = id;
    const c = cy.current;
    if (!c) return;
    c.elements().removeClass("apagado vizinho");
    if (id == null) return;
    setPorComunidade(true);
    apagarForaDe(c, id, true);
  }

  function focar(c: Core, id: string, centralizar = false) {
    const n = c.getElementById(id);
    if (n.empty()) return;
    setSel({ no: id });
    c.elements().addClass("apagado").removeClass("vizinho");
    n.closedNeighborhood().removeClass("apagado");
    n.neighborhood("node").addClass("vizinho");
    if (centralizar) c.animate({ center: { eles: n }, zoom: Math.max(c.zoom(), 1) }, { duration: 300 });
  }

  function escolherAresta(e: ArestaRede) {
    setSel({ aresta: chaveAresta(e) });
    const c = cy.current;
    if (!c) return;
    c.elements().unselect();
    c.getElementById(chaveAresta(e)).select();
  }

  /** Junta ou separa todas as contas de um aparelho; a pessoa aberta na gaveta passa para o nó que a contém. */
  function alternarJuntar(fonte: number, junto: boolean) {
    const ap = data?.aparelhos.find((a) => a.fonte_id === fonte);
    if (!ap) return;
    const novo = todasDoAparelho(contas, separar, ap, junto);
    setSeparar(novo.separar);
    setContas(novo.contas);
    if (sel && "no" in sel) {
      if (junto && ap.contas.some((c) => c.no === sel.no)) setSel({ no: `a:${fonte}` });
      else if (!junto && sel.no === `a:${fonte}`) setSel({ no: ap.contas[0].no });
    }
  }

  /** Junta, separa ou oculta uma conta do aparelho; a gaveta aberta no titular acompanha o nó dele. */
  function mudarConta(fonte: number, contaId: number, estado: EstadoConta) {
    const ap = data?.aparelhos.find((a) => a.fonte_id === fonte);
    if (!ap) return;
    setContas(escolherConta(contas, separar, ap, contaId, estado));
    const conta = ap.contas.find((c) => c.conta_id === contaId);
    if (conta && sel && "no" in sel && sel.no === `a:${fonte}` && estado === "separada") setSel({ no: conta.no });
  }

  function procurar() {
    const t = busca.trim().toLowerCase();
    if (!t || !grafo || !cy.current) return;
    const digitos = t.replace(/\D/g, "");
    const achado = grafo.nos.find(
      (n) => n.label.toLowerCase().includes(t) || (digitos.length >= 4 && (n.telefones ?? []).some((x) => x.replace(/\D/g, "").includes(digitos))),
    );
    if (achado) focar(cy.current, achado.id, true);
  }

  const noSel = sel && "no" in sel ? porId.get(sel.no) : undefined;
  const arestaSel = sel && "aresta" in sel ? porAresta.get(sel.aresta) : undefined;
  const nome = (id: string) => porId.get(id)?.label ?? id;
  // A IA lê relacionamento e papel só de pessoas (não de grupo, arquivo, titular Pix ou nome citado).
  const pessoasRede = useMemo(() => (data?.nos ?? []).filter((n) => n.tipo === "pessoa" || n.tipo === "titular"), [data]);

  return (
    <EscolhaRede.Provider value={escolha}>
      <div className="k-pagina-rede flex h-full flex-col" data-gaveta={!!sel}>
        <Cabecalho
          titulo="Rede de vínculos"
          sub="Cada nó é uma pessoa: o mesmo telefone em aplicativos e aparelhos diferentes é um nó só, e a pessoa confirmada junta os seus números. Clique num nó para ver por que ele é uma pessoa só, e numa ligação para ver as mensagens que a sustentam."
        >
          <div className="flex items-center gap-1">
            <input
              className="input w-48"
              placeholder="Procurar nome ou telefone"
              value={busca}
              onChange={(e) => setBusca(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && procurar()}
            />
            <button type="button" className="btn" onClick={procurar} title="Procurar e destacar">
              <Search className="size-4" />
            </button>
          </div>
          <label className="flex items-center gap-2 text-xs text-muted" title="Esconde as ligações com menos itens que isso (conversa, grupo e resposta)">
            mín. itens
            <input type="range" min={1} max={100} value={min} onChange={(e) => setMin(Number(e.target.value))} className="accent-[var(--accent)]" />
            <span className="w-8 font-mono text-text">{min}</span>
          </label>
          <div className="k-rede-acoes contents">
            <button
              type="button"
              className={`btn ${sel && "comunidades" in sel ? "border-accent text-accent" : ""}`}
              onClick={() => setSel(sel && "comunidades" in sel ? null : { comunidades: true })}
              title="Grupos de pessoas que conversam mais entre si do que com o resto"
            >
              <UsersRound className="size-4" /> Comunidades{data ? ` (${data.comunidades.length})` : ""}
            </button>
            {pacoteTemIntermediarios() && (
              <button
                type="button"
                className={`btn ${sel && "intermediarios" in sel ? "border-accent text-accent" : ""}`}
                onClick={() => setSel(sel && "intermediarios" in sel ? null : { intermediarios: true })}
                title="Quem liga blocos, aparelhos ou pessoas que não se falam (por regra, com o motivo; você confirma)"
              >
                <Share2 className="size-4" /> Intermediários
              </button>
            )}
            <button
              type="button"
              className={`btn ${sel && "visoes" in sel ? "border-accent text-accent" : ""}`}
              onClick={() => setSel(sel && "visoes" in sel ? null : { visoes: true })}
              title="Salvar o recorte e a posição dos nós, e reabrir visões salvas"
            >
              <Bookmark className="size-4" />
              <span className="max-w-40 truncate">{visaoAberta ? visaoAberta.nome : "Visões"}</span>
            </button>
            <button
              type="button"
              className={`btn ${sel && "caminho" in sel ? "border-accent text-accent" : ""}`}
              onClick={() => setSel(sel && "caminho" in sel ? null : { caminho: noSel?.id ?? null })}
              title="Como uma pessoa chega a outra, passo a passo, com a prova de cada ligação"
            >
              <Route className="size-4" /> Caminho
            </button>
            {pacoteTemIaDaRede() && (
              <button
                type="button"
                className={`btn ${sel && "ia" in sel ? "border-accent text-accent" : ""}`}
                onClick={() => setSel(sel && "ia" in sel ? null : { ia: true })}
                title="IA: relacionamento entre duas pessoas e papel provável (sugestões, com os itens que as sustentam)"
              >
                <Sparkles className="size-4" /> IA
              </button>
            )}
            <div className="relative">
              <button
                type="button"
                className={`btn ${exportar ? "border-accent text-accent" : ""}`}
                onClick={() => setExportar(!exportar)}
                title="A figura como está (filtros, camadas, mínimo e rede de uma pessoa) para o Gephi, o i2 ou uma imagem"
              >
                <Download className="size-4" /> Exportar
              </button>
              {exportar && (
                <div
                  className="k-rede-menu absolute right-0 z-20 mt-1 w-64 rounded-lg border border-border bg-surface p-1 text-sm shadow-lg"
                  onClick={() => setExportar(false)}
                >
                  {!PACOTE && (
                    <>
                      <a className="block rounded px-3 py-2 hover:bg-surface-2" href={urlExportRede("graphml", paramsExportar)}>
                        GraphML <span className="text-faint">— Gephi</span>
                      </a>
                      <a className="block rounded px-3 py-2 hover:bg-surface-2" href={urlExportRede("csv", paramsExportar)}>
                        CSV (nós e ligações) <span className="text-faint">— Gephi, i2, Excel</span>
                      </a>
                    </>
                  )}
                  <button type="button" className="block w-full rounded px-3 py-2 text-left hover:bg-surface-2" onClick={baixarFigura}>
                    Figura PNG <span className="text-faint">— como está na tela</span>
                  </button>
                </div>
              )}
            </div>
            {data && !PACOTE && <MenuAparelhos aparelhos={data.aparelhos} onJuntar={alternarJuntar} onConta={mudarConta} />}
            <button type="button" className="btn" onClick={() => cy.current?.fit(undefined, 30)}>
              <Focus className="size-4" /> Enquadrar
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => cy.current?.layout({ name: "fcose", animate: true, randomize: true } as cytoscape.LayoutOptions).run()}
            >
              <RotateCcw className="size-4" /> Reorganizar
            </button>
          </div>
        </Cabecalho>
        {!PACOTE && <FilterBar filtros={filtros} set={set} limpar={limpar} />}
        <div className="k-rede relative flex min-h-0 flex-1">
          <div className="relative min-w-0 flex-1">
            {isLoading && <Carregando tela />}
            {isPlaceholderData && (
              <div className="pointer-events-none absolute left-1/2 top-3 z-10 flex -translate-x-1/2 items-center gap-2 rounded-full border border-border bg-surface px-3 py-1 text-sm text-muted shadow">
                <LoaderCircle className="size-4 animate-spin text-accent" /> Atualizando a rede…
              </div>
            )}
            {error && (
              <div className="p-6">
                <Erro erro={error} />
              </div>
            )}
            {grafo && grafo.nos.length === 0 && (
              <div className="p-6">
                <Vazio titulo="Nenhum vínculo no recorte">Mude o período ou os filtros, ou ligue mais camadas.</Vazio>
              </div>
            )}
            <div ref={box} className="h-full w-full" />
            {foco && (
              <div className="k-rede-foco card absolute left-1/2 top-3 flex -translate-x-1/2 items-center gap-2 px-3 py-1.5 text-xs">
                <Crosshair className="size-3.5 text-accent" />
                <span>
                  Rede de <b className="text-text">{porId.get(foco.no)?.label ?? foco.no}</b>
                </span>
                {([1, 2] as const).map((n) => (
                  <button
                    type="button"
                    key={n}
                    className={`chip px-1.5 py-0 ${foco.saltos === n ? "border-accent text-accent" : "hover:border-accent"}`}
                    onClick={() => setFoco({ ...foco, saltos: n })}
                  >
                    {n} {n === 1 ? "passo" : "passos"}
                  </button>
                ))}
                {foco.saltos === 2 && (
                  <label
                    className="flex cursor-pointer items-center gap-1 text-muted"
                    title="O titular do aparelho fala com quase todos: atravessá-lo no 2º passo traz de volta a rede inteira"
                  >
                    <input
                      type="checkbox"
                      className="accent-[var(--accent)]"
                      checked={!!foco.titular}
                      onChange={(e) => setFoco({ ...foco, titular: e.target.checked })}
                    />
                    atravessar o titular
                  </label>
                )}
                <button type="button" className="chip px-1.5 py-0 hover:border-accent" onClick={() => setFoco(null)}>
                  <X className="size-3" /> Rede inteira
                </button>
              </div>
            )}
            {!legenda && (
              <button type="button" className="k-so-cel k-legenda-botao btn absolute bottom-3 left-3 shadow" onClick={() => setLegenda(true)}>
                <Layers className="size-4" /> Legenda e camadas
              </button>
            )}
            <div className="k-legenda card absolute bottom-4 left-4 max-h-[calc(100%-2rem)] space-y-1 overflow-y-auto p-3 text-xs" data-aberta={legenda}>
              <div className="k-so-cel k-legenda-topo items-center justify-between">
                <span className="label">Legenda e camadas</span>
                <button type="button" className="rounded p-1 text-faint hover:text-text" onClick={() => setLegenda(false)} title="Fechar">
                  <X className="size-4" />
                </button>
              </div>
              <div className="mb-1 flex gap-1" role="group" aria-label="Cor dos nós">
                {([false, true] as const).map((v) => (
                  <button
                    type="button"
                    key={String(v)}
                    className={`chip flex-1 justify-center ${porComunidade === v ? "border-accent text-accent" : ""}`}
                    onClick={() => setPorComunidade(v)}
                  >
                    {v ? "Cor por comunidade" : "Cor por tipo"}
                  </button>
                ))}
              </div>
              {porComunidade && (
                <div className="space-y-1 border-b border-border pb-1.5">
                  {(data?.comunidades ?? []).slice(0, PALETA.length).map((k) => (
                    <button
                      type="button"
                      key={k.id}
                      className={`flex w-full items-center gap-2 text-left hover:text-text ${destaque === k.id ? "font-semibold text-text" : ""}`}
                      onClick={() => destacarComunidade(destaque === k.id ? null : k.id)}
                    >
                      <span className="size-2.5 rounded-full" style={{ background: corComunidade(k.id) }} />
                      Comunidade {k.id}
                      <span className="ml-auto pl-2 font-mono text-[0.625rem] text-faint">{num(k.membros)}</span>
                    </button>
                  ))}
                  {(data?.comunidades.length ?? 0) > PALETA.length && <div className="text-faint">…as demais repetem as cores</div>}
                  <div className="flex items-center gap-2 text-faint">
                    <span className="size-2.5 rounded-full" style={{ background: corComunidade(null) }} />
                    Sem comunidade
                  </div>
                </div>
              )}
              {Object.entries(NOS)
                // a conta e o aparelho do Google só aparecem com a camada deles ligada
                .filter(([k]) => !TIPOS_GOOGLE.has(k as TipoNo) || camadas.has("google"))
                .map(([k, t]) => (
                  <div key={k} className="flex items-center gap-2">
                    <span
                      className={
                        k === "grupo"
                          ? "size-2.5 rounded-sm"
                          : k === "conteudo"
                            ? "size-2 rotate-45"
                            : k === "financeiro"
                              ? "size-2.5 rotate-45 rounded-[3px]"
                              : TIPOS_GOOGLE.has(k as TipoNo)
                                ? "size-2.5"
                                : "size-2.5 rounded-full"
                      }
                      style={{ background: `var(--${t.cor})`, clipPath: FORMA_LEGENDA[k] }}
                    />
                    {t.rotulo}
                  </div>
                ))}
              {([false, true] as const).map((ia) => (
                <div key={String(ia)} className="space-y-1 border-t border-border pt-1.5">
                  <div className="label">{ia ? "Inferido pela IA (sugestão)" : "Observado no material"}</div>
                  {(Object.keys(CAMADAS) as CamadaRede[])
                    .filter((k) => !!CAMADAS[k].ia === ia && !(PACOTE && k === "google"))
                    .map((k) => (
                      <label key={k} className="flex cursor-pointer items-center gap-2" title={CAMADAS[k].dica}>
                        <input
                          type="checkbox"
                          className="accent-[var(--accent)]"
                          checked={camadas.has(k)}
                          onChange={() =>
                            setCamadas((o) => {
                              const n = new Set(o);
                              if (n.has(k)) n.delete(k);
                              else n.add(k);
                              return n;
                            })
                          }
                        />
                        <span className="w-4" style={traco(k)} />
                        {CAMADAS[k].rotulo}
                        {contagem.get(k) ? <span className="ml-auto pl-2 font-mono text-[0.625rem] text-faint">{num(contagem.get(k)!)}</span> : null}
                      </label>
                    ))}
                </div>
              ))}
              {grafo && (
                <div className="pt-1 text-faint">
                  {num(grafo.nos.length)} nós · {num(grafo.arestas.length)} ligações
                  {data?.periodo.primeiro && (
                    <div>
                      {dataCurta(data.periodo.primeiro)} a {dataCurta(data.periodo.ultimo)}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
          {sel && "visoes" in sel && (
            <PainelVisoes
              aberta={visaoAberta}
              estado={estadoAtual}
              posicoes={posicoesAtuais}
              nome={nome}
              onAbrir={abrirVisao}
              onSalva={(v) => setVisaoAberta({ id: v.id, nome: v.nome })}
              onApagada={(id) => visaoAberta?.id === id && setVisaoAberta(null)}
              onFechar={() => setSel(null)}
            />
          )}
          {sel && "caminho" in sel && data && (
            <PainelCaminho
              dados={data}
              nos={data.nos}
              camadas={camadas}
              query={query}
              maxDireto={data.max_direto}
              de={sel.caminho}
              ate={sel.ate ?? null}
              onDe={(id) => setSel({ caminho: id, ate: sel.ate })}
              onAte={(id) => setSel({ caminho: sel.caminho, ate: id ?? undefined })}
              onDestacar={destacarCaminho}
              onNo={(id) => cy.current && focar(cy.current, id, true)}
              onFechar={() => {
                setSel(null);
                destacarCaminho(null);
              }}
            />
          )}
          {sel && "comunidades" in sel && data && (
            <PainelComunidades
              comunidades={data.comunidades}
              visiveis={visiveisPorComunidade}
              membroLigado={camadas.has("membro")}
              onLigarMembro={() => setCamadas((o) => new Set([...o, "membro"]))}
              nome={nome}
              destaque={destaque}
              onDestacar={destacarComunidade}
              onNo={(id) => cy.current && focar(cy.current, id, true)}
              onFechar={() => {
                setSel(null);
                destacarComunidade(null);
              }}
            />
          )}
          {sel && "intermediarios" in sel && data && (
            <PainelIntermediarios
              query={query}
              maxDireto={data.max_direto}
              onNo={(id) => cy.current && focar(cy.current, id, true)}
              onFechar={() => setSel(null)}
            />
          )}
          {sel && "ia" in sel && (
            <Gaveta onFechar={() => setSel(null)}>
              <PainelIA
                comunidades={data?.comunidades ?? []}
                escolhidos={escolhidos}
                setEscolhidos={setEscolhidos}
                escolher={(valor, onEscolher, rotulo) => <EscolherNo nos={pessoasRede} valor={valor} onEscolher={onEscolher} rotulo={rotulo} />}
                rotulo={nome}
                onCaminho={(a, b) => setSel({ caminho: a, ate: b })}
                onRelacao={(a, b) => setSel({ relacao: [a, b] })}
                onNo={(id) => cy.current && focar(cy.current, id, true)}
              />
            </Gaveta>
          )}
          {sel && "relacao" in sel && (
            <Gaveta onFechar={() => setSel(null)}>
              <div className="label">Relacionamento</div>
              <div className="mt-1 space-y-0.5 pr-6 text-base font-semibold">
                {sel.relacao.map((id) => (
                  <button type="button" key={id} className="block text-left hover:text-accent" onClick={() => cy.current && focar(cy.current, id, true)}>
                    {nome(id)}
                  </button>
                ))}
              </div>
              <RelacaoIA key={sel.relacao.join("|")} a={sel.relacao[0]} b={sel.relacao[1]} />
            </Gaveta>
          )}
          {noSel && (
            <PainelNo
              no={noSel}
              aparelho={data?.aparelhos.find((a) =>
                noSel.aparelho != null ? a.fonte_id === noSel.aparelho : !!noSel.titular && a.contas.some((c) => c.no === noSel.id),
              )}
              onJuntar={alternarJuntar}
              onConta={mudarConta}
              onCaminho={() => setSel({ caminho: noSel.id })}
              onPar={(a, b) => setSel({ relacao: [a, b] })}
              focado={foco?.no === noSel.id ? foco.saltos : null}
              onFoco={(saltos) => setFoco(saltos ? { no: noSel.id, saltos } : null)}
              onComunidade={(id) => {
                setSel({ comunidades: true });
                destacarComunidade(id);
              }}
              arestas={(data?.arestas ?? []).filter((e) => e.source === noSel.id || e.target === noSel.id)}
              nome={nome}
              onAresta={escolherAresta}
              onFechar={() => setSel(null)}
            />
          )}
          {arestaSel && (
            <PainelVinculo
              aresta={arestaSel}
              nome={nome}
              query={query}
              maxDireto={data?.max_direto ?? 3}
              sha={arestaSel.source.startsWith("h:") ? porId.get(arestaSel.source)?.sha256 : undefined}
              onNo={(id) => cy.current && focar(cy.current, id, true)}
              onFechar={() => setSel(null)}
            />
          )}
        </div>
      </div>
    </EscolhaRede.Provider>
  );
}
