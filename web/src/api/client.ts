import { recorteDaFoto } from "@/portatil/fotoAoVivo";
// Cliente HTTP da API do kinsight.

import type { Previas } from "./types";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    /** "detail" da resposta quando é um objeto (ex.: conflitos, tarefas em andamento). */
    public detalhe?: unknown,
  ) {
    super(message);
  }
}

type Params = Record<string, string | number | boolean | null | undefined | (string | number)[]>;

export function qs(params?: Params): string {
  if (!params) return "";
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === "") continue;
    if (Array.isArray(v)) {
      if (v.length) u.set(k, v.join(","));
    } else u.set(k, String(v));
  }
  const s = u.toString();
  return s ? `?${s}` : "";
}

// Caso selecionado: vai no cabeçalho de toda requisição e como ?caso= em links diretos
// (player, downloads e SSE, que não permitem cabeçalhos).
let casoAtual: string | null = null;
export function setCasoAtual(slug: string | null) {
  casoAtual = slug;
}
export const getCasoAtual = () => casoAtual;

let onUnauthorized: (() => void) | null = null;
export function setOnUnauthorized(fn: () => void) {
  onUnauthorized = fn;
}

// 423: a ação exige o modo administrador ativo (a interface abre o pedido de ativação).
let onModoAdmin: (() => void) | null = null;
export function setOnModoAdmin(fn: (() => void) | null) {
  onModoAdmin = fn;
}

async function request<T>(method: string, path: string, body?: unknown, params?: Params, caso = casoAtual, comoArquivo = false): Promise<T> {
  const bruto = body instanceof Blob; // arquivo enviado como está (o servidor calcula o SHA-256)
  const q = qs(params); // o caminho pode já trazer a sua query (filtros da rede): junta com &
  const res = await fetch(`/api${path}${q && path.includes("?") ? `&${q.slice(1)}` : q}`, {
    method,
    credentials: "same-origin",
    headers: {
      "X-Kinsight": "1",
      ...(caso ? { "X-Kinsight-Caso": caso } : {}),
      ...(body !== undefined ? { "Content-Type": bruto ? "application/octet-stream" : "application/json" } : {}),
    },
    body: body === undefined ? undefined : bruto ? body : JSON.stringify(body),
  });
  if (res.status === 401 && !path.startsWith("/auth/")) onUnauthorized?.();
  if (res.status === 423) onModoAdmin?.();
  if (!res.ok) {
    let msg = res.statusText;
    let detalhe: unknown;
    try {
      const j = await res.json();
      detalhe = j.detail;
      msg = typeof j.detail === "string" ? j.detail : (j.detail?.mensagem ?? JSON.stringify(j.detail));
    } catch {
      /* resposta sem JSON */
    }
    throw new ApiError(res.status, msg, detalhe);
  }
  if (comoArquivo) return res.blob() as Promise<T>;
  return res.status === 204 ? (undefined as T) : res.json();
}

export const api = {
  get: <T>(path: string, params?: Params) => request<T>("GET", path, undefined, params),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, body ?? {}),
  put: <T>(path: string, body?: unknown) => request<T>("PUT", path, body ?? {}),
  patch: <T>(path: string, body?: unknown) => request<T>("PATCH", path, body ?? {}),
  delete: <T>(path: string) => request<T>("DELETE", path),
  enviar: <T>(path: string, arquivo: Blob, params?: Params) => request<T>("POST", path, arquivo, params),
  /** Consulta em outro caso que não o da aba (ex.: tarefa lançada pelo cruzamento entre casos). */
  doCaso: <T>(caso: string, path: string) => request<T>("GET", path, undefined, undefined, caso),
  /** Download que pode falhar: o erro vira ``ApiError`` na tela, e não um JSON aberto numa aba. */
  arquivo: (path: string, params?: Params) => request<Blob>("GET", path, undefined, params, casoAtual, true),
};

/** Prévia de uma operação (o que ela faria, sem gravar nada), no formato dela. */
export const previaDe = <K extends keyof Previas>(operacao: K, parametros: object) => api.post<Previas[K]>("/operacoes/previa", { operacao, parametros });

export const urlArquivo = (id: number) => `/api/audios/${id}/arquivo${qs({ caso: casoAtual })}`;
/** Imagem para <img>: o HEIC do iPhone/iCloud o navegador não abre, então vem a cópia JPEG que o servidor gera na hora. */
export const urlImagemAnexo = (n: { id: number; nome?: string | null; mime?: string | null }, caso = casoAtual) =>
  /\.hei[cf]$/i.test(n.nome ?? "") || /^image\/hei[cf]/i.test(n.mime ?? "") ? `/api/anexos/${n.id}/imagem${qs({ caso })}` : urlAnexo(n.id, caso);
/** O .eml do e-mail (item), com o SHA-256 conferido pelo servidor. */
export const urlEml = (itemId: number) => `/api/emails/${itemId}/eml${qs({ caso: casoAtual })}`;
export const urlAnexo = (id: number, caso = casoAtual) => `/api/anexos/${id}/arquivo${qs({ caso })}`;
/** Texto inteiro de uma extração (as telas só recebem o começo dos textos enormes). */
export const urlTextoAnexo = (id: number, tipo: string) => `/api/anexos/${id}/texto${qs({ tipo, caso: casoAtual })}`;
/** Miniatura da 1ª página de um PDF. */
export const urlCapa = (id: number) => `/api/anexos/${id}/capa${qs({ caso: casoAtual })}`;
/** Cópia H.264 de um vídeo que o navegador não toca (ou o original, se ele toca). */
export const urlVideo = (id: number, caso = casoAtual) => `/api/anexos/${id}/video/arquivo${qs({ caso })}`;
export const urlMiniatura = (id: number, caso = casoAtual) => `/api/anexos/${id}/miniatura${qs({ caso })}`;
export const urlQuadro = (anexo: number, n: number, sha: string) => `/api/anexos/${anexo}/quadros/${n}${qs({ caso: casoAtual, v: sha.slice(0, 12) })}`;
export const urlExport = (formato: "csv" | "xlsx", params: Params) => `/api/export/audios.${formato}${qs({ ...params, caso: casoAtual })}`;
/** Rede de vínculos em GraphML ou CSV (zip): o recorte da página (filtros + camadas, mínimo, foco) ou o de uma visão salva. */
export const urlExportRede = (formato: "graphml" | "csv", params: Params) => `/api/rede/exportar${qs({ ...params, formato, caso: casoAtual })}`;
export const urlFoto = (id: number) => `/api/fotos/${id}${qs({ caso: casoAtual })}`;
/** Recorte de um rosto (ou o quadro inteiro do vídeo em que ele aparece melhor). */
export const urlRosto = (id: number, qual: "recorte" | "quadro" = "recorte") => `/api/rostos/${id}/${qual}${qs({ caso: casoAtual })}`;
/** Foto enviada numa busca por rosto (ou o recorte do rosto buscado). */
export const urlBuscaRosto = (busca: number, qual: "foto" | "recorte") => `/api/rostos/buscas/${busca}/${qual}${qs({ caso: casoAtual })}`;
/** Recorte de um rosto de uma foto enviada, antes de buscar. */
export const urlRostoEnviado = (sha: string, seq: number) => recorteDaFoto(sha, seq) ?? `/api/rostos/busca/foto/${sha}/${seq}${qs({ caso: casoAtual })}`;
/** Leitor de conversas (página à parte, servida pelo kinsight): a conversa e o item a abrir (``cega``: oculta a análise da IA). */
export const urlLeitor = (conversa?: number | string | null, item?: number | null, cega?: boolean) =>
  `/leitor${conversa ? `/${conversa}` : ""}${qs({ caso: casoAtual, item, cega: cega ? 1 : undefined })}`;
/** Pacote do caso inteiro (.zip): pelo identificador, não pelo caso aberto. Exige o modo administrador. */
export const urlPacoteCaso = (slug: string, nome: string) => `/api/admin/instancia/casos/${encodeURIComponent(slug)}/pacotes/${encodeURIComponent(nome)}`;
/** Planilha dos acessos às contas Google, com os filtros da janela. */
export const urlAcessosXlsx = (filtros: Params) => `/api/google/acessos.xlsx${qs({ ...filtros, caso: casoAtual })}`;
/** Pacote do Caso portátil, zipado na hora. */
export const urlPacotePortatil = (nome: string) => `/api/portatil/pacotes/${encodeURIComponent(nome)}.zip${qs({ caso: casoAtual })}`;
/** Pacote de markdown para IA, zipado na hora. */
export const urlPacoteMarkdown = (nome: string) => `/api/markdown/pacotes/${encodeURIComponent(nome)}.zip${qs({ caso: casoAtual })}`;
export const urlPacoteLeitor = (nome: string) => `/api/leitor/pacotes/${encodeURIComponent(nome)}.zip${qs({ caso: casoAtual })}`;
export const urlExportConversa = (id: number) => `/api/export/conversa/${id}.txt${qs({ caso: casoAtual })}`;
export const urlEventosTarefa = (id: number) => `/api/tarefas/${id}/eventos${qs({ caso: casoAtual })}`;
export const urlRelatorio = (nome: string, arquivo: string) =>
  `/api/sintese/relatorios/${encodeURIComponent(nome)}/${encodeURIComponent(arquivo)}${qs({ caso: casoAtual })}`;
