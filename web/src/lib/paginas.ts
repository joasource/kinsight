import {
  ArrowLeftRight,
  AudioLines,
  BookOpen,
  Briefcase,
  Cog,
  Contact,
  Copy,
  Package,
  Database,
  FileCode2,
  FileText,
  Fingerprint,
  Gauge,
  LayoutDashboard,
  PanelsTopLeft,
  ListChecks,
  Mail,
  CalendarDays,
  FolderTree,
  Images,
  Activity,
  Smartphone,
  MessagesSquare,
  Mic,
  Network,
  ScanFace,
  Settings2,
  StickyNote,
  ShieldCheck,
  Sparkles,
  Star,
  Target,
  Users,
  Waypoints,
} from "lucide-react";
import { useAuth } from "@/lib/auth";
import { usePreferencias, type ModoLayout, type Valores } from "@/lib/preferencias";

// Registro único das páginas do menu, para os dois layouts: no Clássico elas ficam em seções da barra lateral;
// no Abas, em grupos no topo. A personalização (lib/preferencias.ts, chaves navegacao.*) muda ordem, visibilidade,
// favoritos, nomes e a página inicial; não dá acesso a nada (Administração continua só para admin) e a página
// escondida segue abrindo pelo endereço ou por links de outras páginas.

export type Icone = typeof Cog;
export type Pagina = {
  id: string;
  to: string;
  rotulo: string;
  /** Rótulo nas sub-abas do layout em abas, quando o do Clássico é longo demais ali. */
  curto?: string;
  icone: Icone;
  secao: "inicio" | "leitura" | "acervos" | "ia" | "pessoas" | "vinculos" | "entregas" | "caso" | "admin" | null;
  grupo: GrupoId;
  admin?: boolean;
  externo?: boolean;
  dica?: string;
};
export type GrupoId = "painel" | "conversas" | "acervos" | "pessoas" | "ia" | "rede" | "caso";

/** Na ordem padrão do Clássico (seção por seção). */
export const PAGINAS: Pagina[] = [
  { id: "painel", to: "/", rotulo: "Painel", icone: LayoutDashboard, secao: "inicio", grupo: "painel" },
  {
    id: "analise",
    to: "/analise",
    rotulo: "Análise",
    icone: PanelsTopLeft,
    secao: "leitura",
    grupo: "conversas",
    dica: "Mesa de trabalho no estilo do IPED: filtros com contagem, tabela, visualizador e relacionamentos lado a lado (computador)",
  },
  {
    id: "leitor",
    to: "leitor",
    rotulo: "Leitor",
    icone: BookOpen,
    secao: "leitura",
    grupo: "conversas",
    externo: true,
    dica: "Leitor de conversas: visual de aplicativo de mensagens com as observações da análise (abre em outra aba)",
  },
  {
    id: "conversas",
    to: "/conversas",
    rotulo: "Conversas",
    icone: MessagesSquare,
    secao: "leitura",
    grupo: "conversas",
    dica: "As mensagens conversa por conversa, na ordem em que aconteceram, como num aplicativo de mensagens",
  },
  {
    id: "explorar",
    to: "/explorar",
    rotulo: "Explorador",
    icone: AudioLines,
    secao: "leitura",
    grupo: "conversas",
    dica: "Lista de todos os itens do caso, com busca, filtros combináveis, revisão e exportação em CSV e Excel",
  },
  {
    id: "emails",
    to: "/emails",
    rotulo: "E-mails",
    icone: Mail,
    secao: "acervos",
    grupo: "acervos",
    dica: "Leitor de e-mails: caixas, fios e anexos, com os marcadores do caso",
  },
  {
    id: "fotos",
    to: "/fotos",
    rotulo: "Fotos",
    icone: Images,
    secao: "acervos",
    grupo: "acervos",
    dica: "Fotos e vídeos do iCloud e do Google Fotos: galeria por mês, com visualizador e os marcadores do caso",
  },
  {
    id: "arquivos",
    to: "/arquivos",
    rotulo: "Arquivos",
    icone: FolderTree,
    secao: "acervos",
    grupo: "acervos",
    dica: "Drive do Google, iCloud Drive, Documents do backup e arquivos do aparelho: pastas e arquivos, com os marcadores do caso",
  },
  {
    id: "notas",
    to: "/notas",
    rotulo: "Notas",
    icone: StickyNote,
    secao: "acervos",
    grupo: "acervos",
    dica: "Notas do iCloud: lista e nota inteira, com anexos e os marcadores do caso",
  },
  {
    id: "calendario",
    to: "/calendario",
    rotulo: "Calendário",
    icone: CalendarDays,
    secao: "acervos",
    grupo: "acervos",
    dica: "Eventos do iCloud e do Google: agenda por dia ou mês, com os marcadores do caso",
  },
  {
    id: "atividade",
    to: "/atividade",
    rotulo: "Atividade",
    icone: Activity,
    secao: "acervos",
    grupo: "acervos",
    dica: "Minha Atividade do Google: linha do tempo por dia, com filtro por produto e os marcadores do caso",
  },
  {
    id: "atividade-aparelho",
    to: "/atividade-aparelho",
    rotulo: "Atividade do aparelho",
    curto: "Aparelho",
    icone: Smartphone,
    secao: "acervos",
    grupo: "acervos",
    dica: "O que o próprio aparelho registrou: ligar e desligar, uso de apps, notificações, Bluetooth e tráfego de rede, com lacunas",
  },
  { id: "triagem", to: "/triagem", rotulo: "Triagem por IA", curto: "Triagem", icone: Sparkles, secao: "ia", grupo: "ia" },
  { id: "sintese", to: "/sintese", rotulo: "Síntese", icone: FileText, secao: "ia", grupo: "ia" },
  {
    id: "calibracao",
    to: "/calibracao",
    rotulo: "Calibração da IA",
    curto: "Calibração",
    icone: Target,
    secao: "ia",
    grupo: "ia",
    dica: "Medir onde a IA erra neste caso e ensinar a ela os termos do caso, com experimento antes de aplicar",
  },
  {
    id: "pessoas",
    to: "/pessoas",
    rotulo: "Pessoas",
    icone: Contact,
    secao: "pessoas",
    grupo: "pessoas",
    dica: "Quem é quem: titulares, alvos do briefing e nomes citados, com sugestões da IA para revisão",
  },
  {
    id: "participantes",
    to: "/participantes",
    rotulo: "Participantes",
    icone: Users,
    secao: "pessoas",
    grupo: "pessoas",
    dica: "Números de telefone das conversas (donos dos backups, em comum e contatos), com rótulo e PIX",
  },
  { id: "vozes", to: "/vozes", rotulo: "Vozes", icone: Mic, secao: "pessoas", grupo: "pessoas" },
  { id: "rostos", to: "/rostos", rotulo: "Rostos", icone: ScanFace, secao: "pessoas", grupo: "pessoas" },
  { id: "rede", to: "/rede", rotulo: "Rede", curto: "Rede de vínculos", icone: Network, secao: "vinculos", grupo: "rede" },
  { id: "cruzamento", to: "/cruzamento", rotulo: "Cruzamento de fontes", icone: ArrowLeftRight, secao: "vinculos", grupo: "rede" },
  {
    id: "entre-casos",
    to: "/entre-casos",
    rotulo: "Cruzamento entre casos",
    curto: "Entre casos",
    icone: Waypoints,
    secao: "vinculos",
    grupo: "rede",
    dica: "O que os seus casos têm em comum: números, CPF, grupos, arquivos… com as provas de cada um",
  },
  {
    id: "identificadores",
    to: "/identificadores",
    rotulo: "Identificadores citados",
    curto: "Identificadores",
    icone: Fingerprint,
    secao: "vinculos",
    grupo: "rede",
    dica: "Telefones, CPF/CNPJ, chaves PIX, placas, e-mails e links citados nas mensagens, áudios e mídias, e onde mais aparecem no caso",
  },
  {
    id: "espelhos",
    to: "/espelhos",
    rotulo: "Conteúdo repetido",
    icone: Copy,
    secao: "vinculos",
    grupo: "rede",
    dica: "O mesmo arquivo (SHA-256 igual) em mais de um lugar: por onde passou e a quem chegou",
  },
  {
    id: "portatil",
    to: "/portatil",
    rotulo: "Caso portátil",
    icone: Package,
    secao: "entregas",
    grupo: "caso",
    dica: "O caso numa pasta que abre em qualquer navegador, sem servidor e sem o kinsight (prévia, recorte e download)",
  },
  {
    id: "pacote-ia",
    to: "/pacote-ia",
    rotulo: "Pacote para IA",
    icone: FileCode2,
    secao: "entregas",
    grupo: "caso",
    dica: "Textos, transcrições e texto de imagens do caso em markdown, para outra IA generativa ler (escolha o que entra)",
  },
  { id: "fontes", to: "/fontes", rotulo: "Fontes de dados", icone: Database, secao: "caso", grupo: "caso" },
  { id: "processamento", to: "/processamento", rotulo: "Central de processamento", icone: Cog, secao: "caso", grupo: "caso" },
  { id: "tarefas", to: "/tarefas", rotulo: "Tarefas", icone: ListChecks, secao: "caso", grupo: "caso" },
  { id: "caso", to: "/caso", rotulo: "Configurações do caso", curto: "Configurações", icone: Settings2, secao: "caso", grupo: "caso" },
  // No Clássico, Casos fica no seletor de caso ("Gerenciar casos…").
  { id: "casos", to: "/casos", rotulo: "Casos", icone: Briefcase, secao: null, grupo: "caso" },
  {
    id: "consumo",
    to: "/consumo-ia",
    rotulo: "Consumo de IA",
    curto: "Consumo",
    icone: Gauge,
    secao: "admin",
    grupo: "ia",
    admin: true,
    dica: "Tokens, custo e chamadas ao modelo por provedor (Ollama, compatível com a OpenAI, Azure), finalidade e tarefa",
  },
  { id: "admin", to: "/admin", rotulo: "Administração", icone: ShieldCheck, secao: "admin", grupo: "caso", admin: true },
];

// Seções pelo que o analista está fazendo (ler, consultar um acervo, revisar a IA…): numa lista única eram telas de
// links sem hierarquia. A primeira não tem título: é o ponto de partida.
export const SECOES: { id: NonNullable<Pagina["secao"]>; rotulo: string }[] = [
  { id: "inicio", rotulo: "" },
  { id: "leitura", rotulo: "Leitura" },
  { id: "acervos", rotulo: "Acervos" },
  { id: "ia", rotulo: "Análise por IA" },
  { id: "pessoas", rotulo: "Quem é quem" },
  { id: "vinculos", rotulo: "Vínculos" },
  { id: "entregas", rotulo: "Entregas" },
  { id: "caso", rotulo: "Preparação do caso" },
  { id: "admin", rotulo: "Administração" },
];

// Acervos é grupo próprio porque, dentro de Conversas, a fila de sub-abas passava da largura da tela e as últimas sumiam.
export const GRUPOS: { id: GrupoId; rotulo: string; icone: Icone }[] = [
  { id: "painel", rotulo: "Painel", icone: LayoutDashboard },
  { id: "conversas", rotulo: "Conversas", icone: MessagesSquare },
  { id: "acervos", rotulo: "Acervos", icone: FolderTree },
  { id: "pessoas", rotulo: "Pessoas", icone: Users },
  { id: "ia", rotulo: "Análise IA", icone: Sparkles },
  { id: "rede", rotulo: "Rede", icone: Network },
  { id: "caso", rotulo: "Caso", icone: Settings2 },
];

/** Ordem padrão dentro de cada grupo do layout em abas (difere da do Clássico). */
const ORDEM_ABAS = [
  "painel",
  "conversas",
  "leitor",
  "explorar",
  "analise",
  "emails",
  "arquivos",
  "notas",
  "calendario",
  "fotos",
  "atividade",
  "atividade-aparelho",
  "pessoas",
  "participantes",
  "vozes",
  "rostos",
  "triagem",
  "sintese",
  "calibracao",
  "consumo",
  "rede",
  "cruzamento",
  "entre-casos",
  "identificadores",
  "espelhos",
  "fontes",
  "processamento",
  "tarefas",
  "portatil",
  "pacote-ia",
  "caso",
  "casos",
  "admin",
];

export const ICONE_FAVORITOS = Star;
export const porId = (id: string) => PAGINAS.find((p) => p.id === id);

/** A página pela rota aberta (/conversas/12 e /tarefas/3 são de Conversas e Tarefas). */
export const daPagina = (pathname: string, to: string) => (to === "/" ? pathname === "/" : pathname === to || pathname.startsWith(`${to}/`));
export const paginaDaRota = (pathname: string) => PAGINAS.find((p) => !p.externo && daPagina(pathname, p.to));

export type Menu = {
  /** Páginas que a pessoa pode ver (admin só para admin), com o nome próprio aplicado e na ordem dela. */
  todas: (Pagina & { nome: string; oculta: boolean; favorita: boolean })[];
  favoritas: Pagina[];
  ocultas: Set<string>;
  nome: (p: Pagina) => string;
  inicio: Pagina;
};

/** Monta o menu a partir das preferências. ``layout`` escolhe a ordem padrão (Clássico ou Abas). */
export function montarMenu(v: Valores, layout: ModoLayout, admin: boolean): Menu {
  const padrao = layout === "abas" ? ORDEM_ABAS : PAGINAS.map((p) => p.id);
  const ordem = v["navegacao.ordem"];
  // Ordem relativa da pessoa; página que ela nunca ordenou (ou nova numa versão) vai para o fim do seu grupo.
  const pos = (id: string) => (ordem.includes(id) ? ordem.indexOf(id) : 1000 + padrao.indexOf(id));
  const nomes = new Map(v["navegacao.nomes"].map((x) => [x.slice(0, x.indexOf("=")), x.slice(x.indexOf("=") + 1).trim()]));
  const ocultas = new Set(v["navegacao.ocultos"]);
  const nome = (p: Pagina) => nomes.get(p.id) || (layout === "abas" && p.curto) || p.rotulo;
  const permitidas = PAGINAS.filter((p) => !p.admin || admin);
  const todas = [...permitidas]
    .sort((a, b) => pos(a.id) - pos(b.id))
    .map((p) => ({ ...p, nome: nome(p), oculta: ocultas.has(p.id), favorita: v["navegacao.favoritos"].includes(p.id) }));
  const favoritas = v["navegacao.favoritos"].map(porId).filter((p): p is Pagina => !!p && (!p.admin || admin) && !ocultas.has(p.id));
  const inicio = permitidas.find((p) => p.id === v["navegacao.inicio"] && !p.externo) ?? PAGINAS[0];
  return { todas, favoritas, ocultas, nome, inicio };
}

export function useMenu(layout: ModoLayout): Menu {
  const v = usePreferencias();
  const { admin } = useAuth();
  return montarMenu(v, layout, admin);
}
