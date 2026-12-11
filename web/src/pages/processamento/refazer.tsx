import clsx from "clsx";
import { AlertTriangle, RotateCcw } from "lucide-react";
import { Modal } from "@/components/ui";
import { num } from "@/lib/format";
import { type Etapa, REFAZER } from "./etapas";
import { type Escopo, useLancar } from "./comum";
import { type Inclusoes, paramsInclusoes } from "./Inclusoes";

export type Alvo = Etapa;

const INFO_REFAZER: Record<Alvo, { titulo: string; unidade: string; texto: string }> = {
  transcricao: {
    titulo: "transcrição dos áudios",
    unidade: "áudios",
    texto:
      "O Whisper transcreve de novo e o texto novo passa a ser usado; as transcrições anteriores feitas pelo kinsight são apagadas. O original da fonte fica.",
  },
  texto_imagens: {
    titulo: "texto das imagens (OCR)",
    unidade: "itens com imagem",
    texto:
      "O OCR das imagens roda de novo; o texto anterior do motor é apagado. Só as imagens: o texto dos documentos e a fala dos vídeos não mudam. As correções do analista ficam.",
  },
  texto_documentos: {
    titulo: "texto dos documentos (PDF)",
    unidade: "itens com documento",
    texto:
      "O texto dos PDFs (e o OCR das páginas escaneadas) é lido de novo; o texto anterior do motor é apagado. Só os documentos: as imagens e os vídeos não mudam. As correções do analista ficam.",
  },
  fala_videos: {
    titulo: "fala dos vídeos",
    unidade: "itens com vídeo",
    texto:
      "O Whisper transcreve de novo a fala dos vídeos; a transcrição anterior do motor é apagada. Só os vídeos: as imagens e os documentos não mudam. As correções do analista ficam.",
  },
  descricao: {
    titulo: "descrição por IA",
    unidade: "itens com imagem ou vídeo",
    texto: "O modelo de visão descreve de novo (lento); as descrições anteriores, inclusive de outros modelos, são apagadas. As correções do analista ficam.",
  },
  classificacao: {
    titulo: "classificação",
    unidade: "itens classificáveis",
    texto:
      "Análise completa: cada conversa lida em ordem, sem reaproveitar respostas anteriores; a classificação atual é substituída. A revisão do analista (relevância, Verificado, marcadores) fica.",
  },
  sintese: {
    titulo: "síntese",
    unidade: "conversas",
    texto: "A IA é chamada de novo para os fatos e os dossiês, mesmo sem mudança no material; os dossiês são substituídos. As decisões sobre os fatos ficam.",
  },
  rostos: {
    titulo: "rostos que deram erro",
    unidade: "imagens, vídeos e fotos de perfil",
    texto:
      "Examina de novo os arquivos cujo exame deu erro (e os que ainda faltam, junto). Os exames que deram certo ficam: os rostos deles podem ter decisões do analista.",
  },
  vozes: {
    titulo: "impressões de voz",
    unidade: "áudios",
    texto:
      "Recalcula a impressão de voz dos áudios e agrupa de novo. O agrupamento é sempre do caso todo, porque o mesmo falante aparece em várias fontes; as identidades confirmadas ficam.",
  },
  identificadores: {
    titulo: "identificadores citados",
    unidade: "itens com texto",
    texto: "Lê de novo telefones, CPF/CNPJ, chaves PIX e os demais identificadores do texto; as decisões do analista ficam.",
  },
  busca: {
    titulo: "índice da busca por significado",
    unidade: "itens com texto",
    texto: "Calcula de novo os vetores de significado dos itens; enquanto a tarefa roda, a busca por significado acha menos.",
  },
};

/** Confirmação do "Refazer tudo…" de uma etapa. */
export function ConfirmarRefazer({
  alvo,
  n,
  conversa,
  fontes = [],
  inclusoes,
  onClose,
}: { alvo: Alvo; n: number; inclusoes?: Inclusoes; onClose: () => void } & Escopo) {
  const lancar = useLancar();
  const info = INFO_REFAZER[alvo];
  const ocupado = lancar.isPending;
  const executar = () =>
    lancar.mutate(
      {
        etapas: [alvo],
        conversa,
        ...(fontes.length ? { fontes } : {}),
        refazer: true,
        ...paramsInclusoes(inclusoes),
      },
      { onSuccess: onClose },
    );
  return (
    <Modal titulo={`Refazer tudo: ${info.titulo}`} onClose={onClose}>
      <p className="text-sm">
        <b className="tabular-nums">{num(n)}</b> {info.unidade}{" "}
        {conversa ? "desta conversa" : fontes.length > 1 ? "destas fontes" : fontes.length ? "desta fonte" : "do caso"} serão processados de novo.
      </p>
      <p className="mt-2 text-sm text-muted">{info.texto}</p>
      <div className="mt-3 flex gap-2 rounded-xl border border-warn/40 bg-warn/5 p-3 text-xs text-warn">
        <AlertTriangle className="size-4 shrink-0" /> O resultado atual será substituído e não fica guardado.
      </div>
      <div className="mt-5 flex justify-end gap-2">
        <button className="btn btn-ghost" onClick={onClose}>
          Cancelar
        </button>
        <button className={clsx("btn", REFAZER)} disabled={ocupado} onClick={executar}>
          <RotateCcw className="size-4" /> Refazer {num(n)}
        </button>
      </div>
    </Modal>
  );
}
