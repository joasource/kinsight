import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useVirtualizer } from "@tanstack/react-virtual";
import clsx from "clsx";
import { AudioLines, ChevronDown, ChevronUp, Columns2, Eye, EyeOff, ListChecks, Minus, Plus, RotateCcw, Rows2, Search, Tags } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, ApiError } from "@/api/client";
import type { AudioDetalhe, AudioItem, Facetas, IdentificadoresDoItem, Momento, Pastas } from "@/api/types";
import { AcoesLote } from "@/components/AcoesLote";
import { ComboFiltro } from "@/components/ComboFiltro";
import { BotaoFiltroRapido } from "@/components/BotaoFiltroRapido";
import { corDaFonte } from "@/components/FontesChips";
import FilterBar from "@/components/FilterBar";
import BuscarPorPalavras from "@/components/BuscarPorPalavras";
import { frase, ROTULOS_FILTRO, useNomeFiltro } from "@/components/FiltrosAtivos";
import { GerenciadorMarcadores } from "@/components/GerenciadorMarcadores";
import { useMeta } from "@/components/Layout";
import { useAplicarMarcadores } from "@/components/Marcadores";
import { ProcessarLote } from "@/components/Processar";
import { Erro, useToast, Vazio } from "@/components/ui";
import { VazioDaLista } from "@/components/VazioDaLista";
import { GRUPOS_PADRAO, limitarColunas, type Disposicao } from "@/lib/analise";
import { emCampo, teclaOcupada, useAtalhos, useTecla } from "@/lib/atalhos";
import { useAuth } from "@/lib/auth";
import { usePC } from "@/lib/celular";
import {
  CHAVES,
  type Filtros,
  filtrosParaQuery,
  useFiltros,
  useLembrarFiltros,
  type Estado,
  estadosDe,
  type Marcavel,
  MARCAVEIS,
  marcarEstado,
} from "@/lib/filtros";
import { useCaso } from "@/lib/caso";
import { useFontes } from "@/lib/fontes";
import { CATEGORIA_IMAGEM, PRIORIDADE_REVISAO, CONTEUDO, num, RELEVANCIA, termosBusca, TIPO_ITEM, nomeDoLugar, TIPO_IMAGEM } from "@/lib/format";
import { rotuloChave, TRIAGEM, useCategorias } from "@/lib/llm";
import { alvoDasAcoes, COR_SEM, useMarcadores } from "@/lib/marcadores";
import { emPacote } from "@/lib/pacote";
import { ARVORE_FECHADA } from "@/lib/pastas";
import { APARELHO, definir, lerPreferencias, usePreferencias } from "@/lib/preferencias";
import { ArvoreFontes } from "./analise/ArvoreFontes";
import { alternar, comContagem, lerLista, ListaFaceta, ListaNivel, Rodape } from "./analise/Facetas";
import { ativosDe, BotaoLimpar, PainelFiltros } from "./analise/PainelFiltros";
import { ABAS_REL, relacionados, Relacionamentos, useDetalhe, Visualizador, type AbaRel, type AbaVer, type Parecido } from "./analise/Item";
import { temIa } from "./analise/PainelIa";
import { ocorrenciasDe, secoesTexto } from "./analise/Texto";
import { Galeria } from "./analise/Galeria";
import { ControlesLinhaTempo, LinhaTempo } from "./analise/LinhaTempo";
import { ControlesRotina, Rotina } from "./analise/Rotina";
import { alternarMaximizado, Mesa as MesaDoca, Minimizados, useEstadoMesa, type InfoPainel } from "./analise/Doca";
import { MidiaAberta } from "./analise/Midia";
import { MenuItem } from "./analise/MenuItem";
import { MenuAnexo, MenuOcorrencia } from "./analise/MenuRel";
import { ALTURA_LINHA, Tabela } from "./analise/Tabela";
import { useLinhas } from "./analise/linhas";
import { useMenus } from "./analise/menus";
import { useProcurarItem } from "./analise/procurar";
import { useSelecao } from "./analise/selecao";
import { useTelaCheia } from "./analise/telacheia";
import { ehItemDeAcervo } from "@/lib/acervos";

// Página Análise: mesa de trabalho inspirada no IPED. Filtros com contagem à esquerda, tabela no centro,
// relacionamentos e visualizador embaixo (ou o visualizador numa coluna à direita, na disposição vertical); cada aba é
// um painel que o analista move, solta, minimiza ou maximiza (pages/analise/Doca.tsx). Usa os mesmos filtros do
// Explorador (na URL), então dá para ir e voltar entre as duas páginas sem perder nada.

// Contagens que cada aba da esquerda pede ao servidor (só as das abas à vista).
const CAMPOS_ABA: Record<string, string[]> = {
  tipos: ["conteudo", "itens"],
  fontes: ["fontes"],
  ia: ["analisado", "llm_rel_min", "triagem", "categoria", "na_imagem", "tipo_imagem", "possivel_menor", "lugar_reconhecido"],
  minha: ["tag", "com_tag", "relevancia_min", "verificado"],
  filtros: [],
};
const FILTROS_IA: (keyof Filtros)[] = [
  "analisado",
  "llm_rel_min",
  "triagem",
  "categoria",
  "na_imagem",
  "tipo_imagem",
  "possivel_menor",
  "lugar_reconhecido",
  "com_lugar_reconhecido",
  "fora_da_triagem",
  "e_categoria",
  "nao_categoria",
  "e_na_imagem",
  "nao_na_imagem",
  "e_tipo_imagem",
  "nao_tipo_imagem",
  "e_lugar_reconhecido",
  "nao_lugar_reconhecido",
];
const FILTROS_MINHA: (keyof Filtros)[] = ["tag", "e_tag", "nao_tag", "com_tag", "relevancia_min", "verificado"];
const VISOES = GRUPOS_PADRAO.vis;
/** Opção "[Sem marcador]" da lista de marcadores (filtro com_tag=false). */
const SEM_MARCADOR = "[sem]";
/** Nome de cada painel em texto (título no dockview e barra das minimizadas). */
const NOMES: Record<string, string> = {
  tipos: "Tipos",
  fontes: "Fontes",
  ia: "IA",
  minha: "Minha análise",
  filtros: "Filtros",
  tabela: "Tabela",
  galeria: "Galeria",
  linha: "Linha do tempo",
  rotina: "Rotina",
  ...Object.fromEntries(ABAS_REL.map((a) => [`rel.${a.id}`, a.rotulo])),
  "ver.previa": "Pré-visualização",
  "ver.texto": "Texto",
  "ver.metadados": "Metadados",
  "ver.ia": "IA do item",
};
const nomeDoPainel = (id: string) => NOMES[id] ?? id;

export default function Analise() {
  if (APARELHO === "celular") return <SoComputador />;
  return <Mesa />;
}

function SoComputador() {
  const { filtros } = useFiltros();
  const q = filtrosParaQuery(filtros);
  return (
    <Vazio titulo="A Análise é feita para a tela do computador">
      No celular, use o Explorador, que tem os mesmos filtros.
      <div className="mt-3">
        <Link className="btn btn-primary" to={`/explorar${q}`}>
          <AudioLines className="size-4" /> Abrir o Explorador
        </Link>
      </div>
    </Vazio>
  );
}

function Mesa() {
  const { filtros, set, limpar } = useFiltros();
  const { caso: casoAberto } = useCaso();
  useLembrarFiltros("itens", casoAberto?.slug, filtros, set);
  const [sp, setSp] = useSearchParams();
  const { podeEditar } = useAuth();
  const toast = useToast();
  const { data: meta } = useMeta();
  const pc = usePC();
  const { lista: fontes, porId: fontePorId, varias: variasFontes } = useFontes();
  const prefs = usePreferencias();
  const comTecla = useTecla();
  const { lista: categorias, descricao: descricaoCategoria } = useCategorias();
  const marcadores = useMarcadores();
  const nomeFiltro = useNomeFiltro();
  const { aplicar: aplicarMarcadores } = useAplicarMarcadores();
  const [gerenciador, setGerenciador] = useState(false);

  const ordem = sp.get("ordem") || "ts";
  const direcao = (sp.get("dir") as "asc" | "desc" | null) ?? "asc";
  const sel = sp.get("audio") ? Number(sp.get("audio")) : null;
  const [lateral, setLateral] = useState<number | null>(null);
  const mesa = useEstadoMesa(nomeDoPainel);
  const ve = (id: string) => mesa.visiveis.has(id);
  // Ocorrência atual da aba Texto, guardada com o item e a busca a que se refere (outro item ou outra busca = a 1ª).
  const [marca, setMarca] = useState({ item: null as number | null, q: "", n: 0 });
  const vertical = prefs["analise.disposicao"] === "vertical";
  // Cabeçalho recolhido: busca e filtros viram uma linha fina com o resumo (clicar nela, h ou / mostra de novo).
  const recolhido = prefs["analise.cabecalho.recolhido"];
  const alternarCabecalho = () => definir("analise.cabecalho.recolhido", !recolhido);
  // Proteção do analista (como no IPED): desfoque e cinza nas imagens da página toda; "Mostrar este" abre só o
  // item no visualizador, até destacar outro.
  // Filtrando nudez ou a prioridade de revisão, o desfoque entra ligado mesmo que o analista o deixe desligado. O
  // botão o tira de tudo enquanto o filtro durar, sem mexer na preferência; ao entrar de novo no filtro, ele volta.
  const filtroSensivel = !!filtros.possivel_menor || !!filtros.na_imagem?.split(",").includes("nudez");
  const [liberado, setLiberado] = useState(false);
  if (!filtroSensivel && liberado) setLiberado(false);
  const desfoque = filtroSensivel ? !liberado : prefs["analise.desfoque"];
  const alternarDesfoque = () => (filtroSensivel ? setLiberado(!liberado) : definir("analise.desfoque", !desfoque));
  const cinza = prefs["analise.cinza"];
  const protegido = desfoque || cinza;
  const colunas = prefs["analise.galeria.colunas"];
  const [revelado, setRevelado] = useState<number | null>(null);
  const [processar, setProcessar] = useState<number[] | null>(null);
  const navigate = useNavigate();

  const setParam = useCallback(
    (k: string, v: string | null) =>
      setSp(
        (p) => {
          const n = new URLSearchParams(p);
          if (v == null) n.delete(k);
          else n.set(k, v);
          return n;
        },
        { replace: true },
      ),
    [setSp],
  );

  // Resultado por janelas esparsas (pages/analise/linhas.ts): ``linhas`` tem o tamanho do resultado e só as páginas
  // à vista (ou a do item procurado) são buscadas; ``itens`` são os já carregados, na ordem.
  const res = useLinhas(filtros, ordem, direcao);
  const { linhas, total, indice, pedir } = res;
  const itens = useMemo(() => linhas.filter((i): i is AudioItem => !!i), [linhas]);
  const termos = useMemo(() => termosBusca(filtros.q), [filtros.q]);
  const porSignificado = !!filtros.q?.trim() && !!filtros.modo && filtros.modo !== "exata";

  useEffect(() => setLateral(null), [sel]);

  const caixa = useRef<HTMLDivElement>(null);
  const virt = useVirtualizer({
    count: total,
    getScrollElement: () => caixa.current,
    estimateSize: () => ALTURA_LINHA,
    overscan: 20,
    // A lista começa depois do cabeçalho da tabela (que fica no fluxo, grudado no topo): o destacado que desce
    // precisa de mais uma linha e da barra de rolagem horizontal embaixo para ficar inteiro à vista.
    scrollPaddingEnd: ALTURA_LINHA + 12,
  });
  const vitens = virt.getVirtualItems();
  const vpri = vitens[0]?.index ?? 0;
  const vult = vitens[vitens.length - 1]?.index ?? 0;
  useEffect(() => pedir(vpri - 50, vult + 50), [vpri, vult, pedir]);

  // "Ir para o item" de um relacionamento: tira filtros e busca (mantém ordem e o resto) e destaca o item.
  const irSemFiltros = (id: number) =>
    setSp(
      (p) => {
        const n = new URLSearchParams([...p.entries()].filter(([k]) => !CHAVES.includes(k as keyof Filtros)));
        n.set("audio", String(id));
        return n;
      },
      { replace: true },
    );
  const destacar = (id: number | null) => setParam("audio", id == null ? null : String(id));
  const { idx, procurar, irParaItem } = useProcurarItem({
    filtros,
    ordem,
    direcao,
    sel,
    indice,
    carregando: res.carregando,
    porSignificado,
    total,
    pedir,
    destacar,
    irSemFiltros,
  });
  const irPara = (d: number) => {
    const i = idx < 0 ? 0 : idx + d;
    const n = linhas[i];
    if (n) destacar(n.id);
    else if (i >= 0 && i < total) pedir(i - 50, i + 50);
  };

  const { marcados, setMarcados, ancorar, alternarMarca, cliqueLinha, todos, selecionarTodos } = useSelecao({
    filtros,
    ordem,
    direcao,
    linhas,
    itens,
    indice,
    porSignificado,
    podeEditar,
    destacar,
  });
  const { aberta, setAberta, abrir, trocarAberta, trocarAbertaRel, fecharAberta, blocoAberta, maisAberta, foraDoFiltro } = useTelaCheia({
    sel,
    linhas,
    itens,
    indice,
    pedir,
    destacar,
    setParam,
    setLateral,
    filtro: [...sp.entries()].filter(([k]) => k !== "audio").join("&"),
  });
  const urlExplorador = (id?: number) => {
    const p = new URLSearchParams([...sp.entries()].filter(([k]) => k !== "ordem" && k !== "dir"));
    if (id != null) p.set("audio", String(id));
    return `/explorar?${p.toString()}`;
  };

  const { menu, menuAnexo, setMenuAnexo, menuOcorrencia, setMenuOcorrencia, fecharMenu, abrirMenu, menuRel, menuPeloTeclado } = useMenus({
    marcados,
    ancorar,
    sel,
    destacar,
    setLateral,
    set,
    nomeDoPainel,
  });

  // Disposição padrão: monta do zero (o arranjo próprio some, mas o aviso tem Desfazer).
  const restaurar = (d: Disposicao) => {
    definir("analise.disposicao", d);
    const antes = mesa.restaurar(d);
    if (antes) toast(`Disposição ${d} padrão.`, "ok", { rotulo: "Desfazer", fazer: () => mesa.desfazer(antes) });
  };
  const alternarDisposicao = () => restaurar(vertical ? "horizontal" : "vertical");
  const alternarVisao = () => {
    const atual = VISOES.findIndex(ve);
    mesa.mostrar(VISOES[(atual + 1) % VISOES.length]);
  };
  // m: maximiza (ou restaura) o grupo do visualizador, onde quer que ele esteja.
  const maximizarVisualizador = () => {
    const p = mesa.api?.getPanel(GRUPOS_PADRAO.ver.find(ve) ?? "ver.previa");
    if (!p) return;
    if (!p.group.api.isVisible) p.group.api.setVisible(true);
    alternarMaximizado(p.group);
  };
  useAtalhos("analise", {
    "analise.menu": () => {
      const a = itens.find((i) => i.id === sel) ?? detalhe;
      if (sel == null || !a) return false;
      const r = document.querySelector(`[data-item="${sel}"]`)?.getBoundingClientRect();
      menuPeloTeclado.current = Date.now();
      abrirMenu(r ? r.left + Math.min(48, r.width / 2) : window.innerWidth / 2, r ? r.bottom : window.innerHeight / 3, a);
    },
    "analise.selecionar": sel != null && (() => alternarMarca(sel, false)),
    // r: o painel de relacionamentos à vista ganha o foco (o primeiro, se houver mais de um); com o grupo minimizado,
    // ele volta.
    "analise.relacionamentos": () => {
      const id = GRUPOS_PADRAO.rel.find(ve);
      const p = id && mesa.api?.getPanel(id);
      if (!p) return false;
      if (!p.group.api.isVisible) p.group.api.setVisible(true);
      // depois de o grupo voltar a aparecer (setTimeout, que também roda com a janela sem foco; requestAnimationFrame não)
      setTimeout(() => document.querySelector<HTMLElement>(`[data-rel="${id.slice(4)}"]`)?.focus());
    },
    "analise.disposicao": alternarDisposicao,
    "analise.cabecalho": alternarCabecalho,
    "analise.maximizar": maximizarVisualizador,
    "analise.galeria": alternarVisao,
    "analise.desfoque": alternarDesfoque,
    "analise.cinza": () => definir("analise.cinza", !cinza),
    "analise.marcadores": () => setGerenciador(true),
    // Enter num botão ou link é dele.
    "analise.abrir": (e) => {
      if (sel == null || (e.target instanceof HTMLElement && e.target.closest("button, a, [role='button']"))) return false;
      abrir(sel);
    },
  });
  // Teclas dos marcadores (0 a 9, escolhidas no gerenciador): põem o marcador nos selecionados, ou no destacado se
  // não houver seleção; Alt ou Shift + a tecla tira. A tecla que um atalho já usa fica com o atalho.
  const refTeclas = useRef({ marcadores, marcados, sel, podeEditar, aplicarMarcadores, toast });
  refTeclas.current = { marcadores, marcados, sel, podeEditar, aplicarMarcadores, toast };
  useEffect(() => {
    const aoTeclar = (e: KeyboardEvent) => {
      const d = /^(?:Digit|Numpad)(\d)$/.exec(e.code)?.[1];
      if (!d || e.ctrlKey || e.metaKey || e.defaultPrevented || e.repeat || emCampo(e.target) || document.querySelector(".k-modal, .k-popup")) return;
      if (e.code.startsWith("Numpad") && !/^\d$/.test(e.key)) return; // teclado numérico sem Num Lock: são as setas
      const tirar = e.altKey || e.shiftKey;
      const v = lerPreferencias();
      if ((!tirar && !v["atalhos.simples"]) || teclaOcupada(d, v)) return;
      const r = refTeclas.current;
      const m = r.marcadores.porTecla.get(d);
      if (!m || !r.podeEditar) return;
      e.preventDefault();
      const ids = alvoDasAcoes(r.marcados, r.sel);
      if (!ids.length) r.toast(`Destaque ou selecione itens para ${tirar ? "tirar" : "pôr"} “${m.nome}”.`, "erro");
      else r.aplicarMarcadores(ids, [m.nome], tirar);
    };
    window.addEventListener("keydown", aoTeclar);
    return () => window.removeEventListener("keydown", aoTeclar);
  }, []);
  const [focarBusca, setFocarBusca] = useState(false);
  useEffect(() => {
    if (!focarBusca || recolhido) return;
    setFocarBusca(false);
    const el = document.querySelector<HTMLInputElement>('[data-atalho="busca"]');
    el?.focus();
    el?.select();
  }, [focarBusca, recolhido]);
  useAtalhos("global", {
    "global.busca": () => {
      if (recolhido) definir("analise.cabecalho.recolhido", false);
      setFocarBusca(true);
    },
    "explorador.selecionar-todos": (e) => {
      if (emCampo(e.target) || !itens.length) return false;
      selecionarTodos();
    },
  });
  // Sem item destacado, as teclas de próximo/anterior da gaveta começam pelo primeiro da tabela; nas abas Texto,
  // Metadados e IA (sem a gaveta montada) elas andam pela tabela do mesmo jeito.
  useAtalhos("gaveta", { "gaveta.proximo": () => irPara(1), "gaveta.anterior": () => irPara(-1) }, (sel == null || !ve("ver.previa")) && itens.length > 0);

  // ?rel=momento (vindo de Conversas, "O que aconteceu em volta"): mostra o painel quando a mesa estiver montada.
  const relDaUrl = sp.get("rel");
  useEffect(() => {
    if (!relDaUrl || !mesa.api) return;
    mesa.mostrar(`rel.${relDaUrl}`);
    setParam("rel", null);
  }, [relDaUrl, mesa, setParam]);

  const detalhe = useDetalhe(sel).data as AudioDetalhe | undefined;
  const vendo = lateral ?? sel;
  useEffect(() => setRevelado(null), [vendo]);
  const status = useDetalhe(vendo).data;
  const parecidos = useQuery({
    queryKey: ["parecidos", sel, 30],
    queryFn: () => api.get<Parecido>(`/audios/${sel}/parecidos`, { limit: 30 }),
    enabled: sel != null && ve("rel.parecidos"),
    staleTime: 60_000,
  }).data;
  const minutosMomento = prefs["analise.momento.minutos"];
  const aproxMomento = prefs["analise.momento.aproximados"];
  const momento = useQuery({
    queryKey: ["momento", sel, minutosMomento, aproxMomento],
    queryFn: () => api.get<Momento>("/momento", { item: sel, antes: minutosMomento, depois: minutosMomento, aproximados: aproxMomento }),
    enabled: sel != null && ve("rel.momento"),
    staleTime: 60_000,
    placeholderData: (antes) => antes,
  }).data;
  const identificados = useQuery({
    queryKey: ["identificadores", "item", sel],
    queryFn: () => api.get<IdentificadoresDoItem>(`/identificadores/item/${sel}`),
    enabled: sel != null && ve("rel.identificadores"),
    staleTime: 60_000,
  }).data;
  const rel = relacionados(detalhe, parecidos?.itens, identificados);
  // Ocorrências dos termos no item destacado (a mesma conta da aba Texto, que mostra o que está no visualizador).
  const ocorrencias = useMemo(() => ocorrenciasDe(secoesTexto(detalhe), termos), [detalhe, termos]);
  const ocorrencia = marca.item === vendo && marca.q === (filtros.q ?? "") ? marca.n : 0;
  const setOcorrencia = (item: number | null) => (n: number) => setMarca({ item, q: filtros.q ?? "", n });
  const irOcorrencia = (n: number) => {
    setLateral(null);
    setOcorrencia(sel)(n);
    mesa.mostrar("ver.texto");
  };

  // ── Coluna da esquerda: contagens sobre o resultado atual, cada campo sem o próprio filtro ──
  // No computador a aba Fontes é a árvore de pastas, com contagem própria; o Caso portátil fica com a lista de fontes.
  const comArvore = !emPacote();
  const campos = Object.entries(CAMPOS_ABA).flatMap(([id, c]) => (ve(id) && !(id === "fontes" && comArvore) ? c : []));
  const fq = useQuery({
    queryKey: ["audios", "facetas", filtros, campos],
    queryFn: () => api.get<Facetas>("/audios/facetas", { ...filtros, campos: campos.join(",") }),
    enabled: campos.length > 0,
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });
  // As contagens da árvore não dependem das pastas marcadas: fora da chave, clicar numa pasta não as refaz.
  const semPastas = { ...filtros };
  delete semPastas.pastas;
  const pq = useQuery({
    queryKey: ["audios", "pastas", semPastas],
    queryFn: () => api.get<Pastas>("/audios/pastas", { ...semPastas }),
    enabled: comArvore && ve("fontes"),
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });
  const [arvore, setArvore] = useState(ARVORE_FECHADA);
  const contagem = (nome: string) => {
    const l = fq.data?.campos[nome];
    return l ? new Map(l.map((c) => [c.valor, c.n])) : undefined;
  };
  const ativos = ativosDe(filtros);
  const filtra = (...ks: (keyof Filtros)[]) => ks.some((k) => !!filtros[k]);
  const lista = (k: keyof Filtros) => ({
    selecionados: lerLista(filtros[k]),
    onAlternar: (v: string) => set({ [k]: alternar(filtros[k], v) }),
  });
  // Listas com OU (o clique), E e NÃO por valor.
  const marcavel = (k: Marcavel) => {
    const { ou, e, nao } = estadosDe(filtros, k);
    const marcar = (v: string, estado: Estado) => set(marcarEstado(filtros, k, v, estado));
    return { selecionados: ou, onAlternar: (v: string) => marcar(v, "ou"), estados: { e: MARCAVEIS[k].e ? e : undefined, nao, onMarcar: marcar } };
  };
  const marcadosEm = (k: Marcavel) => Object.values(estadosDe(filtros, k)).flat();
  // Sim/não: uma opção por vez (as duas juntas seriam tudo).
  const unico = (k: keyof Filtros) => ({
    selecionados: filtros[k] ? [filtros[k]!] : [],
    onAlternar: (v: string) => set({ [k]: filtros[k] === v ? undefined : v }),
  });
  const rodape = fq.data?.sem_busca
    ? "Contagens sem a busca por significado (só ela não entra)."
    : "Itens do resultado atual. Clicar soma a opção (qualquer uma delas); clicar de novo tira.";
  const niveis = RELEVANCIA.map((r, i) => ({ valor: String(i), rotulo: r }));
  const simNao = (sim: string, nao: string) => [
    { valor: "true", rotulo: sim },
    { valor: "false", rotulo: nao },
  ];

  // ── Painéis da mesa: conteúdo, aba e botões de cada um (pages/analise/Doca.tsx desenha) ──
  const rodapeNivel = `${rodape} Relevância: escolhe o mínimo (ele e os de cima).`;
  // Palpite do Google Fotos pela imagem: a lista só aparece quando há algum no resultado ou um nome marcado.
  const lugaresMarcados = marcadosEm("lugar_reconhecido");
  const contagemLugares = contagem("lugar_reconhecido");
  const lugares = [...new Set([...(contagemLugares?.keys() ?? []), ...lugaresMarcados])].map((v) => ({
    valor: v,
    rotulo: nomeDoLugar(v),
    n: contagemLugares ? (contagemLugares.get(v) ?? 0) : undefined,
  }));
  const corpoIa = (
    <>
      <ListaFaceta titulo="Analisado pela IA" opcoes={comContagem(simNao("Analisado", "Sem análise"), contagem("analisado"))} {...unico("analisado")} />
      <ListaNivel
        titulo="Relevância da IA"
        niveis={comContagem(niveis, contagem("llm_rel_min"))}
        minimo={filtros.llm_rel_min}
        onMinimo={(v) => set({ llm_rel_min: v })}
      />
      <ListaFaceta
        titulo="Decisão na Triagem"
        opcoes={comContagem(
          Object.entries(TRIAGEM).map(([k, v]) => ({ valor: k, rotulo: v })),
          contagem("triagem"),
        )}
        {...lista("triagem")}
      />
      <ListaFaceta
        titulo="Categoria"
        opcoes={comContagem(
          categorias.map((c) => ({ valor: c.chave, rotulo: rotuloChave(c.chave), dica: descricaoCategoria(c.chave) })),
          contagem("categoria"),
        ).map((o) => ({ ...o, rotulo: rotuloChave(o.valor) }))}
        {...marcavel("categoria")}
      />
      <ListaFaceta
        titulo="Na imagem"
        opcoes={comContagem(
          Object.entries(CATEGORIA_IMAGEM).map(([k, v]) => ({ valor: k, rotulo: v })),
          contagem("na_imagem"),
        ).filter((o) => o.n !== 0 || marcadosEm("na_imagem").includes(o.valor))}
        {...marcavel("na_imagem")}
      />
      {(!!marcadosEm("tipo_imagem").length || !!contagem("tipo_imagem")?.size) && (
        <ListaFaceta
          titulo="Tipo de imagem (sugestão da IA)"
          opcoes={comContagem(
            Object.entries(TIPO_IMAGEM).map(([k, v]) => ({ valor: k, rotulo: v })),
            contagem("tipo_imagem"),
          ).filter((o) => o.n !== 0 || marcadosEm("tipo_imagem").includes(o.valor))}
          {...marcavel("tipo_imagem")}
          rodape="A conferir com a imagem. Uma imagem pode estar em dois tipos (comprovante e captura de tela). Só imagens já descritas; fora do filtro não quer dizer que não seja daquele tipo."
        />
      )}
      {(!!filtros.possivel_menor || !!contagem("possivel_menor")?.size) && (
        <ListaFaceta
          titulo="Prioridade de revisão (IA local)"
          opcoes={comContagem(
            Object.entries(PRIORIDADE_REVISAO).map(([k, v]) => ({ valor: k, rotulo: v })),
            contagem("possivel_menor"),
          )}
          {...lista("possivel_menor")}
          rodape="Sugestão para olhar primeiro; não é constatação nem estimativa de idade. Sem marca não quer dizer descartado: a IA erra e, no vídeo, vê só até 6 quadros."
        />
      )}
      {lugares.length > 0 && (
        <ListaFaceta
          titulo="Lugar reconhecido na imagem (palpite do Google)"
          opcoes={lugares}
          {...marcavel("lugar_reconhecido")}
          rodape="Palpite do Google pelo conteúdo da imagem; não é a localização da mídia nem do aparelho."
        />
      )}
      {/* Vale para a aba toda: no meio dela, parecia só da lista de cima. */}
      <Rodape>{`${rodapeNivel} E: tem que ter; ⊘: não pode ter.`}</Rodape>
    </>
  );
  const corpoMinha = (
    <>
      <ListaFaceta
        titulo="Marcadores"
        opcoes={[
          ...comContagem(
            marcadores.lista.map((m) => ({
              valor: m.nome,
              rotulo: m.tecla ? `${m.nome} · ${m.tecla}` : m.nome,
              cor: m.cor,
              dica: [m.comentario, m.tecla && `Tecla ${m.tecla} põe; Alt ou Shift + ${m.tecla} tira`].filter(Boolean).join("\n") || undefined,
            })),
            contagem("tag"),
          ).map((o) => ({ ...o, cor: o.cor ?? marcadores.cor(o.valor) })),
          { valor: SEM_MARCADOR, rotulo: "[Sem marcador]", cor: COR_SEM, n: contagem("com_tag")?.get("false") ?? (contagem("com_tag") ? 0 : undefined) },
        ]}
        selecionados={filtros.com_tag === "false" ? [SEM_MARCADOR] : lerLista(filtros.tag)}
        onAlternar={(v) =>
          v === SEM_MARCADOR
            ? set({ com_tag: filtros.com_tag === "false" ? undefined : "false", tag: undefined, e_tag: undefined })
            : set(marcarEstado(filtros, "tag", v, "ou"))
        }
        estados={{ ...marcavel("tag").estados, fixos: [SEM_MARCADOR] }}
      />
      <ListaNivel
        titulo="Minha relevância"
        niveis={comContagem(niveis, contagem("relevancia_min"))}
        minimo={filtros.relevancia_min}
        onMinimo={(v) => set({ relevancia_min: v })}
      />
      <ListaFaceta
        titulo="Verificado"
        opcoes={comContagem(simNao("Verificado", "Não verificado"), contagem("verificado"))}
        {...unico("verificado")}
        rodape={rodapeNivel}
      />
    </>
  );

  // Tabela e galeria mostram o mesmo resultado: o aviso de erro, carregando ou vazio é o mesmo nas duas.
  const avisoResultado: ReactNode =
    res.erro instanceof ApiError && res.erro.status === 409 ? (
      <Vazio titulo="A busca por significado ainda não foi preparada neste caso">
        Prepare-a pelo Explorador.
        <BuscarPorPalavras erro={res.erro} filtros={filtros} set={set} />
      </Vazio>
    ) : res.erro ? (
      <div className="p-4">
        <Erro erro={res.erro} />
        <BuscarPorPalavras erro={res.erro} filtros={filtros} set={set} />
      </div>
    ) : res.carregando ? (
      <div className="p-4 text-sm text-muted">Carregando…</div>
    ) : total === 0 ? (
      <VazioDaLista titulo="Nenhum item encontrado" filtros={filtros} set={set} />
    ) : null;
  const corpoGaleria = avisoResultado ?? (
    <Galeria
      linhas={linhas}
      idxDestacado={idx}
      total={total}
      colunas={colunas}
      destacado={sel}
      marcados={marcados}
      termos={termos}
      onFaixa={pedir}
      onColunas={(n) => definir("analise.galeria.colunas", n)}
      onClique={cliqueLinha}
      onAbrir={abrir}
      onDestacar={(id) => {
        ancorar(id);
        destacar(id);
      }}
      onMarcar={alternarMarca}
      onMenu={(e, a) => abrirMenu(e.clientX, e.clientY, a)}
    />
  );
  const corpoTabela = avisoResultado ?? (
    <Tabela
      linhas={linhas}
      idxDestacado={idx}
      total={total}
      virt={virt}
      caixa={caixa}
      destacado={sel}
      marcados={marcados}
      termos={termos}
      ordem={ordem}
      direcao={direcao}
      ordenavel={!porSignificado}
      comFonte={variasFontes}
      fontes={fontePorId}
      filtros={filtros}
      setFiltros={set}
      onOrdenar={(o) =>
        setSp(
          (p) => {
            const n = new URLSearchParams(p);
            n.set("dir", o === ordem && direcao === "asc" ? "desc" : "asc");
            n.set("ordem", o);
            return n;
          },
          { replace: true },
        )
      }
      onClique={cliqueLinha}
      onAbrir={abrir}
      onMarcar={alternarMarca}
      onMarcarTodos={() => setMarcados(itens.every((i) => marcados.has(i.id)) ? new Set() : new Set(itens.map((i) => i.id)))}
      onMenu={(e, a) => abrirMenu(e.clientX, e.clientY, a)}
    />
  );
  const protecao = (
    <>
      <BotaoProtecao
        ativo={desfoque}
        onClick={alternarDesfoque}
        titulo={comTecla(
          filtroSensivel && desfoque ? "Ligado pelo filtro: mostrar todas as imagens enquanto ele durar" : "Desfocar as imagens da galeria e do visualizador",
          "analise.desfoque",
        )}
      >
        Desfoque
      </BotaoProtecao>
      <BotaoProtecao
        ativo={cinza}
        onClick={() => definir("analise.cinza", !cinza)}
        titulo={comTecla("Imagens em tons de cinza na galeria e no visualizador", "analise.cinza")}
      >
        Cinza
      </BotaoProtecao>
    </>
  );
  const contagemRel: Partial<Record<AbaRel, number | undefined>> = !detalhe
    ? {}
    : {
        ocorrencias: termos.length ? ocorrencias.length : undefined,
        duplicatas: rel.duplicatas.length,
        anexos: detalhe.anexos?.length ?? 0,
        respostas: rel.respostas.length,
        fontes: rel.fontes.length,
        identificadores: identificados ? rel.identificadores.length : undefined,
        momento: momento?.centro_id === detalhe.id ? Math.max(momento.resumo.itens - 1, 0) : undefined,
        parecidos: parecidos?.indice ? rel.parecidos.length : undefined,
      };

  const info = (id: string): InfoPainel => {
    const nome = nomeDoPainel(id);
    if (id.startsWith("rel.")) {
      const a = ABAS_REL.find((x) => `rel.${x.id}` === id);
      const n = a && contagemRel[a.id];
      return { nome, rotulo: n != null ? `${nome} (${num(n)})` : nome, dica: a?.dica };
    }
    switch (id) {
      case "tipos":
        return { nome, rotulo: nome, filtrando: filtra("itens", "nao_itens", "conteudo") };
      case "fontes":
        return { nome, rotulo: nome, filtrando: filtra("fontes", "pastas") };
      case "ia":
        return { nome, rotulo: nome, dica: "O que a análise por IA atribuiu", filtrando: filtra(...FILTROS_IA) };
      case "minha":
        return {
          nome,
          rotulo: nome,
          dica: comTecla("Marcadores, relevância e verificação dadas pelo analista", "analise.marcadores"),
          filtrando: filtra(...FILTROS_MINHA),
        };
      case "filtros":
        return { nome, rotulo: ativos.length ? `Filtros (${ativos.length})` : nome, dica: "Tudo o que está restringindo o resultado" };
      case "tabela":
        return { nome, rotulo: nome, dica: comTecla("Uma linha por item", "analise.galeria") };
      case "galeria":
        return {
          nome,
          rotulo: protegido ? (
            <span className="flex items-center gap-1">
              Galeria <EyeOff className="size-3" aria-label="imagens protegidas" />
            </span>
          ) : (
            nome
          ),
          dica: comTecla(`Miniaturas dos itens, na ordem da tabela${protegido ? " · imagens protegidas (desfoque/cinza ligado)" : ""}`, "analise.galeria"),
        };
      case "linha":
        return {
          nome,
          rotulo: nome,
          dica: comTecla("Itens do resultado por período; arrastar ou clicar filtra de/até", "analise.galeria"),
          filtrando: filtra("de", "ate"),
        };
      case "rotina":
        return {
          nome,
          rotulo: nome,
          dica: comTecla("Mapa de calor dia da semana × hora; clicar ou arrastar filtra dia e hora (Ctrl soma retângulos)", "analise.galeria"),
          filtrando: filtra("dia_semana", "hora_de", "hora_ate", "rotina"),
        };
      case "ver.previa":
        return { nome, rotulo: vendo != null ? `Item #${vendo}` : nome, dica: "O item como na gaveta do Explorador: mídia, revisão e contexto" };
      case "ver.texto":
        return { nome, rotulo: nome, dica: "Mensagem ou transcrição e o texto lido dos anexos, com os termos da busca realçados (F3 passa de um a outro)" };
      case "ver.metadados":
        return { nome, rotulo: nome, dica: "Todas as propriedades do item, copiáveis" };
      case "ver.ia":
        return { nome, rotulo: status && temIa(status) ? "IA ●" : "IA", dica: "O que a IA disse do item: texto, imagem e voz" };
    }
    return { nome, rotulo: nome };
  };

  const conteudo = (id: string): ReactNode => {
    if (id.startsWith("rel."))
      return (
        <Relacionamentos
          detalhe={detalhe}
          aba={id.slice(4) as AbaRel}
          vendo={vendo}
          termos={termos}
          ocorrencias={ocorrencias}
          ocorrenciaAtual={ve("ver.texto") && lateral == null ? ocorrencia : -1}
          parecidos={parecidos}
          momento={{
            dados: momento,
            minutos: minutosMomento,
            aproximados: aproxMomento,
            onMinutos: (n) => definir("analise.momento.minutos", n),
            onAproximados: (v) => definir("analise.momento.aproximados", v),
            onMarcar: podeEditar ? (nome, ids) => aplicarMarcadores(ids, [nome]) : undefined,
          }}
          identificados={identificados}
          onFiltrarIdentificador={(f) => set({ identificador: f })}
          nomeFonte={nomeFonteDe}
          onAbrir={(id) => setLateral(id === sel ? null : id)}
          onOcorrencia={irOcorrencia}
          onAnexo={() => {
            setLateral(null);
            mesa.mostrar("ver.previa");
          }}
          onMenu={menuRel(id.slice(4) as AbaRel)}
          onMenuAnexo={(e, anexo, k) => setMenuAnexo({ x: e.clientX, y: e.clientY, anexo, k })}
          onMenuOcorrencia={(e, o) => setMenuOcorrencia({ x: e.clientX, y: e.clientY, o })}
        />
      );
    if (id.startsWith("ver."))
      return (
        <div className={clsx("absolute inset-0", revelado != null && revelado === vendo && "k-revelar")}>
          <Visualizador
            id={vendo}
            aba={id.slice(4) as AbaVer}
            lateral={lateral != null}
            termos={termos}
            ocorrencia={ocorrencia}
            nomeFonte={nomeFonteDe}
            onOcorrencia={setOcorrencia(vendo)}
            onFiltrarIdentificador={(f) => set({ identificador: f })}
            onFechar={() => (lateral != null ? setLateral(null) : destacar(null))}
            onVoltar={() => setLateral(null)}
            onSelect={(id) => setLateral(id === sel ? null : id)}
            onPrev={lateral == null && idx > 0 ? () => irPara(-1) : undefined}
            onNext={lateral == null && idx >= 0 && idx < total - 1 ? () => irPara(1) : undefined}
          />
        </div>
      );
    switch (id) {
      case "tipos":
        return (
          <>
            {(pc && Object.keys(meta?.conteudos ?? {}).length > 1) || filtros.conteudo ? (
              <ListaFaceta
                titulo="Conteúdo"
                opcoes={comContagem(
                  Object.keys(meta?.conteudos ?? {})
                    .sort((a, b) => Object.keys(CONTEUDO).indexOf(a) - Object.keys(CONTEUDO).indexOf(b))
                    .map((k) => ({ valor: k, rotulo: CONTEUDO[k] ?? k })),
                  contagem("conteudo"),
                )}
                {...lista("conteudo")}
              />
            ) : null}
            <ListaFaceta
              titulo="Tipo de item"
              opcoes={comContagem(
                Object.keys(meta?.tipos_item ?? {})
                  .sort((a, b) => Number(a === "midia_ausente") - Number(b === "midia_ausente"))
                  .map((k) => ({
                    valor: k,
                    rotulo: TIPO_ITEM[k] ?? k,
                    dica: k === "midia_ausente" ? "Itens de mídia ou com anexo cujo arquivo não foi localizado na extração" : undefined,
                  })),
                contagem("itens"),
              )}
              {...marcavel("itens")}
              rodape={`${rodape} ⊘: não pode ser.`}
            />
          </>
        );
      case "fontes":
        if (comArvore) return <ArvoreFontes dados={pq.data} erro={pq.error} filtros={filtros} set={set} estado={arvore} setEstado={setArvore} />;
        return (
          <ListaFaceta
            titulo="Fontes"
            opcoes={comContagem(
              (meta?.fontes ?? []).map((f) => ({
                valor: String(f.id),
                rotulo: f.rotulo || `fonte #${f.id}`,
                cor: corDaFonte(fontes, f.id),
                dica: f.caminho,
              })),
              contagem("fontes"),
            )}
            {...lista("fontes")}
            rodape={`${rodape} Cada fonte conta as suas mensagens, inclusive as que outra fonte também tem.`}
          />
        );
      case "ia":
        return corpoIa;
      case "minha":
        return corpoMinha;
      case "filtros":
        return <PainelFiltros filtros={filtros} set={set} limpar={limpar} />;
      case "tabela":
        return corpoTabela;
      case "galeria":
        return corpoGaleria;
      case "linha":
        return (
          <LinhaTempo
            filtros={filtros}
            set={set}
            granularidade={prefs["analise.linha.granularidade"]}
            serie={variasFontes ? prefs["analise.linha.serie"] : "tipo"}
            instante={detalhe?.ts_epoch}
            fontes={fontes}
            nomeFonte={nomeFonteDe}
          />
        );
      case "rotina":
        return <Rotina filtros={filtros} set={set} ts={detalhe?.ts_local} nomeFonte={nomeFonteDe} />;
    }
    return null;
  };

  const acoes = (id: string): ReactNode => {
    if (id.startsWith("ver."))
      return (
        protegido &&
        vendo != null && (
          <button
            className={clsx("btn btn-ghost px-2 py-0.5 text-xs", revelado === vendo && "text-accent")}
            onClick={() => setRevelado(revelado === vendo ? null : vendo)}
            title={revelado === vendo ? "Voltar a proteger as imagens deste item" : "Mostrar as imagens deste item sem desfoque/cinza (até destacar outro)"}
          >
            {revelado === vendo ? <EyeOff className="size-3.5" /> : <Eye className="size-3.5" />} {revelado === vendo ? "Proteger" : "Mostrar este"}
          </button>
        )
      );
    if (id === "linha")
      return (
        <>
          <ControlesLinhaTempo
            filtros={filtros}
            set={set}
            granularidade={prefs["analise.linha.granularidade"]}
            serie={prefs["analise.linha.serie"]}
            variasFontes={variasFontes}
          />
          {protecao}
        </>
      );
    if (id === "galeria")
      return (
        <>
          <span className="mr-1 flex items-center gap-0.5 text-xs text-muted" title="Colunas da galeria (Ctrl + roda do mouse na galeria)">
            <button
              className="btn btn-ghost p-1"
              disabled={colunas <= 2}
              onClick={() => definir("analise.galeria.colunas", limitarColunas(colunas - 1))}
              aria-label="Menos colunas (miniaturas maiores)"
            >
              <Minus className="size-3.5" />
            </button>
            <span className="w-5 text-center tabular-nums">{colunas}</span>
            <button
              className="btn btn-ghost p-1"
              disabled={colunas >= 20}
              onClick={() => definir("analise.galeria.colunas", limitarColunas(colunas + 1))}
              aria-label="Mais colunas (miniaturas menores)"
            >
              <Plus className="size-3.5" />
            </button>
          </span>
          {protecao}
        </>
      );
    if (id === "rotina")
      return (
        <>
          <ControlesRotina filtros={filtros} set={set} />
          {protecao}
        </>
      );
    if (id === "tabela") return protecao;
    return null;
  };

  return (
    <div className={clsx("flex h-full min-h-0 flex-col", desfoque && "k-desfoque", cinza && "k-cinza")}>
      {recolhido ? (
        <div className="flex min-w-0 items-center gap-3 border-b border-border bg-surface-2 px-4 py-0.5 text-xs">
          <button
            className="btn btn-ghost min-w-0 gap-2 px-1.5 py-0.5 text-xs"
            onClick={alternarCabecalho}
            title={comTecla("Mostrar a busca e os filtros", "analise.cabecalho")}
          >
            <ChevronDown className="size-3.5 shrink-0" />
            <span className="font-semibold text-text">Análise</span>
            {filtros.q?.trim() && (
              <span className="flex min-w-0 items-center gap-1 text-muted">
                <Search className="size-3 shrink-0" />
                <span className="truncate">{filtros.q}</span>
              </span>
            )}
          </button>
          {ativos.length > 0 && (
            <span
              className="shrink-0 rounded bg-danger px-1.5 py-0.5 font-medium text-white"
              title={ativos.map((k) => `${ROTULOS_FILTRO[k] ?? k} ${frase(nomeFiltro, k, filtros)}`).join("\n")}
            >
              {ativos.length === 1 ? "1 filtro" : `${ativos.length} filtros`}
            </span>
          )}
          <span className="shrink-0 text-muted">
            <b className="text-text tabular-nums">{num(total)}</b> itens
          </span>
          {marcados.size > 0 && (
            <span className="shrink-0 text-muted">
              <b className="text-text tabular-nums">{num(marcados.size)}</b> selecionados
            </span>
          )}
          <div className="ml-auto flex shrink-0 items-center gap-1">
            <BotaoFiltroRapido filtros={filtros} compacto />
            <BotaoLimpar n={ativos.length} onLimpar={limpar} />
            <button
              className="btn btn-ghost px-2 py-0.5 text-xs"
              onClick={() => setGerenciador(true)}
              title={comTecla("Criar, editar e aplicar marcadores", "analise.marcadores")}
            >
              <Tags className="size-3.5" /> Marcadores
            </button>
          </div>
        </div>
      ) : (
        <>
          <FilterBar filtros={filtros} set={set} limpar={limpar} irParaItem={irParaItem} modoInicial />
          <div className="flex flex-wrap items-center gap-3 border-b border-border px-4 py-1.5 text-sm">
            <span className="font-semibold">Análise</span>
            <ComboFiltro filtros={filtros} set={set} />
            <BotaoFiltroRapido filtros={filtros} />
            <span className="text-muted">
              <b className="text-text tabular-nums">{num(total)}</b> itens
            </span>
            {podeEditar && !porSignificado && total > 0 && marcados.size < total && (
              <button
                className="btn btn-ghost px-2 py-1 text-xs"
                disabled={todos.isPending}
                onClick={() => todos.mutate()}
                title="Marca todos os itens do filtro atual, inclusive os que ainda não apareceram na tabela"
              >
                <ListChecks className="size-3.5" /> Selecionar todos ({num(total)})
              </button>
            )}
            {marcados.size > 0 && podeEditar ? (
              <AcoesLote ids={[...marcados]} onLimpar={() => setMarcados(new Set())} />
            ) : (
              <span className="text-xs text-faint">
                Clique destaca · ↑ ↓ navegam · duplo clique ou Enter abre a mídia · clique direito abre o menu · Ctrl+clique seleciona · Shift+clique seleciona
                intervalo · s seleciona o destacado · r leva as teclas aos relacionamentos · teclas dos marcadores põem (Alt tira)
              </span>
            )}
            <div className="ml-auto flex items-center gap-1">
              <BotaoLimpar n={ativos.length} onLimpar={limpar} />
              <button
                className="btn btn-ghost px-2 py-1 text-xs"
                onClick={alternarCabecalho}
                title={comTecla("Recolher a busca e os filtros numa linha fina, para dar mais espaço às regiões", "analise.cabecalho")}
              >
                <ChevronUp className="size-3.5" /> Recolher
              </button>
              <button
                className="btn btn-ghost px-2 py-1 text-xs"
                onClick={() => setGerenciador(true)}
                title={comTecla("Criar, editar e aplicar marcadores", "analise.marcadores")}
              >
                <Tags className="size-3.5" /> Marcadores
              </button>
              <button
                className="btn btn-ghost px-2 py-1 text-xs"
                onClick={alternarDisposicao}
                title={comTecla(`Montar a disposição padrão ${vertical ? "horizontal" : "vertical"} (o arranjo atual dá para desfazer)`, "analise.disposicao")}
              >
                {vertical ? <Columns2 className="size-3.5" /> : <Rows2 className="size-3.5" />} {vertical ? "Vertical" : "Horizontal"}
              </button>
              <button
                className="btn btn-ghost px-2 py-1 text-xs"
                onClick={() => restaurar(vertical ? "vertical" : "horizontal")}
                disabled={prefs["analise.layout"].length === 0}
                title="Voltar os painéis à disposição padrão: lugares, tamanhos, minimizados e flutuantes"
              >
                <RotateCcw className="size-3.5" /> Restaurar
              </button>
              <Link className="btn btn-ghost px-2 py-1 text-xs" to={urlExplorador()} title="Abrir os mesmos filtros e o item destacado no Explorador">
                <AudioLines className="size-3.5" /> Explorador
              </Link>
            </div>
          </div>
        </>
      )}

      <MesaDoca conteudo={{ info, conteudo, acoes }} aoPronto={mesa.aoPronto} />

      {aberta &&
        (aberta.lista ? (
          <MidiaAberta
            itens={aberta.lista}
            aberta={aberta}
            total={aberta.lista.length}
            termos={termos}
            nomeFonte={nomeFonteDe}
            temMais={false}
            onMais={nada}
            onTrocar={trocarAbertaRel}
            onClose={fecharAberta}
          />
        ) : (
          <MidiaAberta
            itens={blocoAberta.itens}
            deslocamento={blocoAberta.ini}
            aberta={aberta}
            total={total}
            termos={termos}
            nomeFonte={nomeFonteDe}
            temMais={blocoAberta.fim < total + (foraDoFiltro ? 1 : 0)}
            foraDoFiltro={foraDoFiltro}
            onMais={maisAberta}
            onTrocar={trocarAberta}
            onClose={fecharAberta}
          />
        ))}
      {menu && (
        <MenuItem
          alvo={menu}
          itens={itens}
          marcados={marcados}
          podeEditar={podeEditar}
          comFonte={variasFontes}
          nomeFonte={nomeFonteDe}
          set={set}
          urlExplorador={urlExplorador}
          urlConversa={(a) => (a.conversa_id != null && !ehItemDeAcervo(a.app) ? `/conversas/${a.conversa_id}?audio=${a.id}` : null)}
          onAbrir={(id) => abrir(id, menu.rel?.lista)}
          onSelecionar={(id) => alternarMarca(id, false)}
          onSelecionarTodos={selecionarTodos}
          onLimparSelecao={() => setMarcados(new Set())}
          onGerenciar={() => setGerenciador(true)}
          onProcessar={setProcessar}
          onVer={(aba, id) => {
            if (id !== sel) destacar(id);
            setLateral(null);
            mesa.mostrar(`rel.${aba}`);
          }}
          onIr={navigate}
          onDestacar={(id) => {
            ancorar(id);
            procurar(id);
          }}
          onIrItem={irSemFiltros}
          naTabela={(id) => (indice.has(id) ? true : null)}
          onFechar={fecharMenu}
        />
      )}
      {menuAnexo && detalhe && (
        <MenuAnexo
          alvo={menuAnexo}
          item={detalhe}
          podeEditar={podeEditar}
          onPrevia={() => {
            setLateral(null);
            mesa.mostrar("ver.previa");
          }}
          onTelaCheia={(k) => {
            setLateral(null);
            setAberta({ item: detalhe.id, k, lista: [detalhe] });
          }}
          onProcessar={() => setProcessar([detalhe.id])}
          onFechar={() => setMenuAnexo(null)}
        />
      )}
      {menuOcorrencia && <MenuOcorrencia alvo={menuOcorrencia} onMostrar={irOcorrencia} onFechar={() => setMenuOcorrencia(null)} />}
      {processar && <ProcessarLote ids={processar} onClose={() => setProcessar(null)} />}
      {gerenciador && <GerenciadorMarcadores selecionados={[...marcados]} destacado={sel} onClose={() => setGerenciador(false)} />}
      <div className="flex min-w-0 items-center gap-4 border-t border-border bg-surface-2 px-4 py-1 text-xs text-muted">
        <Minimizados estado={mesa} nome={nomeDoPainel} />
        <span className="min-w-0 truncate font-mono" title={status?.path ?? undefined}>
          {status ? [nomeFonteDe(status.fonte_id), status.container, status.path].filter(Boolean).join(" › ") || `item #${status.id}` : "Nenhum item destacado"}
        </span>
        <span className="ml-auto shrink-0 tabular-nums">
          {num(total)} de {num(meta?.total)} itens do caso
        </span>
      </div>
    </div>
  );

  function nomeFonteDe(id: number) {
    const f = fontePorId.get(id);
    return f?.rotulo || `fonte #${id}`;
  }
}

const nada = () => undefined;

function BotaoProtecao({ ativo, onClick, titulo, children }: { ativo: boolean; onClick: () => void; titulo: string; children: React.ReactNode }) {
  return (
    <button
      className={clsx("btn px-2 py-0.5 text-xs", ativo ? "bg-accent-soft text-accent" : "btn-ghost")}
      aria-pressed={ativo}
      onClick={onClick}
      title={titulo}
    >
      {children}
    </button>
  );
}
