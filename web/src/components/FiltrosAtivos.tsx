import { type Bloco, descrever, lerCombinado } from "@/lib/combinado";
import { campoDe, ehMarcavel, estadosDe, type Filtros, porCampo } from "@/lib/filtros";
import {
  CATEGORIA_IMAGEM,
  PRIORIDADE_REVISAO,
  CONTEUDO,
  DIAS_CURTOS,
  nomeDoLugar,
  RELEVANCIA,
  STATUS,
  TIPO_CONVERSA,
  TIPO_IMAGEM,
  TIPO_ITEM,
} from "@/lib/format";
import { nomeFonte, useFontes } from "@/lib/fontes";
import { rotuloChave, TRIAGEM } from "@/lib/llm";
import { lerRotina, rotuloRetangulo } from "@/lib/rotina";
import { identificadorLegivel } from "@/lib/identificadores";
import { lerPastas } from "@/lib/pastas";
import { useMeta } from "./Layout";

// Nome e valor legível de cada filtro ativo: os chips da barra de filtros e o painel Filtros da Análise.

const GRUPO_ATIVIDADE: Record<string, string> = {
  pesquisa: "pesquisas",
  navegacao: "navegação",
  video: "vídeos",
  maps: "Maps",
  app: "uso de apps",
  voz: "voz",
  outra: "outras ações",
};

export const ROTULOS_FILTRO: Partial<Record<keyof Filtros, string>> = {
  contas: "Conta",
  conversas: "Conversa",
  tipos: "Tipo",
  itens: "Item",
  conteudo: "Conteúdo",
  com_midia: "Texto das mídias",
  transcricao_manual: "Transcrição manual",
  compartilhado: "Compartilhado no Drive",
  na_imagem: "Na imagem",
  possivel_menor: "Prioridade de revisão",
  tipo_imagem: "Tipo de imagem",
  categoria_gmail: "E-mail (Gmail)",
  atividade: "Minha Atividade",
  lugar_consultado: "Lugar consultado",
  lugar_reconhecido: "Lugar reconhecido na imagem",
  com_lugar_reconhecido: "Com lugar reconhecido na imagem",
  fora_da_triagem: "Fora da Triagem",
  voz_remetente: "Voz × remetente",
  remetentes: "Remetente",
  com_remetente: "Com remetente",
  com_tag: "Com marcador",
  com_relevancia: "Com minha relevância",
  de: "De",
  ate: "Até",
  q: "Busca",
  status: "Transcrição",
  relevancia_min: "Minha relevância ≥",
  verificado: "Verificado",
  espelhado: "Encaminhado/espelho",
  tag: "Marcador",
  localizado: "Arquivo localizado",
  hora_de: "Hora de",
  hora_ate: "Hora até",
  dia_semana: "Dia",
  rotina: "Rotina",
  dur_min: "Duração ≥",
  dur_max: "Duração ≤",
  origem: "Origem",
  sha256: "SHA-256",
  llm_rel_min: "Relevância da IA ≥",
  categoria: "Categoria",
  triagem: "Triagem",
  analisado: "Analisado pela IA",
  entidade: "Pessoa",
  identificador: "Cita",
  pendente: "Falta",
  apagado: "Apagado no aparelho",
  so_miniatura: "Só miniatura do backup",
  fontes: "Fonte",
  pastas: "Pasta",
  duplicatas: "Entre fontes",
  combinado: "Combinado",
  rostos: "Rosto",
  e_rostos: "Rosto",
  // Os de E e NÃO entram no filtro do campo (ver ``porCampo``); o rótulo é o mesmo.
  e_na_imagem: "Na imagem",
  nao_na_imagem: "Na imagem",
  e_tipo_imagem: "Tipo de imagem",
  nao_tipo_imagem: "Tipo de imagem",
  e_categoria: "Categoria",
  nao_categoria: "Categoria",
  e_tag: "Marcador",
  nao_tag: "Marcador",
  e_lugar_reconhecido: "Lugar reconhecido na imagem",
  nao_lugar_reconhecido: "Lugar reconhecido na imagem",
  nao_itens: "Item",
};

const ETAPA_PENDENTE: Record<string, string> = {
  transcricao: "transcrição",
  midia: "texto das mídias",
  texto_imagens: "texto das imagens (OCR)",
  texto_documentos: "texto dos documentos (PDF)",
  fala_videos: "fala dos vídeos",
  descricao: "descrição por IA",
  classificacao: "classificação",
};

// Nomes de conversas e remetentes vistos no funil da página Análise (a URL só leva a chave).
const VISTOS = new Map<string, string>();

export function lembrarRotulos(chave: keyof Filtros, contagens: { valor: string; rotulo?: string | null }[]) {
  for (const c of contagens) if (c.rotulo) VISTOS.set(`${chave}:${c.valor}`, c.rotulo);
}

const visto = (chave: keyof Filtros, v: string) => VISTOS.get(`${chave}:${v}`);

/** Valor do filtro como o analista lê (nomes de contas, fontes, tipos…), não como vai na URL. */
export function useNomeFiltro() {
  const { data: meta } = useMeta();
  const { porId: fontePorId } = useFontes();
  const nome = (k: keyof Filtros, v: string): string => {
    const campo = campoDe(k);
    if (campo !== k) return nome(campo, v);
    if (k === "combinado") {
      const g = lerCombinado(v);
      return g ? descrever(g, (b) => nomeBloco(b)) : "ilegível";
    }
    if (k === "contas")
      return v
        .split(",")
        .map((id) => meta?.contas.find((c) => String(c.id) === id)?.rotulo || meta?.contas.find((c) => String(c.id) === id)?.telefone || id)
        .join(", ");
    if (k === "conversas")
      return v
        .split(",")
        .map((id) => visto(k, id) ?? `#${id}`)
        .join(", ");
    if (k === "remetentes")
      return v
        .split(",")
        .map((r) => visto(k, r) ?? (r === "titular" ? "titular da conta" : r.split("@")[0]))
        .join(" ou ");
    if (k === "conteudo")
      return v
        .split(",")
        .map((t) => CONTEUDO[t] ?? t)
        .join(" ou ");
    if (k === "itens")
      return v
        .split(",")
        .map((t) => TIPO_ITEM[t] ?? t)
        .join(" ou ");
    if (k === "tipos")
      return v
        .split(",")
        .map((t) => TIPO_CONVERSA[t] ?? t)
        .join(" ou ");
    if (k === "status")
      return v
        .split(",")
        .map((s) => STATUS[s as keyof typeof STATUS] ?? s)
        .join(" ou ");
    if (k === "relevancia_min") return RELEVANCIA[Number(v)];
    if (k === "dia_semana")
      return v
        .split(",")
        .map((d) => DIAS_CURTOS[Number(d)])
        .join(", ");
    if (
      k === "verificado" ||
      k === "espelhado" ||
      k === "com_midia" ||
      k === "transcricao_manual" ||
      k === "compartilhado" ||
      k === "lugar_consultado" ||
      k === "com_lugar_reconhecido" ||
      k === "apagado" ||
      k === "so_miniatura" ||
      k === "fora_da_triagem" ||
      k === "localizado"
    )
      return v === "true" ? "sim" : "não";
    if (k === "com_remetente" || k === "com_tag" || k === "com_relevancia") return v === "true" ? "sim" : "não";
    if (k === "na_imagem")
      return v
        .split(",")
        .map((c) => CATEGORIA_IMAGEM[c] ?? c)
        .join(" ou ");
    if (k === "tipo_imagem")
      return v
        .split(",")
        .map((t) => TIPO_IMAGEM[t] ?? t)
        .join(" ou ");
    if (k === "possivel_menor")
      return v
        .split(",")
        .map((c) => PRIORIDADE_REVISAO[c] ?? c)
        .join(" ou ");
    if (k === "categoria_gmail") return v.split(",").join(" ou ");
    if (k === "lugar_reconhecido") return v.split(",").map(nomeDoLugar).join(" ou ");
    if (k === "atividade")
      return v
        .split(",")
        .map((g) => GRUPO_ATIVIDADE[g] ?? g)
        .join(" ou ");
    if (k === "voz_remetente") return v === "diverge" ? "voz diferente" : "mesma voz";
    if (k === "de" || k === "ate") return v.split("-").reverse().join("/");
    if (k === "hora_de" || k === "hora_ate") return `${v}h`;
    if (k === "rotina") return lerRotina(v).map(rotuloRetangulo).join(" + ");
    if (k === "dur_min" || k === "dur_max") return `${v}s`;
    if (k === "sha256") return v.slice(0, 12) + "…";
    if (k === "llm_rel_min") return RELEVANCIA[Number(v)];
    if (k === "categoria") return v.split(",").map(rotuloChave).join(" ou ");
    if (k === "triagem")
      return v
        .split(",")
        .map((t) => TRIAGEM[t as keyof typeof TRIAGEM] ?? t)
        .join(" ou ");
    if (k === "tag") return v.split(",").join(" ou ");
    if (k === "rostos")
      return v
        .split(",")
        .map((id) => `busca #${id}`)
        .join(" ou ");
    if (k === "analisado") return v === "true" ? "sim" : "não";
    if (k === "entidade") return `#${v}`;
    if (k === "identificador") return identificadorLegivel(v);
    if (k === "pendente") return ETAPA_PENDENTE[v] ?? v;
    if (k === "fontes")
      return v
        .split(",")
        .map((id) => nomeFonte(fontePorId.get(Number(id)), Number(id)))
        .join(", ");
    if (k === "pastas")
      return lerPastas(v)
        .map((m) => {
          const ultima = m.pasta.split("/").at(-2);
          return `${nomeFonte(fontePorId.get(m.fonte), m.fonte)}${ultima ? ` › ${ultima}` : ""}${m.so ? " (só a pasta)" : ""}`;
        })
        .join(" ou ");
    if (k === "duplicatas") return v === "so" ? "só as repetidas" : "todas as cópias";
    return v;
  };
  // Bloco sem rótulo: os filtros dele, como nos chips ("Marcador pix · Dia sáb").
  const nomeBloco = (b: Bloco): string =>
    porCampo(Object.keys(b.f) as (keyof Filtros)[])
      .map((k) => `${ROTULOS_FILTRO[k] ?? k} ${frase(nome, k, b.f as Filtros)}`)
      .join(" · ");
  return nome;
}

/** O filtro de um campo por extenso: "(A ou B) e C, exceto D". Campo sem marcação por valor: o valor dele. */
export function frase(nome: (k: keyof Filtros, v: string) => string, k: keyof Filtros, f: Filtros): string {
  if (!ehMarcavel(k)) return nome(k, f[k] ?? "");
  const { ou, e, nao } = estadosDe(f, k);
  const ouTexto = ou.length ? nome(k, ou.join(",")) : "";
  const partes = [ouTexto && ou.length > 1 && e.length ? `(${ouTexto})` : ouTexto, ...e.map((v) => nome(k, v))].filter(Boolean);
  const sim = partes.join(" e ");
  if (!nao.length) return sim;
  const fora = `exceto ${nao.map((v) => nome(k, v)).join(" e ")}`;
  return sim ? `${sim}, ${fora}` : fora;
}
