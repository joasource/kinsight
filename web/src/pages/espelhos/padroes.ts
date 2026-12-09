import type { PadraoRepetido } from "@/api/types";

export const PADROES: Record<PadraoRepetido, { rotulo: string; curto: string; cor: string }> = {
  lados: { rotulo: "Várias contas", curto: "mesmo envio em 2 ou mais contas", cor: "text-warn" },
  pres: { rotulo: "Presente em várias contas", curto: "sem prova de envio (ex.: backup)", cor: "text-muted" },
  diss: { rotulo: "Disseminação", curto: "um remetente, 3+ conversas", cor: "text-danger" },
  rep: { rotulo: "Repasse", curto: "recebeu e passou adiante", cor: "text-accent-2" },
  re: { rotulo: "Reenvio", curto: "repetido na mesma conversa", cor: "text-accent" },
};

/** [etiqueta, quando aparece, o que pode sugerir] */
export const AJUDA: [PadraoRepetido, string, string][] = [
  ["lados", "O mesmo envio está registrado em 2 ou mais contas do caso.", "o envio se confirma por mais de uma conta."],
  [
    "pres",
    "O arquivo está em 2 ou mais contas, em registros sem prova de envio: backup do iCloud sem horário da mensagem, pasta ou álbum.",
    "as contas tiveram o arquivo; não mostra envio nem quando.",
  ],
  ["diss", "Um remetente mandou o arquivo para 3 ou mais conversas.", "distribuição para várias pessoas ou grupos."],
  ["rep", "O arquivo foi recebido em uma conversa e depois enviado em outra.", "o titular pode ter servido de ponte."],
  ["re", "O arquivo se repete dentro da mesma conversa.", "insistência, cobrança ou envio repetido do mesmo material."],
];
