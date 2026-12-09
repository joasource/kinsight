import { useCallback, useEffect, useMemo, useRef } from "react";
import { useSearchParams } from "react-router-dom";

/** Filtros da API, espelhados na URL (links compartilháveis entre analistas). */
export interface Filtros {
  contas?: string;
  conversas?: string;
  tipos?: string;
  /** Tipos de item (audio, texto, imagem…), separados por vírgula. */
  itens?: string;
  /** Natureza do conteúdo (conversa, email, ligacao, arquivos, fotos…), separada por vírgula. */
  conteudo?: string;
  de?: string;
  ate?: string;
  q?: string;
  status?: string;
  origem?: string;
  dur_min?: string;
  dur_max?: string;
  espelhado?: string;
  /** O arquivo do áudio foi achado na extração (true) ou não (false). */
  localizado?: string;
  verificado?: string;
  relevancia_min?: string;
  tag?: string;
  hora_de?: string;
  hora_ate?: string;
  dia_semana?: string;
  sha256?: string;
  llm_rel_min?: string;
  categoria?: string;
  triagem?: string;
  analisado?: string;
  /** Tem texto extraído das mídias anexadas (OCR, PDF, fala do vídeo, descrição). */
  com_midia?: string;
  /** Com transcrição do analista (áudio ou fala do vídeo). */
  transcricao_manual?: string;
  compartilhado?: string;
  /** Minha Atividade do Google: grupos da ação, separados por vírgula. */
  atividade?: string;
  lugar_consultado?: string;
  /** Google Fotos: lugares reconhecidos na imagem (palpite), separados por vírgula; e se há algum. */
  lugar_reconhecido?: string;
  com_lugar_reconhecido?: string;
  /** Voz do áudio × remetente declarado: confere | diverge. */
  voz_remetente?: string;
  /** Chaves dos remetentes ou "titular", separadas por vírgula: qualquer um. */
  remetentes?: string;
  /** Vazios × Não vazios do funil da página Análise: tem remetente, marcador, relevância minha. */
  com_remetente?: string;
  com_tag?: string;
  com_relevancia?: string;
  /** Modo da busca: exata (padrão) | semantica | hibrida. */
  modo?: string;
  /** Pessoa/entidade (página Pessoas): áudios que a citam ou são de conversa com ela. */
  entidade?: string;
  /** Identificador citado (página Identificadores), como tipo:valor normalizado. */
  identificador?: string;
  /** Só os itens que faltam nesta etapa da central de processamento (transcricao | midia | descricao | classificacao). */
  pendente?: string;
  /** Apagado no aparelho (recuperado pela extração). */
  apagado?: string;
  so_miniatura?: string;
  /** A IA de visão viu na mídia (arma, droga…), separados por vírgula: qualquer um deles. */
  na_imagem?: string;
  /** Gmail: categorias (Pessoal, Promoções…) ou "Enviados", separadas por vírgula: qualquer uma. */
  categoria_gmail?: string;
  /** Só o que a Triagem não mostra: sem análise de texto ou com relevância < 2. */
  fora_da_triagem?: string;
  /** IDs das fontes, separados por vírgula. */
  fontes?: string;
  /** Mesma mensagem em mais de uma fonte: ocultar (padrão da API) | so | todas. */
  duplicatas?: string;
  /** Filtro combinado: E/OU/NÃO entre blocos de filtros (JSON; ver lib/combinado.ts). Vale junto com os demais. */
  combinado?: string;
}

export const CHAVES: (keyof Filtros)[] = [
  "contas",
  "conversas",
  "tipos",
  "itens",
  "conteudo",
  "de",
  "ate",
  "q",
  "status",
  "origem",
  "dur_min",
  "dur_max",
  "espelhado",
  "localizado",
  "verificado",
  "relevancia_min",
  "tag",
  "hora_de",
  "hora_ate",
  "dia_semana",
  "sha256",
  "llm_rel_min",
  "categoria",
  "triagem",
  "analisado",
  "com_midia",
  "transcricao_manual",
  "compartilhado",
  "voz_remetente",
  "remetentes",
  "com_remetente",
  "com_tag",
  "com_relevancia",
  "modo",
  "entidade",
  "identificador",
  "pendente",
  "apagado",
  "so_miniatura",
  "na_imagem",
  "categoria_gmail",
  "atividade",
  "lugar_consultado",
  "lugar_reconhecido",
  "com_lugar_reconhecido",
  "fora_da_triagem",
  "fontes",
  "duplicatas",
  "combinado",
];

export function useFiltros() {
  const [sp, setSp] = useSearchParams();
  const filtros = useMemo(() => {
    const f: Filtros = {};
    for (const k of CHAVES) {
      const v = sp.get(k);
      if (v) f[k] = v;
    }
    return f;
  }, [sp]);

  const set = useCallback(
    (patch: Partial<Filtros>, replace = false) => {
      setSp(
        (prev) => {
          const n = new URLSearchParams(replace ? "" : prev);
          if (replace) {
            // preserva parâmetros que não são filtros (ex.: aba, seleção)
            for (const [k, v] of prev) if (!CHAVES.includes(k as keyof Filtros)) n.set(k, v);
          }
          for (const [k, v] of Object.entries(patch)) {
            if (v === undefined || v === null || v === "") n.delete(k);
            else n.set(k, String(v));
          }
          return n;
        },
        { replace: true },
      );
    },
    [setSp],
  );

  const ativos = CHAVES.filter((k) => k !== "modo" && filtros[k]).length;
  return { filtros, set, ativos, limpar: () => set({}, true) };
}

export function filtrosParaQuery(f: Filtros): string {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(f)) if (v) u.set(k, v);
  const s = u.toString();
  return s ? `?${s}` : "";
}

// ─── Filtros salvos com nome (preferência "filtros.salvos", lib/preferencias.ts) ───

/** Filtros que apontam para coisas de um caso (contas, conversas, pessoas, fontes, marcadores…): o filtro salvo com
 *  eles só aparece naquele caso. Sem eles (tipo, datas, busca, relevância…), vale em qualquer caso. */
const DO_CASO: (keyof Filtros)[] = ["contas", "conversas", "entidade", "fontes", "tag", "sha256", "categoria", "remetentes", "combinado"];

export type FiltroSalvo = { caso: string; nome: string; filtros: Filtros; texto: string };

const SEPARADOR = "|";

export function lerSalvo(texto: string): FiltroSalvo | null {
  const [caso, nome, query] = texto.split(SEPARADOR);
  if (nome == null || query == null) return null;
  const sp = new URLSearchParams(query);
  const filtros: Filtros = {};
  for (const k of CHAVES) {
    const v = sp.get(k);
    if (v) filtros[k] = v;
  }
  return { caso, nome, filtros, texto };
}

/** Texto gravado na preferência; ``null`` se não há filtro. O nome perde o "|" (separador). */
export function salvoParaTexto(nome: string, f: Filtros, caso: string): string | null {
  const u = new URLSearchParams();
  for (const k of CHAVES) if (f[k]) u.set(k, f[k]!);
  const query = u.toString();
  const limpo = nome.replaceAll(SEPARADOR, "/").replace(/\s+/g, " ").trim().slice(0, 60);
  if (!query || !limpo) return null;
  const doCaso = DO_CASO.some((k) => f[k]);
  return [doCaso ? caso : "", limpo, query].join(SEPARADOR);
}

/** Mesmos filtros (sem contar a ordem das chaves). */
export function mesmosFiltros(a: Filtros, b: Filtros): boolean {
  return CHAVES.every((k) => (a[k] ?? "") === (b[k] ?? ""));
}

/** Os filtros salvos que valem no caso aberto, na ordem em que foram salvos. */
export function salvosDoCaso(lista: readonly string[], caso: string | undefined): FiltroSalvo[] {
  return lista.map(lerSalvo).filter((s): s is FiltroSalvo => !!s && (!s.caso || s.caso === caso));
}

const lembrado = (pagina: string, caso: string) => `kinsight.filtros.${pagina}.${caso}`;

/** Lembra os filtros de uma página por caso (aparelho; Análise e Explorador dividem o mesmo, com o nome "itens"): ao sair e voltar, a página abre com os mesmos filtros e a mesma
 *  busca, em vez de vazia (eles só existem na URL, que muda ao navegar). O endereço manda: com filtro na URL, ou com um
 *  item pedido (``audio``, de um link), nada é restaurado. "Limpar filtros" também limpa o que foi lembrado. */
export function useLembrarFiltros(pagina: string, caso: string | undefined, filtros: Filtros, set: (p: Partial<Filtros>) => void) {
  const iniciado = useRef<string | null>(null);
  const [sp] = useSearchParams();
  const temAudio = sp.has("audio");
  useEffect(() => {
    if (!caso) return;
    const chave = lembrado(pagina, caso);
    const vazio = !CHAVES.some((k) => k !== "modo" && filtros[k]);
    // Primeira passada em cada caso: restaura se o endereço veio limpo (as gravações só começam depois).
    if (iniciado.current !== chave) {
      iniciado.current = chave;
      if (vazio && !temAudio) {
        try {
          const salvo = JSON.parse(localStorage.getItem(chave) ?? "null") as Filtros | null;
          if (salvo && typeof salvo === "object") {
            set(Object.fromEntries(CHAVES.map((k) => [k, typeof salvo[k] === "string" ? salvo[k] : undefined])));
            return;
          }
        } catch {
          /* armazenamento bloqueado ou conteúdo inválido: abre sem filtros */
        }
      }
    }
    try {
      if (vazio) localStorage.removeItem(chave);
      else localStorage.setItem(chave, JSON.stringify(filtros));
    } catch {
      /* sem armazenamento: só não lembra */
    }
  }, [pagina, caso, filtros, set, temAudio]);
}
