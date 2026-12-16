// Foto nova na busca de rosto do Caso portátil. O navegador decodifica a foto (com a orientação do EXIF), reduz ao mesmo teto
// do exame do acervo (1920 px) e manda só os pixels RGB ao servidor local, que acha os rostos com os mesmos modelos. Os vetores
// não voltam: o servidor devolve um número para a foto, e é com ele que a busca é pedida. Nada é gravado.

const LADO_MAXIMO = 1920;

interface RostoDoServidor {
  seq: number;
  caixa_rel: number[];
  det: number;
  qualidade: string;
}

const recortes = new Map<string, string>();

/** O recorte de um rosto de uma foto desta sessão, desenhado no navegador (o servidor não guarda imagem). */
export const recorteDaFoto = (foto: string, seq: number) => recortes.get(`${foto}/${seq}`);

async function sha256(dados: ArrayBuffer): Promise<string> {
  const h = await crypto.subtle.digest("SHA-256", dados);
  return Array.from(new Uint8Array(h), (b) => b.toString(16).padStart(2, "0")).join("");
}

async function desenhar(arquivo: Blob): Promise<HTMLCanvasElement> {
  let imagem: ImageBitmap;
  try {
    imagem = await createImageBitmap(arquivo, { imageOrientation: "from-image" });
  } catch {
    throw new Error("O navegador não abre esta imagem. Se for HEIC, converta para JPEG e tente de novo.");
  }
  const f = Math.min(1, LADO_MAXIMO / Math.max(imagem.width, imagem.height));
  const tela = document.createElement("canvas");
  tela.width = Math.max(16, Math.round(imagem.width * f));
  tela.height = Math.max(16, Math.round(imagem.height * f));
  const ctx = tela.getContext("2d", { willReadFrequently: true });
  if (!ctx) throw new Error("O navegador não conseguiu preparar a foto.");
  ctx.fillStyle = "#000";
  ctx.fillRect(0, 0, tela.width, tela.height);
  ctx.drawImage(imagem, 0, 0, tela.width, tela.height);
  imagem.close();
  return tela;
}

/** Largura e altura (uint32 little-endian) e os pixels RGB, sem o alfa: o corpo que o `servir.py` espera. */
export function corpoDaFoto(largura: number, altura: number, rgba: Uint8ClampedArray): Uint8Array {
  const corpo = new Uint8Array(8 + largura * altura * 3);
  const cab = new DataView(corpo.buffer);
  cab.setUint32(0, largura, true);
  cab.setUint32(4, altura, true);
  for (let i = 0, j = 8; i < rgba.length; i += 4) {
    corpo[j++] = rgba[i];
    corpo[j++] = rgba[i + 1];
    corpo[j++] = rgba[i + 2];
  }
  return corpo;
}

function recortar(tela: HTMLCanvasElement, caixa: number[]): string {
  const [x1, y1, x2, y2] = [caixa[0] * tela.width, caixa[1] * tela.height, caixa[2] * tela.width, caixa[3] * tela.height];
  const lado = Math.max(x2 - x1, y2 - y1) * 1.6;
  const c = document.createElement("canvas");
  c.width = c.height = 160;
  c.getContext("2d")?.drawImage(tela, (x1 + x2 - lado) / 2, (y1 + y2 - lado) / 2, lado, lado, 0, 0, 160, 160);
  return c.toDataURL("image/jpeg", 0.85);
}

/** Manda a foto ao servidor local e devolve a resposta no formato de `POST /rostos/busca/foto` (`seq` a partir de 1). */
export async function enviarFoto(bruto: typeof fetch, arquivo: Blob, nome: string | null) {
  let tela: HTMLCanvasElement;
  try {
    tela = await desenhar(arquivo);
  } catch (e) {
    return { corpo: { detail: (e as Error).message }, status: 422 };
  }
  const pixels = tela.getContext("2d")!.getImageData(0, 0, tela.width, tela.height);
  const r = await bruto("/api/portatil/rostos-da-foto", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/octet-stream", "X-Kinsight": "1", "X-Kinsight-Sha256": await sha256(await arquivo.arrayBuffer()) },
    body: corpoDaFoto(tela.width, tela.height, pixels.data).buffer as ArrayBuffer,
  });
  const corpo = (await r.json().catch(() => ({}))) as { foto?: string; rostos?: RostoDoServidor[]; detail?: string };
  if (!r.ok || !corpo.foto) return { corpo: { detail: corpo.detail ?? "Não foi possível examinar a foto." }, status: 422 };
  const rostos = (corpo.rostos ?? []).map((x) => {
    const seq = x.seq + 1;
    recortes.set(`${corpo.foto}/${seq}`, recortar(tela, x.caixa_rel));
    return { seq, caixa: x.caixa_rel, deteccao: x.det, qualidade: x.qualidade, motivos: [] as string[] };
  });
  return { corpo: { sha256: corpo.foto, nome, rostos, aviso: "A foto não é gravada." } };
}
