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
  /** Vários retângulos dia × hora do mapa da Rotina ("6,0:22-5;1:8-10"): qualquer um deles. */
  rotina?: string;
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
  /** Prioridade de revisão da IA local: marcado | sem_marca | nao_avaliado. */
  possivel_menor?: string;
  /** Tipo de imagem dado pela IA de visão (foto, captura_de_tela…), separados por vírgula: qualquer um deles. */
  tipo_imagem?: string;
  /** Marcação por valor nas listas (ver `MARCAVEIS`): o campo sem prefixo é o OU; `e_`, o item tem que ter cada um; `nao_`,
   *  nenhum deles. */
  e_na_imagem?: string;
  nao_na_imagem?: string;
  e_tipo_imagem?: string;
  nao_tipo_imagem?: string;
  e_categoria?: string;
  nao_categoria?: string;
  e_tag?: string;
  nao_tag?: string;
  e_lugar_reconhecido?: string;
  nao_lugar_reconhecido?: string;
  nao_itens?: string;
  /** Gmail: categorias (Pessoal, Promoções…) ou "Enviados", separadas por vírgula: qualquer uma. */
  categoria_gmail?: string;
  /** Só o que a Triagem não mostra: sem análise de texto ou com relevância < 2. */
  fora_da_triagem?: string;
  /** IDs das fontes, separados por vírgula. */
  fontes?: string;
  /** Pastas dentro das fontes (árvore da Análise; ver lib/pastas.ts), somadas a ``fontes``. */
  pastas?: string;
  /** Mesma mensagem em mais de uma fonte: ocultar (padrão da API) | so | todas. */
  duplicatas?: string;
  /** Filtro combinado: E/OU/NÃO entre blocos de filtros (JSON; ver lib/combinado.ts). Vale junto com os demais. */
  combinado?: string;
  /** Filtro por rosto: ids das buscas registradas (ver components/FiltroRosto). ``rostos``: ao menos um; ``e_rostos``: todos. */
  rostos?: string;
  e_rostos?: string;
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
  "rotina",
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
  "possivel_menor",
  "tipo_imagem",
  "categoria_gmail",
  "atividade",
  "lugar_consultado",
  "lugar_reconhecido",
  "com_lugar_reconhecido",
  "fora_da_triagem",
  "fontes",
  "pastas",
  "duplicatas",
  "combinado",
  "e_na_imagem",
  "nao_na_imagem",
  "e_tipo_imagem",
  "nao_tipo_imagem",
  "e_categoria",
  "nao_categoria",
  "e_tag",
  "nao_tag",
  "e_lugar_reconhecido",
  "nao_lugar_reconhecido",
  "nao_itens",
  "rostos",
  "e_rostos",
];

// ─── Marcar valor a valor: OU, E e NÃO ───

/** Listas em que cada valor pode ser OU (o clique), E ou NÃO, com os parâmetros de cada estado. Tipo de item não tem E:
 *  cada item é de um tipo só. */
export const MARCAVEIS = {
  na_imagem: { e: "e_na_imagem", nao: "nao_na_imagem" },
  tipo_imagem: { e: "e_tipo_imagem", nao: "nao_tipo_imagem" },
  categoria: { e: "e_categoria", nao: "nao_categoria" },
  tag: { e: "e_tag", nao: "nao_tag" },
  lugar_reconhecido: { e: "e_lugar_reconhecido", nao: "nao_lugar_reconhecido" },
  itens: { e: null, nao: "nao_itens" },
  rostos: { e: "e_rostos", nao: null },
} as const;

export type Marcavel = keyof typeof MARCAVEIS;
export type Estado = "ou" | "e" | "nao";

export const ehMarcavel = (k: string): k is Marcavel => Object.hasOwn(MARCAVEIS, k);

/** Os parâmetros de um campo (o do OU e os de E e NÃO). */
export function chavesDoCampo(k: Marcavel): (keyof Filtros)[] {
  const { e, nao } = MARCAVEIS[k];
  return [k, e, nao].filter((c) => c !== null) as (keyof Filtros)[];
}

/** O campo de um parâmetro: ``e_tag`` e ``nao_tag`` são de ``tag``; os demais, eles mesmos. */
export function campoDe(k: keyof Filtros): keyof Filtros {
  const base = k.replace(/^(e|nao)_/, "");
  return base !== k && ehMarcavel(base) ? base : k;
}

/** Uma entrada por campo, na ordem em que o primeiro parâmetro dele aparece (``tag`` e ``nao_tag`` viram um filtro só). */
export const porCampo = (chaves: readonly (keyof Filtros)[]) => [...new Set(chaves.map(campoDe))];

/** O que tirar de um filtro ativo: todos os parâmetros do campo. */
export function semCampo(k: keyof Filtros): Partial<Filtros> {
  return Object.fromEntries((ehMarcavel(k) ? chavesDoCampo(k) : [k]).map((c) => [c, undefined]));
}

/** Os valores de um campo em cada estado. */
export function estadosDe(f: Filtros, k: Marcavel): Record<Estado, string[]> {
  const ler = (c: keyof Filtros | null) => (c ? (f[c]?.split(",").filter(Boolean) ?? []) : []);
  return { ou: ler(k), e: ler(MARCAVEIS[k].e), nao: ler(MARCAVEIS[k].nao) };
}

/** Marca ``valor`` no estado pedido (ou tira, se já está nele). Um valor fica em um estado só. */
export function marcarEstado(f: Filtros, k: Marcavel, valor: string, estado: Estado): Partial<Filtros> {
  const atual = estadosDe(f, k);
  const ligar = !atual[estado].includes(valor);
  const chave = { ou: k, e: MARCAVEIS[k].e, nao: MARCAVEIS[k].nao };
  const patch: Partial<Filtros> = {};
  for (const s of ["ou", "e", "nao"] as const) {
    const c = chave[s];
    if (!c) continue;
    const l = atual[s].filter((v) => v !== valor);
    if (s === estado && ligar) l.push(valor);
    patch[c] = l.join(",") || undefined;
  }
  // Pedir um marcador ou um lugar substitui o "sem marcador" e o "todos com lugar reconhecido".
  if (ligar && estado !== "nao") {
    if (k === "tag") patch.com_tag = undefined;
    if (k === "lugar_reconhecido") patch.com_lugar_reconhecido = undefined;
  }
  return patch;
}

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
const DO_CASO: (keyof Filtros)[] = [
  "contas",
  "conversas",
  "entidade",
  "fontes",
  "pastas",
  "tag",
  "sha256",
  "categoria",
  "remetentes",
  "combinado",
  "e_tag",
  "nao_tag",
  "e_categoria",
  "nao_categoria",
  "rostos",
  "e_rostos",
];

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

/** Mesmos filtros (sem contar a ordem das chaves). `modo=exata` é o mesmo que sem modo. */
export function mesmosFiltros(a: Filtros, b: Filtros): boolean {
  const valor = (f: Filtros, k: keyof Filtros) => (k === "modo" && f[k] === "exata" ? "" : (f[k] ?? ""));
  return CHAVES.every((k) => valor(a, k) === valor(b, k));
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
