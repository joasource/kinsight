// A transcrição que quem abre o pacote escreveu à mão neste navegador (editor do leitor), por id de item. Entra na resposta do servidor
// emulado por cima do que o analista deixou, que fica intacto (mesmo desenho da revisão local).
import { lerManifesto } from "../manifesto";
import { transcricoesDoPacote } from "../persistencia/transcricoesArmazenadas";

export const transcricaoEscrita = (id: number): string | null => transcricoesDoPacote(lerManifesto()?.pacote_id ?? "sem-id")[String(id)]?.texto ?? null;
