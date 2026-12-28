import { useSyncExternalStore } from "react";
import { api } from "@/api/client";
import {
  COLUNAS_GALERIA,
  DISPOSICOES,
  GRANULARIDADES_LT,
  MINUTOS_MOMENTO,
  SERIES_LT,
  type Disposicao,
  type GranularidadeLt,
  type SerieLt,
} from "@/lib/analise";
import type { Preferencias } from "@/api/types";

// Personalização da interface, em camadas (a mais específica vence): padrão do código → padrão da instalação →
// do usuário → do aparelho (PC ou celular). Cada camada guarda só o que difere da anterior, em chaves pontuadas;
// o servidor guarda as camadas do usuário (src/kinsight/preferencias.py) e o navegador mantém uma cópia para
// abrir já com a aparência certa. Chave desconhecida (de versão antiga ou nova) é ignorada.

export const TEMAS = ["escuro", "claro", "sistema", "contraste"] as const;
export const MENUS = ["aberto", "retraido"] as const;
export const DESTAQUES = ["ciano", "azul", "indigo", "violeta", "rosa", "ambar", "verde"] as const;
export const DENSIDADES = ["compacta", "normal", "confortavel"] as const;
export const TEXTOS = [90, 100, 110, 125] as const;
export const CANTOS = ["retos", "suaves", "redondos"] as const;
export const LAYOUTS = ["classico", "abas"] as const;
/** Ordem da lista de Conversas: mais itens (a do servidor), mais recentes ou pelo nome. */
export const ORDENS_CONVERSAS = ["itens", "recentes", "nome"] as const;
/** Modo com que a busca nova começa no Explorador e na Análise, onde o caso tem a busca por significado preparada. */
export const MODOS_BUSCA = ["hibrida", "exata", "semantica"] as const;
/** Coleções do aparelho no topo da lista de Conversas: "auto" recolhe quando o caso tem mais de uma fonte
 * (cada fonte traz as suas, e com muitas a primeira conversa ficava telas abaixo). */
export const COLECOES_CONVERSAS = ["auto", "abertas", "recolhidas"] as const;
/** Central de processamento com várias fontes: um cartão por etapa ou a tabela fontes × etapas. */
export const VISOES_CENTRAL = ["etapa", "fonte"] as const;

export type Tema = (typeof TEMAS)[number];
export type Destaque = (typeof DESTAQUES)[number];
export type Densidade = (typeof DENSIDADES)[number];
export type Cantos = (typeof CANTOS)[number];
export type EstadoMenu = (typeof MENUS)[number];
export type ModoLayout = (typeof LAYOUTS)[number];
export type OrdemConversas = (typeof ORDENS_CONVERSAS)[number];
export type ColecoesConversas = (typeof COLECOES_CONVERSAS)[number];
export type ModoBusca = (typeof MODOS_BUSCA)[number];
export type VisaoCentral = (typeof VISOES_CENTRAL)[number];

const umDe = (opcoes: readonly unknown[]) => (v: unknown) => opcoes.includes(v);
/** Lista de ids de página (sem repetir). */
const listaIds = (v: unknown) =>
  Array.isArray(v) && v.length <= 100 && v.every((x) => typeof x === "string" && /^[a-z0-9-]{1,40}$/.test(x)) && new Set(v).size === v.length;
/** Nomes próprios das páginas, como "id=Nome" (o servidor só guarda listas de valores simples). */
const listaNomes = (v: unknown) => Array.isArray(v) && v.length <= 100 && v.every((x) => typeof x === "string" && /^[a-z0-9-]{1,40}=.{1,40}$/.test(x));
/** Largura de cada bloco do Painel, como "id=N" (N em sextos da grade; lib/painel.ts). */
const listaLarguras = (v: unknown) => Array.isArray(v) && v.length <= 100 && v.every((x) => typeof x === "string" && /^[a-z0-9-]{1,40}=(2|3|4|6)$/.test(x));
/** Largura ajustada de cada coluna da tabela da Análise, como "id=N" em px (pages/analise/larguras.ts). */
const listaPixels = (v: unknown) => Array.isArray(v) && v.length <= 20 && v.every((x) => typeof x === "string" && /^[a-z]{1,20}=\d{2,4}$/.test(x));
/** Filtros salvos, como "caso|Nome|consulta" (caso vazio = vale em todos os casos); ver lib/filtros.ts. */
const listaFiltros = (v: unknown) =>
  Array.isArray(v) && v.length <= 100 && v.every((x) => typeof x === "string" && x.length <= 6000 && /^[a-z0-9_-]{0,80}\|[^|]{1,60}\|[^|]*$/.test(x));

/** Filtros combinados salvos, como "caso|nome|json" (o JSON pode ter "|"); ver lib/combinado.ts. */
const listaCombinados = (v: unknown) =>
  Array.isArray(v) && v.length <= 50 && v.every((x) => typeof x === "string" && x.length <= 6000 && /^[a-z0-9_-]{0,80}\|[^|]{1,60}\|\{/.test(x));

/** Histórico da caixa de busca, como "caso|termo" (do mais antigo ao mais novo); ver lib/historico.ts. */
const listaHistorico = (v: unknown) =>
  Array.isArray(v) && v.length <= 200 && v.every((x) => typeof x === "string" && /^[a-z0-9_-]{0,80}\|[^\n]{1,200}$/.test(x));

/** Arranjo dos painéis da Análise e do Cruzamento entre casos (JSON do dockview em pedaços); ver lib/analise.ts. */
const listaArranjo = (v: unknown) => Array.isArray(v) && v.length <= 20 && v.every((x) => typeof x === "string" && x.length <= 2000);

/** Teclas trocadas, como "id=tecla|outra" (vazio depois do "=" = sem tecla); ver lib/atalhos.ts. */
const listaTeclas = (v: unknown) => Array.isArray(v) && v.length <= 200 && v.every((x) => typeof x === "string" && /^[a-z0-9.-]{1,40}=.{0,80}$/.test(x));

/** Texto livre curto (ex.: nome e cargo de quem assina a certidão). */
const textoCurto = (v: unknown) => typeof v === "string" && v.length <= 200;

/** Valor de cada chave e onde ela é gravada: "usuario" segue o login; "aparelho" vale só no PC ou só no celular. */
const CHAVES = {
  "aparencia.tema": { padrao: "escuro" as Tema, valido: umDe(TEMAS), onde: "usuario" },
  "aparencia.destaque": { padrao: "ciano" as Destaque, valido: umDe(DESTAQUES), onde: "usuario" },
  "aparencia.cantos": { padrao: "suaves" as Cantos, valido: umDe(CANTOS), onde: "usuario" },
  "aparencia.densidade": { padrao: "normal" as Densidade, valido: umDe(DENSIDADES), onde: "aparelho" },
  "aparencia.texto": { padrao: 100 as number, valido: umDe(TEXTOS), onde: "aparelho" },
  // Barra lateral do Clássico no PC: aberta ou recolhida em trilho de ícones (o celular usa a gaveta e ignora).
  "navegacao.menu": { padrao: "aberto" as EstadoMenu, valido: umDe(MENUS), onde: "aparelho" },
  // Seções do menu do Clássico que a pessoa fechou (ids de SECOES, lib/paginas.ts). Por aparelho: o que cabe na
  // tela do computador não é o que cabe na gaveta do celular.
  "navegacao.recolhidas": { padrao: [] as readonly string[], valido: listaIds, onde: "aparelho" },
  "navegacao.layout": { padrao: "classico" as ModoLayout, valido: umDe(LAYOUTS), onde: "aparelho" },
  // Menu (lib/paginas.ts): ordem relativa das páginas, escondidas, favoritas, nomes próprios e página inicial.
  "navegacao.ordem": { padrao: [] as readonly string[], valido: listaIds, onde: "usuario" },
  "navegacao.ocultos": { padrao: [] as readonly string[], valido: listaIds, onde: "usuario" },
  "navegacao.favoritos": { padrao: [] as readonly string[], valido: listaIds, onde: "usuario" },
  "navegacao.nomes": { padrao: [] as readonly string[], valido: listaNomes, onde: "usuario" },
  "navegacao.inicio": { padrao: "painel" as string, valido: (v: unknown) => typeof v === "string" && /^[a-z0-9-]{1,40}$/.test(v), onde: "usuario" },
  // Listas: colunas do Explorador (ordem e escondidas, ids de components/Colunas.tsx), ordenação padrão de cada lista.
  "listas.explorador.colunas": { padrao: [] as readonly string[], valido: listaIds, onde: "usuario" },
  "listas.explorador.ocultas": { padrao: [] as readonly string[], valido: listaIds, onde: "usuario" },
  "listas.explorador.ordenacao": {
    padrao: "ts:asc" as string,
    valido: (v: unknown) => typeof v === "string" && /^(ts|duracao|confianca|ocorrencias|llm):(asc|desc)$/.test(v),
    onde: "usuario",
  },
  "listas.conversas.ordenacao": { padrao: "itens" as OrdemConversas, valido: umDe(ORDENS_CONVERSAS), onde: "usuario" },
  "listas.conversas.colecoes": { padrao: "auto" as ColecoesConversas, valido: umDe(COLECOES_CONVERSAS), onde: "usuario" },
  "listas.busca.modo": { padrao: "hibrida" as ModoBusca, valido: umDe(MODOS_BUSCA), onde: "usuario" },
  "filtros.salvos": { padrao: [] as readonly string[], valido: listaFiltros, onde: "usuario" },
  "busca.historico": { padrao: [] as readonly string[], valido: listaHistorico, onde: "usuario" },
  "filtros.combinados": { padrao: [] as readonly string[], valido: listaCombinados, onde: "usuario" },
  // Painel (lib/painel.ts e pages/painel/): ordem e abas escondidas, a que abre primeiro, e por bloco ordem,
  // escondidos e largura; "Minha aba" junta blocos de abas diferentes, na ordem da lista.
  "painel.abas.ordem": { padrao: [] as readonly string[], valido: listaIds, onde: "usuario" },
  "painel.abas.ocultas": { padrao: [] as readonly string[], valido: listaIds, onde: "usuario" },
  "painel.inicio": { padrao: "visao" as string, valido: (v: unknown) => typeof v === "string" && /^[a-z0-9-]{1,40}$/.test(v), onde: "usuario" },
  "painel.blocos.ordem": { padrao: [] as readonly string[], valido: listaIds, onde: "usuario" },
  "painel.blocos.ocultos": { padrao: [] as readonly string[], valido: listaIds, onde: "usuario" },
  "painel.blocos.larguras": { padrao: [] as readonly string[], valido: listaLarguras, onde: "usuario" },
  "painel.minha.blocos": { padrao: [] as readonly string[], valido: listaIds, onde: "usuario" },
  "painel.minha.nome": {
    padrao: "Minha aba" as string,
    valido: (v: unknown) => typeof v === "string" && v.trim().length > 0 && v.length <= 30 && !/[<>]/.test(v),
    onde: "usuario",
  },
  // Central de processamento: "Por etapa" ou "Por fonte" (só aparece com mais de uma fonte).
  "processamento.visao": { padrao: "etapa" as VisaoCentral, valido: umDe(VISOES_CENTRAL), onde: "aparelho" },
  // Conversas: coluna "Quem fala" (vozes) à esquerda das mensagens, aberta ou fechada.
  "conversas.vozes.painel": { padrao: false as boolean, valido: (v: unknown) => typeof v === "boolean", onde: "aparelho" },
  // Página Análise (lib/analise.ts): disposição padrão e o arranjo dos painéis (vazio = o padrão), por aparelho
  // (só existe no PC).
  "analise.disposicao": { padrao: "horizontal" as Disposicao, valido: umDe(DISPOSICOES), onde: "aparelho" },
  "analise.layout": { padrao: [] as readonly string[], valido: listaArranjo, onde: "aparelho" },
  // Cruzamento entre casos no PC: a mesa com os mesmos painéis móveis da Análise, com arranjo próprio.
  "entre_casos.disposicao": { padrao: "horizontal" as Disposicao, valido: umDe(DISPOSICOES), onde: "aparelho" },
  "entre_casos.layout": { padrao: [] as readonly string[], valido: listaArranjo, onde: "aparelho" },
  // Cruzamento de fontes no PC: a mesma mesa, com o arranjo dela.
  "cruzamento.disposicao": { padrao: "horizontal" as Disposicao, valido: umDe(DISPOSICOES), onde: "aparelho" },
  "cruzamento.layout": { padrao: [] as readonly string[], valido: listaArranjo, onde: "aparelho" },
  // Exportar (Caso portátil e Leitor): a última pasta de destino escolhida na hora de gerar ("" = o padrão do caso).
  "exportar.pasta": { padrao: "" as string, valido: (v: unknown) => typeof v === "string" && v.length <= 1000, onde: "aparelho" },
  // Cabeçalho (barra de filtros + barra da Análise) recolhido numa linha fina, para dar espaço às regiões.
  "analise.cabecalho.recolhido": { padrao: false as boolean, valido: (v: unknown) => typeof v === "boolean", onde: "aparelho" },
  "analise.tabela.larguras": { padrao: [] as readonly string[], valido: listaPixels, onde: "aparelho" },
  // Galeria: colunas da grade; desfoque e cinza das imagens (proteção do analista, valem na página toda).
  "analise.galeria.colunas": {
    padrao: 6 as number,
    valido: (v: unknown) => Number.isInteger(v) && (v as number) >= COLUNAS_GALERIA[0] && (v as number) <= COLUNAS_GALERIA[1],
    onde: "aparelho",
  },
  // Árvore de pastas (aba Fontes): clicar numa pasta leva também o que está abaixo dela.
  "analise.pastas.subpastas": { padrao: true as boolean, valido: (v: unknown) => typeof v === "boolean", onde: "aparelho" },
  "analise.desfoque": { padrao: false as boolean, valido: (v: unknown) => typeof v === "boolean", onde: "aparelho" },
  "analise.cinza": { padrao: false as boolean, valido: (v: unknown) => typeof v === "boolean", onde: "aparelho" },
  // Painel de Informações na mídia aberta em tela cheia: fica como o analista deixou.
  "analise.midia.info": { padrao: false as boolean, valido: (v: unknown) => typeof v === "boolean", onde: "aparelho" },
  // Relacionamento "No mesmo momento": minutos para cada lado e se entram os itens de horário aproximado.
  "analise.momento.minutos": { padrao: 15 as number, valido: umDe(MINUTOS_MOMENTO), onde: "usuario" },
  "analise.momento.aproximados": { padrao: false as boolean, valido: (v: unknown) => typeof v === "boolean", onde: "usuario" },
  // Linha do tempo: granularidade das barras e cores por tipo de item ou por fonte.
  "analise.linha.granularidade": { padrao: "auto" as GranularidadeLt, valido: umDe(GRANULARIDADES_LT), onde: "aparelho" },
  "analise.linha.serie": { padrao: "tipo" as SerieLt, valido: umDe(SERIES_LT), onde: "aparelho" },
  // Certidão de recebimento do Google (components/CertidaoGoogle.tsx): quem certifica, lembrado para a próxima.
  "certidao.nome": { padrao: "" as string, valido: textoCurto, onde: "usuario" },
  "certidao.cargo": { padrao: "" as string, valido: textoCurto, onde: "usuario" },
  "certidao.matricula": { padrao: "" as string, valido: textoCurto, onde: "usuario" },
  "certidao.lotacao": { padrao: "" as string, valido: textoCurto, onde: "usuario" },
  "certidao.cidade": { padrao: "" as string, valido: textoCurto, onde: "usuario" },
  // Atalhos de teclado (lib/atalhos.ts): só as teclas trocadas, e se valem os de uma tecla só (j, v, g e…).
  "atalhos.teclas": { padrao: [] as readonly string[], valido: listaTeclas, onde: "usuario" },
  "atalhos.simples": { padrao: true as boolean, valido: (v: unknown) => typeof v === "boolean", onde: "usuario" },
} as const;

export type Chave = keyof typeof CHAVES;
export type Valores = { [K in Chave]: (typeof CHAVES)[K]["padrao"] };
type Camada = Record<string, unknown>;
export type Aparelho = "pc" | "celular";
type Camadas = { instalacao: Camada; travas: string[]; usuario: Camada; pc: Camada; celular: Camada };

export const CHAVES_APARENCIA = Object.keys(CHAVES).filter((k) => k.startsWith("aparencia.")) as Chave[];
/** Como a barra está no momento (layout, trilho, seções fechadas) não é escolha sobre o menu: "Menu padrão" não mexe. */
const ESTADO_DA_BARRA = ["navegacao.layout", "navegacao.menu", "navegacao.recolhidas"];
export const CHAVES_MENU = Object.keys(CHAVES).filter((k) => k.startsWith("navegacao.") && !ESTADO_DA_BARRA.includes(k)) as Chave[];
export const CHAVES_LISTAS = Object.keys(CHAVES).filter((k) => k.startsWith("listas.")) as Chave[];
export const CHAVES_PAINEL = Object.keys(CHAVES).filter((k) => k.startsWith("painel.")) as Chave[];
/** Chaves que o Organizar do Painel muda (as das abas ficam no editor de abas). */
export const CHAVES_BLOCOS = CHAVES_PAINEL.filter((k) => k.startsWith("painel.blocos.") || k === "painel.minha.blocos");
export const CHAVES_ABAS_PAINEL = CHAVES_PAINEL.filter((k) => !CHAVES_BLOCOS.includes(k));
export const CHAVES_ATALHOS = Object.keys(CHAVES).filter((k) => k.startsWith("atalhos.")) as Chave[];
export const CHAVES_NAVEGACAO = Object.keys(CHAVES).filter((k) => k.startsWith("navegacao.")) as Chave[];
export const padraoDoCodigo = <K extends Chave>(k: K) => CHAVES[k].padrao as Valores[K];
export const ondeGrava = (k: Chave) => CHAVES[k].onde;

/** Celular: mesma largura das regras de index.css. Decidido ao abrir, para virar a tela não trocar de camada. */
export const APARELHO: Aparelho = typeof window !== "undefined" && window.matchMedia?.("(max-width: 900px)").matches ? "celular" : "pc";

const CACHE = "kinsight-preferencias";
const VAZIAS: Camadas = { instalacao: {}, travas: [], usuario: {}, pc: {}, celular: {} };

function lerCache(): Camadas {
  try {
    const c = JSON.parse(localStorage.getItem(CACHE) ?? "null");
    if (c && typeof c === "object") return { ...VAZIAS, ...c };
  } catch {
    /* armazenamento indisponível ou corrompido */
  }
  return { ...VAZIAS };
}

// Antes do primeiro calcular() (que roda ao carregar o módulo, com a cópia local).
const valido = (k: Chave, v: unknown) => CHAVES[k].valido(v);
/** Listas comparam pelo conteúdo (gravar a mesma ordem do padrão não deixa diferença guardada). */
const igual = (a: unknown, b: unknown) => a === b || JSON.stringify(a) === JSON.stringify(b);

let camadas = lerCache();
let valores = calcular(camadas);
const ouvintes = new Set<() => void>();

function calcular(c: Camadas): Valores {
  const r = {} as Record<Chave, unknown>;
  for (const k of Object.keys(CHAVES) as Chave[]) {
    let v: unknown = CHAVES[k].padrao;
    const ordem = c.travas.includes(k) ? [c.instalacao] : [c.instalacao, c.usuario, c[APARELHO]];
    for (const cam of ordem) if (k in cam && valido(k, cam[k])) v = cam[k];
    r[k] = v;
  }
  return r as Valores;
}

const escuroNoSistema = () => window.matchMedia?.("(prefers-color-scheme: dark)").matches ?? true;

/** Aparência no <html>: classes do tema, destaque e as variáveis que index.css usa (texto, densidade, cantos). */
function aplicar(v: Valores) {
  const html = document.documentElement;
  const tema = v["aparencia.tema"];
  // "sistema" segue o aparelho (prefers-color-scheme) e reaplica quando ele troca (ouvinte logo abaixo).
  const claro = tema === "claro" || (tema === "sistema" && !escuroNoSistema());
  html.classList.toggle("light", claro);
  html.classList.toggle("dark", !claro);
  html.classList.toggle("contraste", tema === "contraste");
  html.dataset.destaque = v["aparencia.destaque"];
  html.style.setProperty("--k-texto", String(v["aparencia.texto"] / 100));
  html.style.setProperty("--k-dens", { compacta: "0.85", normal: "1", confortavel: "1.15" }[v["aparencia.densidade"]]);
  html.style.setProperty("--k-raio", { retos: "0.25", suaves: "1", redondos: "1.6" }[v["aparencia.cantos"]]);
  // Barra do sistema no app instalado (e no Chrome do Android) com a cor do tema.
  const cor = getComputedStyle(html).getPropertyValue("--surface").trim();
  if (cor) document.querySelector('meta[name="theme-color"]')?.setAttribute("content", cor);
}

// Tema "sistema": o aparelho trocou claro/escuro, reaplica (e avisa os gráficos).
try {
  window.matchMedia?.("(prefers-color-scheme: dark)").addEventListener("change", () => {
    if (valores["aparencia.tema"] !== "sistema") return;
    aplicar(valores);
    window.dispatchEvent(new Event("kinsight-tema"));
  });
} catch {
  /* sem matchMedia (testes): o tema "sistema" vale como escuro */
}

function publicar() {
  const antes = valores;
  valores = calcular(camadas);
  aplicar(valores);
  try {
    localStorage.setItem(CACHE, JSON.stringify(camadas));
  } catch {
    /* sem cópia local: vale o que vier do servidor */
  }
  ouvintes.forEach((f) => f());
  // Gráficos (ECharts, Cytoscape, onda do áudio) leem as cores do CSS: avisa para redesenharem.
  if (CHAVES_APARENCIA.some((k) => antes[k] !== valores[k])) window.dispatchEvent(new Event("kinsight-tema"));
}

aplicar(valores);

// Gravação no servidor: uma camada inteira por vez, depois de uma pausa (arrastar um controle não vira 20 PUTs).
type Escopo = "usuario" | Aparelho;
const pendentes = new Set<Escopo>();
let timer: ReturnType<typeof setTimeout> | undefined;
let estado: "salvo" | "salvando" | "erro" = "salvo";

function agendar(e: Escopo) {
  pendentes.add(e);
  estado = "salvando";
  ouvintes.forEach((f) => f());
  clearTimeout(timer);
  timer = setTimeout(enviar, 500);
}

async function enviar() {
  const lista = [...pendentes];
  pendentes.clear();
  try {
    await Promise.all(lista.map((e) => api.put(`/preferencias/${e}`, { dados: camadas[e] })));
    estado = pendentes.size ? "salvando" : "salvo";
  } catch {
    lista.forEach((e) => pendentes.add(e));
    estado = "erro";
  }
  ouvintes.forEach((f) => f());
}

/** Valor sem a camada do escopo (o que valeria se a pessoa não tivesse mudado nada ali). */
function base(k: Chave, e: Escopo): unknown {
  let v: unknown = CHAVES[k].padrao;
  const ordem = e === "usuario" ? [camadas.instalacao] : [camadas.instalacao, camadas.usuario];
  for (const cam of ordem) if (k in cam && valido(k, cam[k])) v = cam[k];
  return v;
}

export function definir<K extends Chave>(k: K, v: Valores[K]) {
  if (camadas.travas.includes(k) || !valido(k, v)) return;
  const e: Escopo = CHAVES[k].onde === "usuario" ? "usuario" : APARELHO;
  const cam = { ...camadas[e] };
  if (igual(v, base(k, e))) delete cam[k];
  else cam[k] = v;
  camadas = { ...camadas, [e]: cam };
  publicar();
  agendar(e);
}

/** Volta as chaves ao padrão (da instalação, ou do código), nas camadas do usuário e deste aparelho. */
export function voltarPadrao(chaves: Chave[] = Object.keys(CHAVES) as Chave[]) {
  const mudou = new Set<Escopo>();
  const nova = { ...camadas };
  for (const e of ["usuario", APARELHO] as Escopo[]) {
    const cam = { ...nova[e] };
    for (const k of chaves)
      if (k in cam) {
        delete cam[k];
        mudou.add(e);
      }
    nova[e] = cam;
  }
  camadas = nova;
  publicar();
  mudou.forEach(agendar);
}

export const travada = (k: Chave) => camadas.travas.includes(k);
export const algumaTravada = (chaves: Chave[]) => chaves.some(travada);
/** Chaves que a pessoa mudou (nas camadas dela), para o "Voltar ao padrão" saber se há o que voltar. */
export const mudadas = () => (Object.keys(CHAVES) as Chave[]).filter((k) => k in camadas.usuario || k in camadas[APARELHO]);

// Escolhas guardadas só no navegador antes da personalização no servidor; levadas uma vez para as camadas.
const ANTIGAS = { tema: "kinsight-tema", layout: "kinsight-layout" };

function migrarAntigas() {
  let tema: string | null = null;
  let layout: string | null = null;
  try {
    tema = localStorage.getItem(ANTIGAS.tema);
    layout = localStorage.getItem(ANTIGAS.layout);
  } catch {
    return;
  }
  if (tema === "light" && !("aparencia.tema" in camadas.usuario)) definir("aparencia.tema", "claro");
  if (layout === "abas" && !("navegacao.layout" in camadas[APARELHO])) definir("navegacao.layout", "abas");
  try {
    localStorage.removeItem(ANTIGAS.tema);
    localStorage.removeItem(ANTIGAS.layout);
  } catch {
    /* fica para a próxima */
  }
}

/** Busca as camadas do usuário que entrou (chamado no login e ao abrir já logado). */
export async function carregarPreferencias() {
  try {
    const p = await api.get<Preferencias>("/preferencias");
    camadas = { instalacao: p.instalacao, travas: p.travas, usuario: p.usuario, pc: p.pc, celular: p.celular };
    publicar();
    migrarAntigas();
  } catch {
    /* fica com a cópia local */
  }
}

// ─── Padrão da equipe (Admin › Personalização) e arquivo de preferências ─────────

/** Só as chaves conhecidas e com valor válido (arquivo importado, camada de outra versão). */
export function filtrarValidas(dados: unknown): Partial<Record<Chave, unknown>> {
  const r: Partial<Record<Chave, unknown>> = {};
  if (!dados || typeof dados !== "object" || Array.isArray(dados)) return r;
  for (const [k, v] of Object.entries(dados)) if (k in CHAVES && valido(k as Chave, v)) r[k as Chave] = v;
  return r;
}

/** O que esta pessoa vê agora e difere do padrão do código (nas chaves de aparelho, o deste aparelho). */
export function valoresProprios(chaves: Chave[] = Object.keys(CHAVES) as Chave[]): Partial<Record<Chave, unknown>> {
  const r: Partial<Record<Chave, unknown>> = {};
  for (const k of chaves) if (!igual(valores[k], CHAVES[k].padrao)) r[k] = valores[k];
  return r;
}

const ARQUIVO = "kinsight-preferencias";

export function arquivoPreferencias(dados: Partial<Record<Chave, unknown>>): Blob {
  return new Blob([JSON.stringify({ tipo: ARQUIVO, versao: 1, dados }, null, 2)], { type: "application/json" });
}

/** Lê um arquivo salvo por arquivoPreferencias(); chaves desconhecidas ou inválidas ficam de fora. */
export function lerArquivoPreferencias(texto: string): Partial<Record<Chave, unknown>> {
  let j: unknown;
  try {
    j = JSON.parse(texto);
  } catch {
    throw new Error("O arquivo não é um JSON válido.");
  }
  const o = j as { tipo?: unknown; dados?: unknown };
  if (!o || o.tipo !== ARQUIVO) throw new Error("O arquivo não é de preferências do kinsight.");
  const dados = filtrarValidas(o.dados);
  if (!Object.keys(dados).length) throw new Error("O arquivo não tem preferências que esta versão reconheça.");
  return dados;
}

/** Aplica preferências importadas nas camadas desta pessoa (as travadas pelo admin ficam de fora). */
export function importarPreferencias(dados: Partial<Record<Chave, unknown>>): number {
  let n = 0;
  for (const [k, v] of Object.entries(dados) as [Chave, never][])
    if (!travada(k)) {
      definir(k, v);
      n++;
    }
  return n;
}

/** Grava o padrão da equipe e as travas (só admin); vale na hora para quem está aqui e ao abrir para os demais. */
export async function gravarInstalacao(instalacao: Camada, travas: string[]) {
  const r = await api.put<{ instalacao: Camada; travas: string[] }>("/admin/preferencias", { dados: instalacao, travas });
  camadas = { ...camadas, instalacao: r.instalacao, travas: r.travas };
  publicar();
}

/** Tira as chaves das camadas de todos os usuários (o próprio admin incluído). Devolve quantos tinham alguma. */
export async function zerarUsuarios(chaves: Chave[]): Promise<number> {
  const r = await api.post<{ usuarios: number }>("/admin/preferencias/zerar", { chaves });
  await carregarPreferencias();
  return r.usuarios;
}

const assinar = (f: () => void) => {
  ouvintes.add(f);
  return () => ouvintes.delete(f);
};

/** Valores atuais fora de componente (o despachante de atalhos lê a cada tecla). */
export const lerPreferencias = (): Valores => valores;

export function usePreferencias(): Valores {
  return useSyncExternalStore(assinar, () => valores);
}

export function usePreferencia<K extends Chave>(k: K): [Valores[K], (v: Valores[K]) => void] {
  const v = useSyncExternalStore(assinar, () => valores[k]);
  return [v, (n: Valores[K]) => definir(k, n)];
}

/** Padrão da instalação e travas (Admin › Personalização). */
export function useInstalacao(): { instalacao: Camada; travas: string[] } {
  return useSyncExternalStore(assinar, () => camadas);
}

export function useEstadoGravacao() {
  return useSyncExternalStore(assinar, () => estado);
}
