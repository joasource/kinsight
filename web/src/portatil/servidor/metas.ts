// `/meta`, `/fontes` e `/marcadores` do pacote: o que a Análise lê ao abrir (listas de contas, fontes e marcadores, contagens
// do caso). Calculado sobre a tabela; o que o pacote não grava (caminho da fonte, hash da extração, aparelho) vem nulo.

import type { Fonte, ListaMarcadores, Meta } from "@/api/types";
import type { MetaExplorador, TabelaExplorador } from "../listas";
import { conteudoDoItem } from "./conteudo";
import { idDaFonte, rotulosDeFonte } from "./ids";
import { transcricaoEscrita } from "./transcricoesLocais";
import { comentarioLocal, marcadoresLocais, nomesAnalistaVisiveis, tagsEfetivas, tecla } from "./revisaoLocal";

/** Fuso do caso: o pacote grava as datas já no fuso do caso (`dataLocal`); o padrão do kinsight é o que vale se não vier. */
const FUSO = "America/Sao_Paulo";

function contar<T extends string | number>(valores: Iterable<T>): Record<string, number> {
  const r: Record<string, number> = {};
  for (const v of valores) r[String(v)] = (r[String(v)] ?? 0) + 1;
  return r;
}

export function metaDoCaso(t: TabelaExplorador, meta: MetaExplorador, caso: string): Meta {
  const porConta = contar(t.conta.filter((c): c is number => c != null));
  const porFonte = contar(t.fonte.map((c) => c ?? 0));
  const datas = t.ts.filter(Boolean);
  const dsFonte = (i: number) => ({
    id: idDaFonte(meta, i),
    tipo: "pacote",
    rotulo: rotulos[i],
    // o pacote leva o rótulo gravado (as entregas não usam o nome curto da interface)
    rotulo_curto: rotulos[i],
    rotulo_detalhe: null,
    caminho: "",
    itens: porFonte[i] ?? 0,
    fora_em: null,
  });
  const rotulos = rotulosDeFonte(meta);
  const apagados = t.apag.filter(Boolean).length;
  return {
    caso,
    slug: "pacote",
    timezone: FUSO,
    contas: meta.contas.map((rotulo, i) => ({
      id: i + 1,
      numero: rotulo,
      email: null,
      codigo: null,
      rotulo,
      notas: null,
      app: null,
      nome: null,
      n: porConta[i] ?? 0,
      telefone: null,
      fontes: [...new Set(t.conta.flatMap((c, k) => (c === i ? [idDaFonte(meta, t.fonte[k])] : [])))].sort((a, b) => a - b),
    })),
    tags: [...nomesAnalistaVisiveis(meta), ...marcadoresLocais().map((m) => m.nome)],
    periodo: { de: datas[0] ?? null, ate: datas.length ? datas[datas.length - 1] : null },
    fontes: rotulos.map((_, i) => dsFonte(i)),
    fontes_fora: [],
    total: t.n,
    conteudos: contar(t.id.map((_, i) => conteudoDoItem(t, meta, i))),
    acervos: {}, // o pacote não tem a página Conversas: o bloco "Também no caso" não existe aqui
    tipos_item: (() => {
      const c = contar(t.tipo.flatMap((k) => (k == null ? [] : [meta.tipos[k]])));
      const ma = t.ma.filter(Boolean).length;
      if (ma) c.midia_ausente = ma;
      return c;
    })(),
    com_midia: meta.com_midia,
    voz_remetente: {},
    tipos_conversa: contar(t.tconv.flatMap((k) => (k == null ? [] : [meta.tconvs[k]]))),
    status: contar(t.stm.flatMap((k) => (k == null ? [] : [meta.status[k]]))),
    apagados,
    transcricoes_manuais: t.id.filter((id, i) => t.tipo[i] != null && transcricaoEscrita(id) !== null).length,
    so_miniatura: t.smb.filter(Boolean).length,
    busca_significado: false, // o pacote não leva os vetores de significado: a busca é só por palavras
  };
}

/** Fonte de conta (retorno da Apple ou do Google): a interface troca "aparelho" por "conta". As demais seguem como "pacote". */
const DE_CONTA = ["apple_telematico", "google_telematico"];

export function fontesDoCaso(t: TabelaExplorador, meta: MetaExplorador, geradoEm: string, doPacote: { id: number; tipo: string }[] = []): Fonte[] {
  const tipos = new Map(doPacote.filter((f) => DE_CONTA.includes(f.tipo)).map((f) => [f.id, f.tipo]));
  const porFonte = contar(t.fonte.map((c) => c ?? 0));
  return rotulosDeFonte(meta).map((rotulo, i) => {
    const da = (k: number) => (t.fonte[k] ?? 0) === i;
    const datas = t.ts.filter((_, k) => da(k) && t.ts[k]);
    return {
      id: idDaFonte(meta, i),
      tipo: tipos.get(idDaFonte(meta, i)) ?? "pacote",
      rotulo,
      rotulo_curto: rotulo,
      rotulo_detalhe: null,
      caminho: "",
      sha256: null,
      tamanho: null,
      pasta_audios: null,
      parametros: {},
      itens: porFonte[i] ?? 0,
      importado_em: geradoEm,
      importado_por: null,
      atualizado_em: null,
      fora_em: null,
      fora_por: null,
      fora_motivo: null,
      n: porFonte[i] ?? 0,
      localizados: null,
      hash_ok: null,
      hash_divergente: null,
      contas: new Set(t.conta.filter((_, k) => da(k) && t.conta[k] != null)).size,
      conversas: new Set(t.conv.filter((_, k) => da(k))).size,
      inicio: datas[0] ?? null,
      fim: datas.length ? datas[datas.length - 1] : null,
      duplicatas: null,
      conversas_ligadas: 0,
    };
  });
}

export function marcadoresDoCaso(t: TabelaExplorador, meta: MetaExplorador): ListaMarcadores {
  const n = contar(Array.from({ length: t.n }, (_, i) => tagsEfetivas(t, meta, i)).flat());
  const visiveis = new Set(nomesAnalistaVisiveis(meta));
  return {
    marcadores: [
      ...meta.marcadores.flatMap((nome, i) =>
        visiveis.has(nome)
          ? [
              {
                nome,
                cor: meta.marcadores_info[i]?.cor ?? "#808080",
                comentario: meta.marcadores_info[i]?.comentario ?? null,
                tecla: null,
                n: n[nome] ?? 0,
              },
            ]
          : [],
      ),
      // Os do leitor, depois dos do analista, com a tecla pela ordem entre eles.
      ...marcadoresLocais().map((m) => ({ nome: m.nome, cor: m.cor, comentario: comentarioLocal(m), tecla: tecla(m.nome), n: n[m.nome] ?? 0 })),
    ],
    paleta: meta.marcadores_paleta,
  };
}

/** `/caso`: só o que a Análise lê da configuração (as categorias da triagem). O briefing e o resto são do caso, não do pacote. */
export function casoDoPacote(meta: MetaExplorador, nome: string) {
  return { slug: "pacote", nome, acesso: "leitura", config: { categorias: meta.cats.map((chave) => ({ chave, descricao: "" })) } };
}
