/* ─── Acesso aos dados ─── */
class SemSessao extends Error {}
async function api(metodo, caminho, corpo) {
  const r = await fetch("/api" + caminho, {
    method: metodo,
    credentials: "same-origin",
    headers: {
      "X-Kinsight": "1",
      ...(CASO ? { "X-Kinsight-Caso": CASO } : {}),
      ...(corpo ? { "Content-Type": "application/json" } : {}),
    },
    body: corpo ? JSON.stringify(corpo) : undefined,
  });
  if (r.status === 401) throw new SemSessao("Sessão encerrada.");
  if (!r.ok) {
    let m = r.statusText;
    try {
      const j = await r.json();
      m = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch {
      /* sem JSON */
    }
    throw new Error(m);
  }
  return r.json();
}
const qCaso = () => (CASO ? `?caso=${encodeURIComponent(CASO)}` : "");
const urlAnexo = (a) => (VIVO ? (a.tem_arquivo ? `/api/anexos/${a.id}/arquivo${qCaso()}` : null) : a.arquivo || null);
// Vídeo: ao vivo, o servidor entrega a cópia H.264 quando o navegador não toca o original (HEVC do iPhone…); no
// pacote, a cópia vai ao lado do original (a.exibicao).
const urlVideo = (a) => (VIVO ? (a.tem_arquivo ? `/api/anexos/${a.id}/video/arquivo${qCaso()}` : null) : a.exibicao || a.arquivo || null);
// Imagem para exibir: o HEIC do iPhone/iCloud não abre no navegador. Ao vivo, o servidor devolve o JPEG convertido;
// no pacote, a cópia JPEG vai ao lado do original (a.exibicao). O original continua em urlAnexo (baixar/conferir).
const FMT_IMAGEM = ["jpeg", "png", "webp", "gif", "heic"];
const urlImagem = (a) => (a.fmt === "heic" ? (VIVO ? (a.tem_arquivo ? `/api/anexos/${a.id}/imagem${qCaso()}` : null) : a.exibicao || null) : urlAnexo(a));
const urlAudio = (it) => (VIVO ? (it.tem_arquivo ? `/api/audios/${it.id}/arquivo${qCaso()}` : null) : it.arquivo || null);
const urlFoto = (id) => (id ? (VIVO ? `/api/fotos/${id}${qCaso()}` : `fotos/${id}.jpg`) : null);
