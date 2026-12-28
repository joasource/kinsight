import type { StatusTranscricao, TipoConversa } from "@/api/types";

const nf = new Intl.NumberFormat("pt-BR");
export const num = (n: number | null | undefined) => (n == null ? "—" : nf.format(n));
/** Corta o texto no meio ("PROTOCOLO 12…5678"): o começo e o fim de protocolos e nomes de arquivo é o que os
 * distingue, e o CSS só corta no fim. */
export function cortarNoMeio(s: string, max = 32): string {
  if (s.length <= max) return s;
  const fim = Math.floor((max - 1) / 2);
  return `${s.slice(0, max - 1 - fim)}…${s.slice(s.length - fim)}`;
}
export const pct = (a: number, b: number) => (b ? `${((a / b) * 100).toFixed(1).replace(".", ",")}%` : "—");

export function dur(seg: number | null | undefined): string {
  if (seg == null) return "—";
  const s = Math.round(seg);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  return h ? `${h}h${String(m).padStart(2, "0")}` : `${m}:${String(r).padStart(2, "0")}`;
}

export function horas(seg: number | null | undefined): string {
  if (!seg) return "0 h";
  const h = seg / 3600;
  return h >= 10 ? `${num(Math.round(h))} h` : `${h.toFixed(1).replace(".", ",")} h`;
}

// Fuso de exibição dos instantes gravados em UTC: o do caso selecionado (Configurar caso) e o da
// instalação (Administração), para o que não pertence a um caso. Definidos pelos provedores do app.
export const FUSO_PADRAO = "America/Sao_Paulo";
let fusoDoCaso: string | null = null;
let fusoDaInstalacao = FUSO_PADRAO;
export const setFusoCaso = (tz: string | null | undefined) => void (fusoDoCaso = tz || null);
export const setFusoInstalacao = (tz: string | null | undefined) => void (fusoDaInstalacao = tz || FUSO_PADRAO);
/** Fuso do caso selecionado (o da instalação se nenhum estiver selecionado). */
export const fusoCaso = () => fusoDoCaso ?? fusoDaInstalacao;
export const fusoInstalacao = () => fusoDaInstalacao;

/** Instante gravado em UTC ("2026-10-03T12:33:01Z": operações, decisões, buscas) — vai para o fuso de exibição. */
const emUtc = (ts: string) => /T\d\d:\d\d(:\d\d(\.\d+)?)?(Z|[+-]\d\d:?\d\d)$/.test(ts);

const _fmt = new Map<string, Intl.DateTimeFormat>();
function partes(x: Date, tz: string): Record<string, string> {
  let f = _fmt.get(tz);
  if (!f) {
    const op = (timeZone: string) =>
      new Intl.DateTimeFormat("en-CA", {
        timeZone,
        hourCycle: "h23",
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
      });
    try {
      f = op(tz);
    } catch {
      f = op("UTC"); // fuso desconhecido pelo navegador: mostra o instante como gravado
    }
    _fmt.set(tz, f);
  }
  return Object.fromEntries(f.formatToParts(x).map((p) => [p.type, p.value]));
}

/** Instante em UTC → "AAAA-MM-DD HH:MM:SS" no fuso ``tz`` (padrão: o do caso). */
export function noFuso(ts: string, tz = fusoCaso()): string {
  const p = partes(new Date(ts), tz);
  return `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute}:${p.second}`;
}

/** "2024-03-19 17:56:36" → "19/03/2024 17:56"; instantes em UTC vão para o fuso ``tz`` (padrão: o do caso). */
export function dataHora(ts: string | null | undefined, segundos = false, tz?: string): string {
  if (!ts) return "sem data";
  if (emUtc(ts)) ts = noFuso(ts, tz);
  const [d, t = ""] = ts.split(" ");
  const [y, m, dd] = d.split("-");
  return `${dd}/${m}/${y}${t ? " " + t.slice(0, segundos ? 8 : 5) : ""}`;
}

export function data(ts: string | null | undefined, tz?: string): string {
  if (!ts) return "—";
  if (emUtc(ts)) return dataHora(ts, false, tz).slice(0, 10);
  const [y, m, d] = ts.slice(0, 10).split("-");
  return `${d}/${m}/${y}`;
}

const MESES_CURTOS = ["jan.", "fev.", "mar.", "abr.", "mai.", "jun.", "jul.", "ago.", "set.", "out.", "nov.", "dez."];

/** Data de lista de e-mail: hora se for hoje, "5 de dez." no ano corrente, "05/12/2025" nos anteriores (fuso do caso). */
export function dataCurta(ts: string | null | undefined, agora: Date = new Date()): string {
  if (!ts) return "—";
  if (!emUtc(ts)) return data(ts);
  const [d, t] = noFuso(ts).split(" ");
  const [hd] = noFuso(agora.toISOString()).split(" ");
  if (d === hd) return t.slice(0, 5);
  const [y, m, dd] = d.split("-").map(Number);
  if (y === Number(hd.slice(0, 4))) return `${dd} de ${MESES_CURTOS[m - 1]}`;
  return `${String(dd).padStart(2, "0")}/${String(m).padStart(2, "0")}/${y}`;
}

/** Dica com o valor original de um instante em UTC (prova): "2026-10-03T12:33:01Z (UTC)". */
export const dicaUtc = (ts: string | null | undefined) => (ts ? `${ts} (UTC)` : undefined);

export function hora(ts: string | null | undefined): string {
  return ts ? ts.slice(11, 16) : "--:--";
}

const DIAS = ["domingo", "segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado"];
export const DIAS_CURTOS = ["Dom", "Seg", "Ter", "Qua", "Qui", "Sex", "Sáb"];

export function diaExtenso(ts: string): string {
  const [y, m, d] = ts.slice(0, 10).split("-").map(Number);
  const dt = new Date(y, m - 1, d);
  return `${DIAS[dt.getDay()]}, ${String(d).padStart(2, "0")}/${String(m).padStart(2, "0")}/${y}`;
}

export const TIPO_CONVERSA: Record<string, string> = {
  individual: "Individual",
  grupo: "Grupo",
  lid: "LID (oculto)",
  proprio: "Própria conta",
  status: "Status (stories)",
  export: "Exportação .zip",
  avulso: "Avulso",
  arquivos: "Arquivos do aparelho",
  outro: "Outro",
};

/** Rótulo do tipo da conversa. As conversas ``arquivos`` do WhatsApp (backup do Google Drive e do iCloud) são mídias do backup, não
 *  os "arquivos do aparelho" da importação do UFDR. */
export function rotuloTipoConversa(tipo: string | null | undefined, app?: string | null): string {
  if (tipo === "arquivos" && app === "whatsapp") return "Mídias do backup do WhatsApp";
  return (tipo != null ? TIPO_CONVERSA[tipo] : undefined) ?? tipo ?? "";
}

export const STATUS: Record<StatusTranscricao, string> = {
  ok: "Transcrição ok",
  baixa_confianca: "Baixa confiança",
  vazia: "Sem transcrição",
  sem_confianca: "Sem confiança",
  pendente: "Aguardando transcrição",
  sem_arquivo: "Arquivo indisponível",
};

/** Valor do filtro de lugar reconhecido → nome: a vírgula do nome vai como %2C, porque separa os valores na URL. */
export const nomeDoLugar = (v: string) => v.replaceAll("%2C", ",");

export const FONTE_TS: Record<string, string> = {
  mtime_backup: "Gravação da mídia no backup (aproximada)",
  data_no_nome: "Dia no nome do arquivo (sem horário)",
  nome_arquivo: "Nome do arquivo exportado (hora local do aparelho)",
  metadado: "Metadado do arquivo",
  mensagem: "Horário da mensagem (banco do aplicativo)",
  arquivo_modificado: "Modificação do arquivo no aparelho (sistema de arquivos)",
  arquivo_criado: "Criação do arquivo no aparelho (sistema de arquivos)",
  registro_apple: "Registro de convite do FaceTime (Apple; PST/PDT convertido para UTC)",
  agendado: "Hora marcada do evento no calendário (não é a de algo que aconteceu)",
  data_no_zip: "Data do arquivo dentro do zip da Apple (aproximada: a nota ou a foto não traz data própria)",
  data_original: "Data original da foto ou vídeo (fototeca do iCloud ou Google Fotos, UTC)",
  data_aparelho: "Data informada pelo aparelho ao Google (não está gravada na mídia)",
  desconhecida: "Desconhecida",
};

export const RELEVANCIA = ["Irrelevante", "Baixa", "Média", "Alta"];

export const ORIGEM_NOME: Record<string, string> = {
  conversa: "nome da conversa no relatório",
  agenda: "agenda do aparelho",
  contato_app: "contatos do aplicativo",
  perfil: "nome nas mensagens do relatório",
};

type ComNome = {
  conversa_rotulo?: string | null;
  rotulo?: string | null;
  conversa_nome?: string | null;
  nome_fonte?: string | null;
  conversa_nome_origem?: string | null;
  nome_origem?: string | null;
  conversa_telefone?: string | null;
  telefone?: string | null;
  jid?: string;
  conversa_tipo?: TipoConversa;
  tipo?: TipoConversa;
};

/** Nome da conversa: rótulo do analista → nome dado pela fonte (conversa, agenda, contatos…) → telefone. */
export function nomeConversa(c: ComNome): string {
  const rot = c.conversa_rotulo ?? c.rotulo;
  if (rot) return rot;
  const fonte = c.conversa_nome ?? c.nome_fonte;
  if (fonte) return fonte;
  const tel = c.conversa_telefone ?? c.telefone;
  if (tel) return tel;
  const tipo = c.conversa_tipo ?? c.tipo;
  const jid = c.jid ?? "";
  if (tipo === "grupo") return `Grupo ${jid.split("@")[0].slice(-10)}`;
  if (tipo === "lid") return `LID ${jid.split("@")[0].slice(-8)}`;
  if (tipo === "export") return `Export ${jid.replace("export:", "").slice(0, 8)}`;
  return jid || "—";
}

/** Quando o nome mostrado veio da fonte (e não do analista): de onde, para o título/tooltip. Senão, null. */
export function origemDoNome(c: ComNome): string | null {
  if (c.conversa_rotulo ?? c.rotulo) return null;
  if (!(c.conversa_nome ?? c.nome_fonte)) return null;
  const o = c.conversa_nome_origem ?? c.nome_origem;
  return `Nome segundo a fonte (${ORIGEM_NOME[o ?? ""] ?? "relatório"}), não um rótulo do analista.`;
}

export function nomeConta(c: { conta_rotulo?: string | null; conta_nome?: string | null; conta_telefone?: string | null }): string {
  return c.conta_rotulo || c.conta_nome || c.conta_telefone || "—";
}

// A busca (gramática, termos e marcas do destaque) mora em ./busca; reexportado aqui porque a interface sempre importou daqui.
export { marcasTermos, semAcento, termosBusca } from "./busca";

/** O que a IA de visão diz ver numa mídia (kinsight.midia.CATEGORIAS), na ordem de lá. */
export const CATEGORIA_IMAGEM: Record<string, string> = {
  documento_pessoal: "documento pessoal",
  comprovante_financeiro: "comprovante financeiro",
  dinheiro: "dinheiro",
  arma: "arma",
  droga: "droga",
  veiculo: "veículo",
  placa: "placa",
  nudez: "nudez",
  pessoa: "pessoa",
  local: "local",
  conversa: "conversa",
  outro: "outro",
};

/** Tipo de imagem dado pela IA de visão (kinsight.midia.TIPOS_IMAGEM), na ordem de lá. */
export const TIPO_IMAGEM: Record<string, string> = {
  foto: "foto",
  captura_de_tela: "captura de tela",
  documento: "documento",
  comprovante: "comprovante",
  arte_ou_meme: "arte ou meme",
  outro: "outro",
};

/** Os tipos de uma imagem descrita: o do conteúdo e, se a IA disse que é captura de tela, mais esse (sem repetir). */
export function tiposDaImagem(dados?: { tipo_imagem?: string | null; captura_de_tela?: boolean | null } | null): string[] {
  const tipos = [dados?.tipo_imagem, dados?.captura_de_tela ? "captura_de_tela" : null];
  return [...new Set(tipos.filter((t): t is string => !!t))];
}

/** Prioridade de revisão ("possível menor") que a IA local dá a itens com nudez. */
export const PRIORIDADE_REVISAO: Record<string, string> = {
  marcado: "possível menor (IA)",
  sem_marca: "com nudez, sem marca",
  nao_avaliado: "com nudez, não avaliadas",
};

export const TIPO_ITEM: Record<string, string> = {
  audio: "Áudios",
  texto: "Textos",
  imagem: "Imagens",
  video: "Vídeos",
  documento: "Documentos",
  figurinha: "Figurinhas",
  ligacao: "Ligações",
  sistema: "Mensagens de sistema",
  outro: "Outros",
  midia_ausente: "Mídia ausente",
};

/** Natureza do conteúdo do item (filtro ``conteudo``; a regra está em query.SQL_CONTEUDO). A ordem é a das opções. */
export const CONTEUDO: Record<string, string> = {
  conversa: "Conversas",
  email: "E-mails",
  ligacao: "Ligações",
  arquivos: "Arquivos",
  fotos: "Fotos da nuvem",
  atividade: "Atividade e registros",
  notas: "Notas",
  calendario: "Calendário",
};

export const APP: Record<string, string> = {
  whatsapp: "WhatsApp",
  messenger: "Messenger",
  sms: "SMS",
  telefone: "Telefone",
  telegram: "Telegram",
  instagram: "Instagram",
  signal: "Signal",
  aparelho: "Arquivos do aparelho",
};

export function tamanho(bytes: number | null | undefined): string {
  if (bytes == null) return "—";
  const u = ["B", "KB", "MB", "GB", "TB"];
  let v = bytes;
  let i = 0;
  while (v >= 1024 && i < u.length - 1) {
    v /= 1024;
    i++;
  }
  return `${v.toFixed(i ? 1 : 0).replace(".", ",")} ${u[i]}`;
}
