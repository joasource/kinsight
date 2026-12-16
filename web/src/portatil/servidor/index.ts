// O "servidor no navegador" da Análise (seção 22.2): responde, sobre a tabela do pacote, os pontos de leitura que a página
// `pages/Analise.tsx` pede à API. O adaptador (`adaptador.ts`) só decide se o caminho é daqui; a semântica mora neste pacote
// de módulos, em funções puras (tabela, query → resposta), cada uma com seu teste e conferida contra o contrato da API.

import { carregar } from "../adaptador";
import { alvoDasMarcas } from "../emails";
import { lerManifesto } from "../manifesto";
import { contagemDoCombinado, filtrosProntos } from "./combinado";
import { CombinadoInvalido } from "./filtros";
import { facetasDoFiltro, naImagemDoFiltro } from "./facetas";
import { detalheDoItem, idsDoFiltro, paginaDeItens, posicaoNoFiltro } from "./itens";
import { casoDoPacote, fontesDoCaso, marcadoresDoCaso, metaDoCaso } from "./metas";
import { FUSO_PADRAO } from "./fuso";
import { linhaDoTempoDoFiltro, momentoDoItem, rotinaDoFiltro } from "./visuais";
import { ARQUIVO_AUSENTE, enderecoDoPacote, extracoesDoAnexo, instalarRoteadorDeMidia, usarTabela } from "./midia";
import { aplicarLote, aplicarMarcadores, apagarMarcadorLocal, criarMarcadorLocal, editarMarcadorLocal } from "./revisaoLocal";
import { prepararMascaras } from "./mascaras";
import { carregarTabela } from "./tabela";

export interface Resposta {
  corpo: unknown;
  status?: number;
}

const CAMINHOS = [
  "/audios",
  "/audios/ids",
  "/audios/posicao",
  "/audios/facetas",
  "/audios/na-imagem",
  "/audios/combinado",
  "/audios/filtros-prontos",
  "/audios/rotina",
  "/audios/linha-tempo",
  "/momento",
  "/meta",
  "/fontes",
  "/marcadores",
  "/caso",
];

/** Resposta do servidor emulado ao pedido, ou `undefined` quando o caminho não é dele (segue o adaptador). O filtro combinado
 * inválido é 422, como no servidor. */
export async function responderAnalise(caminho: string, q: URLSearchParams): Promise<Resposta | undefined> {
  const detalhe = /^\/audios\/(\d+)$/.exec(caminho);
  const parecidos = /^\/audios\/(\d+)\/parecidos$/.test(caminho);
  const doItem = /^\/identificadores\/item\/(\d+)$/.test(caminho);
  const extracoes = /^\/anexos\/(-?\d+)\/extracoes$/.exec(caminho);
  const daLinha = /^\/rostos\/anexo\/-(\d+)$/.exec(caminho);
  // A interface pergunta como tocar antes de desenhar o <video>. No pacote não há o que preparar: o endereço do arquivo já
  // vira o da cópia H.264, quando ela foi, ou o do original.
  const video = /^\/anexos\/(-?\d+)\/video$/.exec(caminho);
  if (video) return { corpo: { situacao: enderecoDoPacote(`/api/anexos/${video[1]}/arquivo`) === ARQUIVO_AUSENTE ? "sem_arquivo" : "original" } };
  if (daLinha) {
    const { meta, t } = await carregarTabela();
    const item = await detalheDoItem(t, meta, Number(daLinha[1]));
    return { corpo: await juntarRostos(item?.anexos ?? [], lerRostosDoAnexo) };
  }
  const rostosDoAnexo = caminho.startsWith("/rostos/anexo/");
  // Com a camada biometria_grupos o pacote leva os rostos dos anexos (fatias sob demanda): quem tem a chave responde; o resto, vazio.
  if (rostosDoAnexo && (caminho in (window.K?.dados ?? {}) || window.K?.carga?.[caminho])) return undefined;
  const vazias = ["/tarefas", "/rostos/anexo/", "/llm/itens/"].some((p) => caminho.startsWith(p));
  if (!CAMINHOS.includes(caminho) && !detalhe && !parecidos && !doItem && !extracoes && !vazias) return undefined;
  // Páginas da interface que o pacote não tem por trás: as listas vêm vazias, sem fingir (tarefas, versões da IA, rostos por anexo).
  if (extracoes) return { corpo: extracoesDoAnexo(Number(extracoes[1])) };
  if (caminho === "/tarefas" || caminho.endsWith("/versoes")) return { corpo: [] };
  if (rostosDoAnexo)
    return { corpo: { exame: null, rostos: [], aviso: "Este pacote não leva os rostos deste anexo; a página Vozes e rostos traz as pessoas confirmadas." } };
  // O pacote não leva o índice de significado (vizinhos por embeddings) nem, ainda, os identificadores de cada item: a resposta diz isso.
  if (parecidos)
    return { corpo: { indice: false, mensagem: "Este pacote não leva o índice de significado, então não há itens parecidos para mostrar.", itens: [] } };
  if (doItem) return { corpo: { lido: false, identificadores: [], itens: [], cortado: false } };
  try {
    return await responder(caminho, q, detalhe);
  } catch (e) {
    if (e instanceof CombinadoInvalido) return { corpo: { detail: e.message }, status: 422 };
    throw e;
  }
}

type RostosGravados = { exame: unknown; rostos: unknown[]; aviso: string };

async function lerRostosDoAnexo(id: number): Promise<RostosGravados | null> {
  const chave = `/rostos/anexo/${id}`;
  const dados = window.K?.dados ?? {};
  return chave in dados || (await carregar(chave)) ? (dados[chave] as RostosGravados) : null;
}

/** Os rostos de uma linha da lista. Na tabela e na galeria o anexo da linha é inventado (id = -item, ver `anexoDaTabela`), mas os rostos
 * estão gravados pelo id do anexo de verdade: junta os das imagens e vídeos do item. */
export async function juntarRostos(anexos: { id: number; tipo: string }[], ler: (id: number) => Promise<RostosGravados | null>): Promise<RostosGravados> {
  const achados = (await Promise.all(anexos.filter((a) => a.id > 0 && (a.tipo === "imagem" || a.tipo === "video")).map((a) => ler(a.id)))).filter(
    (r): r is RostosGravados => !!r,
  );
  return { exame: achados.find((r) => r.exame)?.exame ?? null, rostos: achados.flatMap((r) => r.rostos), aviso: achados[0]?.aviso ?? "" };
}

async function responder(caminho: string, q: URLSearchParams, detalhe: RegExpExecArray | null): Promise<Resposta> {
  const { meta, t } = await carregarTabela();
  usarTabela(t);
  instalarRoteadorDeMidia();
  if (caminho.startsWith("/audios")) await prepararMascaras(q, t, meta); // texto, pessoa, identificador e hash vêm de fatias
  const m = lerManifesto();
  switch (caminho) {
    case "/audios":
      return { corpo: paginaDeItens(t, meta, q) };
    case "/audios/ids":
      return { corpo: idsDoFiltro(t, meta, q) };
    case "/audios/posicao":
      return { corpo: posicaoNoFiltro(t, meta, q) };
    case "/audios/facetas":
      return { corpo: facetasDoFiltro(t, meta, q) };
    case "/audios/na-imagem":
      return { corpo: naImagemDoFiltro(t, meta, q) };
    case "/audios/combinado":
      if (!q.get("combinado")) return { corpo: { detail: "Falta o filtro combinado." }, status: 422 };
      return { corpo: contagemDoCombinado(t, meta, q) };
    case "/audios/filtros-prontos":
      return { corpo: filtrosProntos(t, meta) };
    case "/audios/rotina":
      return { corpo: rotinaDoFiltro(t, meta, q) };
    case "/audios/linha-tempo":
      return { corpo: linhaDoTempoDoFiltro(t, meta, q, FUSO_PADRAO) };
    case "/momento":
      return momentoDoItem(t, meta, q);
    case "/meta":
      return { corpo: metaDoCaso(t, meta, m?.caso ?? "") };
    case "/fontes":
      return { corpo: fontesDoCaso(t, meta, m?.gerado_em ?? "", m?.fontes) };
    case "/caso":
      return { corpo: casoDoPacote(meta, m?.caso ?? "") };
    case "/marcadores":
      return { corpo: marcadoresDoCaso(t, meta) };
  }
  const d = await detalheDoItem(t, meta, Number(detalhe![1]));
  return d ? { corpo: d } : { corpo: { detail: "Item não encontrado." }, status: 404 };
}

/** As escritas que a Análise faz e o pacote guarda só no navegador do leitor (`revisaoLocal.ts`): a relevância e o verificado dele, os
 * marcadores dele e pô-los ou tirá-los dos itens. Outra escrita não é daqui (`undefined`: o adaptador recusa, o pacote é somente leitura). */
export async function responderEscritaAnalise(metodo: string, caminho: string, corpo: Record<string, unknown>): Promise<Resposta | undefined> {
  const marcador = /^\/marcadores\/(.+)$/.exec(caminho);
  const rota = `${metodo} ${marcador && marcador[1] !== "aplicar" ? "/marcadores/{}" : caminho}`;
  if (!["POST /audios/lote", "POST /marcadores/aplicar", "POST /marcadores", "PATCH /marcadores/{}", "DELETE /marcadores/{}"].includes(rota)) return undefined;
  const { meta, t } = await alvoDasMarcas({ carregar }); // pacote só de e-mails não tem a tabela do Explorador
  const nome = marcador ? decodeURIComponent(marcador[1]) : "";
  const r =
    rota === "POST /audios/lote"
      ? aplicarLote(t, meta, corpo)
      : rota === "POST /marcadores/aplicar"
        ? aplicarMarcadores(t, meta, corpo as Parameters<typeof aplicarMarcadores>[2])
        : rota === "POST /marcadores"
          ? criarMarcadorLocal(meta, corpo)
          : rota === "PATCH /marcadores/{}"
            ? editarMarcadorLocal(t, meta, nome, corpo)
            : apagarMarcadorLocal(t, meta, nome);
  return "erro" in r ? { corpo: { detail: r.erro }, status: r.status } : { corpo: r.ok };
}
