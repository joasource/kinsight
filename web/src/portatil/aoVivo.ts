// Busca de rosto "ao vivo" do Caso portátil: só quando o pacote é aberto pelo `servir.py` (http://127.0.0.1) e há o arquivo de
// vetores ao lado dele. Os vetores nunca estão no pacote: o servidor local compara e devolve só quem é parecido (rosto, anexo, item,
// semelhança). Aqui ficam o registro das buscas da sessão (o filtro por rosto da Análise usa os ids delas, como no servidor de
// verdade) e as respostas no formato que as páginas já conhecem (`/rostos/filtro`, `/rostos/busca`, `/rostos/buscas`).
// Aberto por file:// nada disto liga: a capacidade fica falsa e as páginas se comportam como antes.

import { enviarFoto } from "./fotoAoVivo";

export interface ResultadoLocal {
  rosto_id: number;
  anexo_id: number;
  item_id: number;
  grupo_id: number | null;
  similaridade: number;
}

export interface BuscaLocal {
  id: number;
  origem: "rosto" | "grupo" | "foto";
  nome?: string | null;
  rosto_id: number | null;
  grupo_id: number | null;
  minimo: number;
  motivo: string | null;
  criado_em: string;
  cortado: boolean;
  resultados: ResultadoLocal[];
}

interface Resposta {
  corpo: unknown;
  status?: number;
}

const CHAVE = "kinsight.pacote.buscas-rosto";
let bruto: typeof fetch = (...a) => window.fetch(...a);
let capaz = false;
let comFoto = false;
let buscas: BuscaLocal[] = [];

/** O fetch de verdade (o adaptador troca o `window.fetch` e deixa passar só o que não é da API do pacote). */
export function usarFetchOriginal(f: typeof fetch) {
  bruto = f;
}

export const buscaRostoAoVivo = () => capaz;

/** Pergunta ao servidor local se há busca de rosto. Fora de http (file://) nem tenta. */
export async function detectarAoVivo(): Promise<boolean> {
  capaz = comFoto = false;
  if (typeof location === "undefined" || !["http:", "https:"].includes(location.protocol)) return false;
  try {
    const r = await bruto("/api/portatil/capacidades", { credentials: "same-origin" });
    const caps = r.ok ? ((await r.json()) as { busca_rosto?: boolean; busca_foto?: boolean }) : {};
    capaz = !!caps.busca_rosto;
    comFoto = capaz && !!caps.busca_foto;
  } catch {
    capaz = false;
  }
  (window as unknown as { K_ROSTO_AO_VIVO?: boolean }).K_ROSTO_AO_VIVO = capaz;
  (window as unknown as { K_FOTO_AO_VIVO?: boolean }).K_FOTO_AO_VIVO = comFoto;
  if (capaz) {
    try {
      buscas = JSON.parse(sessionStorage.getItem(CHAVE) ?? "[]");
    } catch {
      buscas = [];
    }
  }
  return capaz;
}

/** Só para os testes. */
export function definirAoVivoParaTeste(ligado: boolean, lista: BuscaLocal[] = []) {
  capaz = comFoto = ligado;
  (window as unknown as { K_ROSTO_AO_VIVO?: boolean }).K_ROSTO_AO_VIVO = ligado;
  buscas = lista;
}

const guardar = () => {
  try {
    // O recorte guardado não tem vetor: só ids e semelhanças; cabe na sessão.
    sessionStorage.setItem(CHAVE, JSON.stringify(buscas));
  } catch {
    /* sem armazenamento: as buscas valem enquanto a página estiver aberta */
  }
};

export const buscaPorId = (id: number) => buscas.find((b) => b.id === id);

/** Procura no servidor local e registra a busca (o id vale só nesta sessão do navegador). */
export async function buscarNoServidor(
  alvo: { rosto_id?: number; grupo_id?: number; foto?: string; seqs?: number[] },
  minimo: number,
  motivo: string | null,
  nome: string | null = null,
): Promise<BuscaLocal> {
  const r = await bruto("/api/portatil/buscar-rostos", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", "X-Kinsight": "1" },
    body: JSON.stringify({ ...alvo, minimo, motivo }),
  });
  const corpo = (await r.json().catch(() => ({}))) as { resultados?: ResultadoLocal[]; cortado?: boolean; detail?: string };
  if (!r.ok) throw new ErroBusca(corpo.detail ?? "A busca não deu certo.", r.status);
  const b: BuscaLocal = {
    id: buscas.reduce((m, x) => Math.max(m, x.id), 0) + 1,
    origem: alvo.foto ? "foto" : alvo.grupo_id != null ? "grupo" : "rosto",
    nome,
    rosto_id: alvo.rosto_id ?? null,
    grupo_id: alvo.grupo_id ?? null,
    minimo,
    motivo,
    criado_em: new Date().toISOString(),
    cortado: !!corpo.cortado,
    resultados: corpo.resultados ?? [],
  };
  buscas.push(b);
  guardar();
  return b;
}

export class ErroBusca extends Error {
  constructor(
    msg: string,
    public status: number,
  ) {
    super(msg);
  }
}

/** Itens do filtro por rosto e a semelhança de cada um: o melhor par de cada busca; "ao menos um" (`ou`) fica com o maior, "todos"
 * (`e`) com o menor dos melhores e só entra o item que tem todos. Como `rostos.filtro.notas` do servidor. */
export function notasDoFiltro(ou: number[], e: number[]): Map<number, number> {
  const melhor = new Map<number, Map<number, number>>();
  for (const id of new Set([...ou, ...e])) {
    const b = buscaPorId(id);
    if (!b) continue;
    for (const r of b.resultados) {
      const por = melhor.get(r.item_id) ?? new Map<number, number>();
      por.set(id, Math.max(por.get(id) ?? 0, r.similaridade));
      melhor.set(r.item_id, por);
    }
  }
  const saida = new Map<number, number>();
  for (const [item, por] of melhor) {
    if (e.some((b) => !por.has(b))) continue;
    const partes = e.map((b) => por.get(b) as number);
    if (ou.length) {
      const doOu = ou.filter((b) => por.has(b)).map((b) => por.get(b) as number);
      if (!doOu.length) continue;
      partes.push(Math.max(...doOu));
    }
    saida.set(item, Math.min(...partes));
  }
  return saida;
}

const ids = (v: string | null) =>
  (v ?? "")
    .split(",")
    .map((x) => x.trim())
    .filter((x) => /^\d+$/.test(x))
    .map(Number);

/** O filtro da URL (`rostos`, `e_rostos`) como as notas por item; vazio sem filtro. */
export function notasDaConsulta(q: URLSearchParams): Map<number, number> | null {
  const ou = ids(q.get("rostos"));
  const e = ids(q.get("e_rostos"));
  return ou.length || e.length ? notasDoFiltro(ou, e) : null;
}

const faixa = (s: number) => (s >= 0.55 ? "alta" : s >= 0.45 ? "provavel" : "fraca");

function referencia(b: BuscaLocal) {
  return {
    id: b.id,
    origem: b.origem,
    rosto_id: b.rosto_id,
    tem_recorte: false,
    minimo: b.minimo,
    n_resultados: b.resultados.length,
    cortado: b.cortado,
    descricao: b.origem === "foto" ? (b.nome ?? "foto enviada") : b.origem === "rosto" ? `rosto #${b.rosto_id} do pacote` : `grupo #${b.grupo_id} do pacote`,
    usuario: null,
    criado_em: b.criado_em,
  };
}

function resumo(b: BuscaLocal) {
  const por = { alta: 0, provavel: 0, fraca: 0 };
  for (const r of b.resultados) por[faixa(r.similaridade)]++;
  return {
    id: b.id,
    origem: b.origem,
    rosto_id: b.rosto_id,
    grupo_id: b.grupo_id,
    nome_arquivo: null,
    sha256: null,
    motor: "pacote",
    parametros: { filtros: {}, faixas: { alta: 0.55, provavel: 0.45, fraca: 0.35 } },
    n_resultados: b.resultados.length,
    motivo: b.motivo,
    usuario: null,
    criado_em: b.criado_em,
    grupo: null,
    pessoa_grupo: null,
    tem_foto: false,
    descricao: referencia(b).descricao,
    por_faixa: por,
  };
}

const AVISO = "Busca só entre os rostos deste pacote, feita pelo servidor local. É pista para orientar a análise, não perícia de comparação facial.";

type RostosDoAnexo = { rostos: { id: number }[] };

/** O detalhe da busca: cada resultado com o rosto como o pacote o conhece (lido de `/rostos/anexo/{id}`). */
async function detalhe(b: BuscaLocal) {
  const anexos = new Map<number, Promise<RostosDoAnexo | null>>();
  const ler = (aid: number) => {
    if (!anexos.has(aid))
      anexos.set(
        aid,
        window.fetch(`/api/rostos/anexo/${aid}`).then((r) => (r.ok ? (r.json() as Promise<RostosDoAnexo>) : null)),
      );
    return anexos.get(aid)!;
  };
  const unicos = new Map<number, ResultadoLocal>();
  for (const r of b.resultados) if (!unicos.has(r.rosto_id)) unicos.set(r.rosto_id, r);
  const resultados = [];
  for (const r of unicos.values()) {
    const rosto = (await ler(r.anexo_id))?.rostos.find((x) => x.id === r.rosto_id);
    if (!rosto) continue;
    const origens = b.resultados
      .filter((x) => x.rosto_id === r.rosto_id)
      .map((x) => ({ tipo: "anexo", anexo_id: x.anexo_id, audio_id: x.item_id, conversa_id: null, ts_local: null, encaminhada: null, remetente: null }));
    resultados.push({ rosto_id: r.rosto_id, similaridade: r.similaridade, faixa: faixa(r.similaridade), rosto, origens });
  }
  return { ...resumo(b), resultados, aviso: AVISO };
}

/** Responde, com o servidor local, as rotas de busca de rosto que as páginas pedem; `undefined` se a rota não é daqui. */
export async function responderAoVivo(
  metodo: string,
  caminho: string,
  q: URLSearchParams,
  corpo: Record<string, unknown>,
  arquivo?: unknown,
): Promise<Resposta | undefined> {
  if (!capaz) return undefined;
  try {
    if (metodo === "POST" && caminho === "/rostos/filtro") {
      const minimo = Number(corpo.minimo ?? 0.45);
      const feitas = [];
      const foto = corpo.foto as { sha256: string; nome: string | null; seqs: number[] } | undefined;
      // Uma busca por rosto escolhido, como no servidor de verdade: "todos os rostos" combina as buscas.
      for (const seq of foto?.seqs ?? [])
        feitas.push(await buscarNoServidor({ foto: foto!.sha256, seqs: [seq - 1] }, minimo, (corpo.motivo as string) ?? null, foto!.nome));
      for (const id of (corpo.rostos as number[] | undefined) ?? [])
        feitas.push(await buscarNoServidor({ rosto_id: Number(id) }, minimo, (corpo.motivo as string) ?? null));
      return { corpo: { itens: feitas.map(referencia), faltam: [] } };
    }
    if (metodo === "GET" && caminho === "/rostos/filtro") {
      const achadas = ids(q.get("ids"))
        .map(buscaPorId)
        .filter((b): b is BuscaLocal => !!b);
      return { corpo: { itens: achadas.map(referencia), faltam: ids(q.get("ids")).filter((i) => !buscaPorId(i)) } };
    }
    if (metodo === "POST" && caminho === "/rostos/busca") {
      const alvo =
        corpo.origem === "foto"
          ? { foto: String(corpo.sha256), seqs: [Number(corpo.seq) - 1] }
          : corpo.origem === "grupo"
            ? { grupo_id: Number(corpo.grupo_id) }
            : { rosto_id: Number(corpo.rosto_id) };
      const b = await buscarNoServidor(
        alvo,
        Number(corpo.minimo ?? 0.35),
        (corpo.motivo as string) ?? null,
        corpo.origem === "foto" ? ((corpo.nome as string) ?? null) : null,
      );
      return { corpo: await detalhe(b) };
    }
    if (metodo === "POST" && caminho === "/rostos/busca/foto") {
      if (!comFoto || !(arquivo instanceof Blob)) return { corpo: { detail: "A busca por foto nova não está disponível neste pacote." }, status: 422 };
      return await enviarFoto(bruto, arquivo, q.get("nome"));
    }
    if (metodo === "GET" && caminho === "/rostos/buscas") return { corpo: { itens: [...buscas].reverse().map(resumo), aviso: AVISO } };
    const um = /^\/rostos\/buscas\/(\d+)$/.exec(caminho);
    if (metodo === "GET" && um) {
      const b = buscaPorId(Number(um[1]));
      return b ? { corpo: await detalhe(b) } : { corpo: { detail: "Busca não encontrada." }, status: 404 };
    }
  } catch (e) {
    if (e instanceof ErroBusca) return { corpo: { detail: e.message }, status: e.status === 404 ? 404 : 422 };
    throw e;
  }
  return undefined;
}
