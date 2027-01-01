// O que os blocos do Cruzamento de fontes dividem.
import type { Dialogo, FonteCruzada } from "@/api/types";

export type Fontes = Map<number, FonteCruzada>;

export const nomeF = (f: FonteCruzada | undefined, id: number) => (f ? f.rotulo || f.modelo || f.aparelho || `fonte #${id}` : `fonte #${id}`);

/** Por que duas mensagens de fontes diferentes foram tidas como a mesma. */
export const CRITERIO: Record<string, string> = {
  msg_uid: "mesmo identificador da mensagem",
  sha256_horario: "mesmo arquivo em horário próximo",
  sha256_backup: "mesmo arquivo no backup do Google Drive",
  conteudo_horario: "mesmo conteúdo no mesmo segundo",
  conteudo_ordem: "mesmo conteúdo sem horário, na mesma ordem",
  entrega_google: "o mesmo em outra entrega da conta do Google",
  analista: "decisão do analista",
};

export const tipoFonte = (f: FonteCruzada) =>
  f.tipo === "ufdr" ? "UFDR" : f.tipo === "apple_telematico" ? "Apple" : f.tipo === "google_telematico" ? "Google" : "IPED";

/** A mesma regra do servidor: o IMEI ou, sem ele, a própria fonte. */
export const chaveAparelho = (fontes: Fontes, id: number) => fontes.get(id)?.imei || `fonte ${id}`;

export const nomeDialogo = (d: Dialogo) => d.nome ?? d.lados.map((l) => l.conta_nome ?? l.conta_telefone).join(" ↔ ");

/** Rola até um bloco da página. Sem ``href="#…"``: no Caso portátil o hash é a rota. */
export function irPara(id: string) {
  const reduzido = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  document.getElementById(id)?.scrollIntoView({ behavior: reduzido ? "auto" : "smooth", block: "start" });
}

const TIPO_DO_ARQUIVO: Record<string, string> = {
  audio: "Áudio",
  imagem: "Imagem",
  video: "Vídeo",
  documento: "Documento",
  figurinha: "Figurinha",
  outro: "Outro",
};
/** O tipo do arquivo como se escreve na tela. */
export const tipoArquivo = (t: string) => TIPO_DO_ARQUIVO[t] ?? t;
