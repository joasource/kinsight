// `/audios/combinado` e `/audios/filtros-prontos` sobre a tabela do pacote (`contar_combinado` e `filtros_prontos` em
// api/routes/audios_contagens.py; a lista dos prontos é `FILTROS` de src/kinsight/filtros_prontos.py).

import type { FiltrosProntos, ContagemCombinado } from "@/api/types";
import type { MetaExplorador, TabelaExplorador } from "../listas";
import { blocosDoCombinado, clausulas, lerCombinado, passador, type Parametro } from "./filtros";

const contar = (cl: ReturnType<typeof clausulas>, n: number) => {
  const passa = passador(cl);
  let k = 0;
  for (let i = 0; i < n; i++) if (passa(i)) k++;
  return k;
};

/** O resultado com a barra (`total`), só o combinado (`sem_barra`) e cada bloco sozinho, na ordem em que aparecem. */
export function contagemDoCombinado(t: TabelaExplorador, meta: MetaExplorador, q: URLSearchParams): ContagemCombinado {
  const texto = q.get("combinado");
  const sozinho = new URLSearchParams({ combinado: texto ?? "" }); // sem a barra: `duplicatas` sem padrão
  return {
    total: contar(clausulas(q, t, meta), t.n),
    sem_barra: contar(clausulas(sozinho, t, meta, true), t.n),
    blocos: blocosDoCombinado(lerCombinado(texto ?? "")).map((b) => contar(clausulas(new URLSearchParams(b.f), t, meta, true), t.n)),
  };
}

type Requer = (t: TabelaExplorador, meta: MetaExplorador) => boolean;
const temMiniatura: Requer = (t) => t.smb.some(Boolean);
const temAnalise: Requer = (_t, m) => m.analisados > 0;
/** Filtro do retorno do Google: só com os detalhes no pacote e algum item que o tenha. */
const doGoogle =
  (coluna: (t: TabelaExplorador) => (number | null)[], vale: (v: number | null) => boolean): Requer =>
  (t, m) =>
    !!m.com_det && coluna(t).some(vale);

// (id, nome, dica, parâmetros, condição para valer no caso). Os que dependem de dado que o pacote não tem (`localizado`,
// `duplicatas`) saem da lista até a etapa 8: mostrar um número que não é do filtro seria pior que não mostrar.
/** Exportada para o teste de paridade com `filtros_prontos.py`. */
export const FILTROS: readonly [string, string, string, Record<string, string>, Requer | null][] = [
  ["apagados", "Apagados no aparelho", "Recuperados pela extração", { apagado: "true" }, null],
  [
    "sem-miniaturas",
    "Sem as miniaturas do backup",
    "Esconde as imagens de que só a miniatura veio no backup do WhatsApp (a mídia não está lá)",
    { so_miniatura: "false" },
    temMiniatura,
  ],
  [
    "so-miniaturas",
    "Só miniaturas do backup",
    "A mídia não está no backup do WhatsApp; só a miniatura de ~1,5 KB (prova de que ela existiu)",
    { so_miniatura: "true" },
    temMiniatura,
  ],
  ["texto-midias", "Com texto lido das mídias", "OCR, PDF, fala do vídeo ou descrição de imagem", { com_midia: "true" }, null],
  [
    "emails-pessoais",
    "E-mails pessoais e enviados",
    "Gmail: a categoria Pessoal e o que o titular enviou (sem promoções, atualizações e redes sociais)",
    { categoria_gmail: "Pessoal,Enviados" },
    doGoogle(
      (t) => t.cgm,
      (v) => v != null,
    ),
  ],
  [
    "drive-compartilhados",
    "Drive: compartilhados",
    "Arquivos do Google Drive com link público ou compartilhados com pessoas ou grupos",
    { compartilhado: "true" },
    doGoogle((t) => t.comp, Boolean),
  ],
  [
    "pesquisas-google",
    "Pesquisas no Google",
    "Minha Atividade: o que foi pesquisado, pedido ao Assistente ou perguntado ao Gemini, e as rotas",
    { atividade: "pesquisa" },
    doGoogle(
      (t) => t.ativ,
      (v) => v != null,
    ),
  ],
  [
    "lugares-consultados",
    "Lugares consultados",
    "Minha Atividade: lugares abertos ou pesquisados, com coordenadas (não é onde o aparelho estava)",
    { lugar_consultado: "true" },
    doGoogle((t) => t.lug, Boolean),
  ],
  ["madrugada", "De madrugada (0h–5h)", "Entre 0h e 5h59 no fuso do caso", { hora_de: "0", hora_ate: "5" }, null],
  ["fim-de-semana", "Fim de semana", "Sábado ou domingo, no fuso do caso", { dia_semana: "0,6" }, null],
  ["ia-nao-triados", "Relevantes pela IA, não triados", "Relevância da IA 2 ou mais, sem decisão na Triagem", { llm_rel_min: "2", triagem: "pendente" }, null],
  ["fora-da-triagem", "Fora da Triagem", "Sem análise de texto ou com relevância da IA abaixo de 2", { fora_da_triagem: "true" }, temAnalise],
  ["voz-diverge", "Voz diferente do remetente", "A voz do áudio não é a do remetente declarado", { voz_remetente: "diverge" }, null],
  ["sem-marcador", "Sem marcador", "Itens sem nenhum marcador do analista", { com_tag: "false" }, null],
  ["nao-verificados", "Não verificados", "Ainda não marcados como verificados", { verificado: "false" }, null],
  ["audios-longos", "Áudios com mais de 1 minuto", "Duração de 60 segundos ou mais", { itens: "audio", dur_min: "60" }, null],
];

/** Os que o servidor tem e o pacote omite, por falta de dado ou por decisão (para o mapa de paridade e o teste). */
export const PRONTOS_SEM_DADO: readonly { id: string; param: Parametro | "duplicatas" | "com_lugar_reconhecido" }[] = [
  { id: "nao-localizados", param: "localizado" },
  { id: "repetidas", param: "duplicatas" },
  // palpite do Google pela imagem: fica só na tela do analista (plano do Google, 11.2)
  { id: "lugar-reconhecido", param: "com_lugar_reconhecido" },
];

export function filtrosProntos(t: TabelaExplorador, meta: MetaExplorador): FiltrosProntos {
  return {
    filtros: FILTROS.filter(([, , , , requer]) => !requer || requer(t, meta)).map(([id, nome, dica, filtros]) => ({
      id,
      nome,
      dica,
      filtros,
      n: contar(clausulas(new URLSearchParams(filtros), t, meta), t.n),
    })),
  };
}
