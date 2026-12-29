import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import type { Facetas, NaImagem } from "@/api/types";
import { chavesDoCampo, type Estado, estadosDe, type Filtros, type Marcavel, MARCAVEIS, marcarEstado } from "@/lib/filtros";
import { CATEGORIA_IMAGEM, CONTEUDO, DIAS_CURTOS, RELEVANCIA, STATUS, TIPO_CONVERSA, TIPO_IMAGEM, TIPO_ITEM } from "@/lib/format";
import { useFontes } from "@/lib/fontes";
import { rotuloChave, TRIAGEM, useCategorias } from "@/lib/llm";
import { Campo, Faixa, juntarLista, lerLista, ListaMarcar, type Opcao, Opcoes } from "./FiltroCampos";
import { usePC } from "@/lib/celular";
import { useMeta } from "./Layout";

export type SecaoFiltro = { titulo: string; chaves: (keyof Filtros)[]; campos: React.ReactNode };

/** Campos do painel contados sobre o resultado atual (GET /audios/facetas; o nome é o parâmetro da URL). */
const CONTADOS = [
  "conteudo",
  "itens",
  "tipos",
  "origem",
  "apagado",
  "so_miniatura",
  "dia_semana",
  "relevancia_min",
  "verificado",
  "tag",
  "analisado",
  "llm_rel_min",
  "triagem",
  "fora_da_triagem",
  "categoria",
  "na_imagem",
  "tipo_imagem",
  "categoria_gmail",
  "status",
  "com_midia",
  "transcricao_manual",
  "compartilhado",
  "voz_remetente",
  "espelhado",
];

/** Os campos do painel "Filtros" da barra, agrupados por assunto. A barra usa com os filtros da URL; o editor do
 *  filtro combinado, com os de um bloco. ``aberto``: só então busca o que a IA de visão viu no caso. ``contar``:
 *  cada opção mostra quantos itens do resultado atual ela tem (cada campo contado sem o próprio filtro, como as
 *  listas da Análise); sem ela, os números são do caso todo. */
export function useSecoesFiltro(filtros: Filtros, set: (p: Partial<Filtros>) => void, aberto: boolean, contar = false): SecaoFiltro[] {
  const { data: meta } = useMeta();
  const { lista: categorias, descricao } = useCategorias();
  const { varias: variasFontes } = useFontes();
  // Contagem do caso todo (não do recorte): só para saber o que existe e quanto.
  const naImagem = useQuery({
    queryKey: ["na-imagem"],
    queryFn: () => api.get<NaImagem>("/audios/na-imagem"),
    enabled: aberto,
    staleTime: 60_000,
  });
  // Sem filtros: só para saber se há imagem descrita no caso (a contagem abaixo não roda no filtro combinado).
  const tiposImagem = useQuery({
    queryKey: ["audios", "tipos-imagem"],
    queryFn: () => api.get<Facetas>("/audios/facetas", { campos: "tipo_imagem" }),
    enabled: aberto,
    staleTime: 60_000,
  });
  const imagemDoCaso = new Map(tiposImagem.data?.campos.tipo_imagem?.map((c) => [c.valor, c.n]));
  const fq = useQuery({
    queryKey: ["audios", "facetas", filtros, CONTADOS],
    queryFn: () => api.get<Facetas>("/audios/facetas", { ...filtros, campos: CONTADOS.join(",") }),
    enabled: aberto && contar,
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });
  /** Itens do resultado com ``v`` no campo ``k``; sem a contagem (ainda carregando, ou no filtro combinado), o
   *  número do caso todo que a opção já tinha (``doCaso``), quando há. */
  const n = (k: string, v: string, doCaso?: number) => {
    const l = fq.data?.campos[k];
    return l ? (l.find((c) => c.valor === v)?.n ?? 0) : doCaso;
  };
  /** Relevância "esta ou maior": soma os níveis de cima. */
  const nMin = (k: string, i: number) => fq.data?.campos[k]?.filter((c) => Number(c.valor) >= i).reduce((s, c) => s + c.n, 0);

  const lista = (k: keyof Filtros) => lerLista(filtros[k]);
  const marcar = (k: keyof Filtros) => (v: string[]) => set({ [k]: juntarLista(v) });
  const vazio = (k: keyof Filtros, texto = "todos") => (filtros[k] ? undefined : texto);
  /** OU, E e NÃO por valor (ver ``MARCAVEIS``). */
  const estados = (k: Marcavel) => {
    const { e, nao } = estadosDe(filtros, k);
    return { e: MARCAVEIS[k].e ? e : undefined, nao, onMarcar: (v: string, s: Estado) => set(marcarEstado(filtros, k, v, s)) };
  };
  const usa = (k: Marcavel) => chavesDoCampo(k).some((c) => filtros[c]);
  const vazioM = (k: Marcavel, texto = "todos") => (usa(k) ? undefined : texto);
  const marcados = (k: Marcavel) => Object.values(estadosDe(filtros, k)).flat();
  // Campos que só valem para alguns tipos de item somem quando esses tipos não estão marcados (a não ser que já
  // estejam em uso, para poder tirá-los).
  const tiposMarcados = lista("itens");
  const paraTipos = (...ts: string[]) => !tiposMarcados.length || ts.some((t) => tiposMarcados.includes(t));
  const pc = usePC(); // o celular não ganha o campo (só se já houver filtro, para poder tirá-lo)
  const conteudos = Object.entries(meta?.conteudos ?? {}).sort(([a], [b]) => Object.keys(CONTEUDO).indexOf(a) - Object.keys(CONTEUDO).indexOf(b));
  const tiposItem = Object.entries(meta?.tipos_item ?? {}).sort(([a], [b]) => Number(a === "midia_ausente") - Number(b === "midia_ausente"));
  const tiposConversa = Object.entries(meta?.tipos_conversa ?? {});
  const statusCaso = Object.entries(meta?.status ?? {});
  const relevancias = (k: string, texto: (r: string) => string): Opcao[] => RELEVANCIA.map((r, i) => ({ v: String(i), rotulo: texto(r), n: nMin(k, i) }));
  const simNaoN = (k: string, sim: string, nao: string, simDoCaso?: number): Opcao[] => [
    { v: "true", rotulo: sim, n: n(k, "true", simDoCaso) },
    { v: "false", rotulo: nao, n: n(k, "false") },
  ];
  const mostrar = {
    conteudo: (pc && conteudos.length > 1) || !!filtros.conteudo,
    itens: tiposItem.length > 1 || usa("itens"),
    tipos: tiposConversa.length > 1 || !!filtros.tipos,
    apagado: !!meta?.apagados || !!filtros.apagado,
    so_miniatura: !!meta?.so_miniatura || !!filtros.so_miniatura,
    na_imagem: (paraTipos("imagem", "video") && !!naImagem.data?.categorias.length) || usa("na_imagem"),
    tipo_imagem: !!imagemDoCaso.size || usa("tipo_imagem"),
    status: (paraTipos("audio", "video") && statusCaso.length > 0) || !!filtros.status,
    duracao: paraTipos("audio", "video", "ligacao") || !!filtros.dur_min || !!filtros.dur_max,
    com_midia: (paraTipos("imagem", "video", "documento") && !!meta?.com_midia) || !!filtros.com_midia,
    transcricao_manual: (paraTipos("audio", "video") && !!meta?.transcricoes_manuais) || !!filtros.transcricao_manual,
    voz: (paraTipos("audio") && Object.keys(meta?.voz_remetente ?? {}).length > 0) || !!filtros.voz_remetente,
    tag: !!meta?.tags.length || usa("tag"),
    gmail: !!meta?.emails_gmail || !!filtros.categoria_gmail,
    compartilhado: !!meta?.arquivos_compartilhados || !!filtros.compartilhado,
  };
  return [
    {
      titulo: "O quê",
      chaves: ["conteudo", "itens", "nao_itens", "tipos", "origem", "apagado", "so_miniatura", "categoria_gmail", "compartilhado"],
      campos: (
        <>
          {mostrar.conteudo && (
            <Campo rotulo="Conteúdo" dica="Natureza do item: conversa, e-mail, arquivos, atividade…" vazio={vazio("conteudo")}>
              <Opcoes
                opcoes={conteudos.map(([k, c]) => ({ v: k, rotulo: CONTEUDO[k] ?? k, n: n("conteudo", k, c) }))}
                valor={lista("conteudo")}
                onChange={marcar("conteudo")}
              />
            </Campo>
          )}
          {mostrar.itens && (
            <Campo rotulo="Tipo de item" vazio={vazioM("itens")}>
              <Opcoes
                estados={estados("itens")}
                opcoes={tiposItem.map(([k, c]) => ({ v: k, rotulo: TIPO_ITEM[k] ?? k, n: n("itens", k, c) }))}
                valor={lista("itens")}
                onChange={marcar("itens")}
              />
            </Campo>
          )}
          {mostrar.tipos && (
            <Campo rotulo="Tipo de conversa" vazio={vazio("tipos")}>
              <Opcoes
                opcoes={(tiposConversa.length ? tiposConversa : Object.keys(TIPO_CONVERSA).map((k) => [k, undefined] as const)).map(([k, c]) => ({
                  v: k,
                  rotulo: TIPO_CONVERSA[k] ?? k,
                  n: n("tipos", k, c),
                }))}
                valor={lista("tipos")}
                onChange={marcar("tipos")}
              />
            </Campo>
          )}
          {mostrar.gmail && (
            <Campo rotulo="E-mail (Gmail)" dica="Categoria dada pelo Gmail, ou os e-mails enviados pelo titular" vazio={vazio("categoria_gmail")}>
              <Opcoes
                opcoes={["Pessoal", "Enviados", "Atualizações", "Promoções", "Social", "Fóruns", "Compras"].map((c) => ({
                  v: c,
                  rotulo: c,
                  n: c === "Enviados" ? undefined : n("categoria_gmail", c),
                }))}
                valor={lista("categoria_gmail")}
                onChange={marcar("categoria_gmail")}
              />
            </Campo>
          )}
          {mostrar.compartilhado && (
            <Campo rotulo="Google Drive" dica="Link público, ou compartilhado com pessoas ou grupos além do dono" vazio={vazio("compartilhado")}>
              <Opcoes
                opcoes={[{ v: "true", rotulo: "Compartilhados", n: meta?.arquivos_compartilhados ?? undefined }]}
                valor={lista("compartilhado")}
                onChange={marcar("compartilhado")}
              />
            </Campo>
          )}
          <Campo rotulo="Origem do arquivo" vazio={vazio("origem", "todas")}>
            <Opcoes
              opcoes={[
                { v: "midia", rotulo: "Mídia de conversa", n: n("origem", "midia") },
                { v: "export_zip", rotulo: "Exportação .zip", n: n("origem", "export_zip") },
                { v: "avulso", rotulo: "Avulso", n: n("origem", "avulso") },
              ]}
              valor={lista("origem")}
              onChange={marcar("origem")}
            />
          </Campo>
          {mostrar.apagado && (
            <Campo rotulo="Apagado no aparelho" dica="Recuperado pela extração depois de apagado" vazio={vazio("apagado")}>
              <Opcoes
                unico
                opcoes={simNaoN("apagado", "Só os apagados", "Só os não apagados", meta?.apagados)}
                valor={lista("apagado")}
                onChange={marcar("apagado")}
              />
            </Campo>
          )}
          {mostrar.so_miniatura && (
            <Campo
              rotulo="Miniatura do backup"
              dica="Imagens de que só a miniatura veio no backup do WhatsApp (a mídia não está lá)"
              vazio={vazio("so_miniatura")}
            >
              <Opcoes
                unico
                opcoes={simNaoN("so_miniatura", "Só as miniaturas", "Sem as miniaturas", meta?.so_miniatura)}
                valor={lista("so_miniatura")}
                onChange={marcar("so_miniatura")}
              />
            </Campo>
          )}
        </>
      ),
    },
    {
      titulo: "Quando",
      chaves: ["dia_semana", "hora_de", "hora_ate"],
      campos: (
        <>
          <Campo rotulo="Dia da semana" vazio={vazio("dia_semana")}>
            <Opcoes
              opcoes={DIAS_CURTOS.map((d, i) => ({ v: String(i), rotulo: d, n: n("dia_semana", String(i)) }))}
              valor={lista("dia_semana")}
              onChange={(v) => set({ dia_semana: juntarLista(v.sort()) })}
            />
          </Campo>
          <Campo
            rotulo="Hora local"
            dica="Hora cheia, no fuso do caso; de 22 a 5 vira a meia-noite (22h às 5h59)"
            vazio={!filtros.hora_de && !filtros.hora_ate ? "qualquer" : undefined}
          >
            <Faixa
              min={0}
              max={23}
              phDe="0 h"
              phAte="23 h"
              de={filtros.hora_de}
              ate={filtros.hora_ate}
              onDe={(v) => set({ hora_de: v })}
              onAte={(v) => set({ hora_ate: v })}
            />
          </Campo>
        </>
      ),
    },
    {
      titulo: "Minha análise",
      chaves: ["relevancia_min", "verificado", "tag", "e_tag", "nao_tag"],
      campos: (
        <>
          <Campo rotulo="Minha relevância" dica="A relevância que o analista deu ao item: esta ou maior" vazio={vazio("relevancia_min", "qualquer")}>
            <Opcoes
              unico
              opcoes={relevancias("relevancia_min", (r) => (r === "Alta" ? r : `${r} ou mais`))}
              valor={lista("relevancia_min")}
              onChange={marcar("relevancia_min")}
            />
          </Campo>
          <Campo rotulo="Verificado" vazio={vazio("verificado")}>
            <Opcoes unico opcoes={simNaoN("verificado", "Verificados", "Não verificados")} valor={lista("verificado")} onChange={marcar("verificado")} />
          </Campo>
          {mostrar.tag && (
            <Campo rotulo="Marcador" dica="Clique: qualquer um deles; E: tem que ter; ⊘: não pode ter" vazio={vazioM("tag", "todas")}>
              <ListaMarcar
                estados={estados("tag")}
                buscar="Procurar marcador"
                opcoes={(meta?.tags ?? []).map((t) => ({ v: t, rotulo: t, n: n("tag", t) }))}
                valor={lista("tag")}
                onChange={marcar("tag")}
              />
            </Campo>
          )}
        </>
      ),
    },
    {
      titulo: "Análise da IA",
      chaves: [
        "triagem",
        "llm_rel_min",
        "categoria",
        "e_categoria",
        "nao_categoria",
        "na_imagem",
        "e_na_imagem",
        "nao_na_imagem",
        "tipo_imagem",
        "e_tipo_imagem",
        "nao_tipo_imagem",
        "fora_da_triagem",
        "analisado",
      ],
      campos: (
        <>
          <Campo rotulo="Analisado pela IA" vazio={vazio("analisado")}>
            <Opcoes unico opcoes={simNaoN("analisado", "Já analisados", "Ainda sem análise")} valor={lista("analisado")} onChange={marcar("analisado")} />
          </Campo>
          <Campo rotulo="Relevância da IA" dica="A relevância que a IA deu ao item: esta ou maior" vazio={vazio("llm_rel_min", "qualquer")}>
            <Opcoes
              unico
              opcoes={relevancias("llm_rel_min", (r) => (r === "Alta" ? r : `${r} ou mais`))}
              valor={lista("llm_rel_min")}
              onChange={marcar("llm_rel_min")}
            />
          </Campo>
          <Campo
            rotulo="Decisão na Triagem"
            dica="O que o analista decidiu sobre a sugestão da IA (Pendente: ainda não decidiu)"
            vazio={vazio("triagem", "todas")}
          >
            <Opcoes
              opcoes={Object.entries(TRIAGEM).map(([k, v]) => ({ v: k, rotulo: v, n: n("triagem", k) }))}
              valor={lista("triagem")}
              onChange={marcar("triagem")}
            />
          </Campo>
          <Campo
            rotulo="Fora da Triagem"
            dica="Itens que a Triagem não mostra: ainda sem análise de texto ou com relevância baixa ou nenhuma"
            vazio={vazio("fora_da_triagem")}
          >
            <Opcoes
              unico
              opcoes={[{ v: "true", rotulo: "Só os que a Triagem não mostra", n: n("fora_da_triagem", "true") }]}
              valor={lista("fora_da_triagem")}
              onChange={marcar("fora_da_triagem")}
            />
          </Campo>
          <Campo rotulo="Categoria" dica="Clique: qualquer uma delas; E: tem que ter; ⊘: não pode ter" vazio={vazioM("categoria", "todas")}>
            <ListaMarcar
              estados={estados("categoria")}
              buscar="Procurar categoria"
              opcoes={categorias.map((c) => ({ v: c.chave, rotulo: rotuloChave(c.chave), dica: descricao(c.chave), n: n("categoria", c.chave) }))}
              valor={lista("categoria")}
              onChange={marcar("categoria")}
            />
          </Campo>
          {mostrar.na_imagem && (
            <Campo
              rotulo="Na imagem"
              dica="O que a IA de visão descreveu nas fotos e vídeos (sugestão da IA, a conferir). Clique: qualquer um; E: tem que ter; ⊘: não pode ter"
              vazio={vazioM("na_imagem")}
            >
              <Opcoes
                estados={estados("na_imagem")}
                opcoes={[
                  ...(naImagem.data?.categorias ?? []).map((c) => ({
                    v: c.categoria,
                    rotulo: CATEGORIA_IMAGEM[c.categoria] ?? c.categoria,
                    n: n("na_imagem", c.categoria, c.n),
                  })),
                  ...marcados("na_imagem")
                    .filter((c) => !naImagem.data?.categorias.some((x) => x.categoria === c))
                    .map((c) => ({ v: c, rotulo: CATEGORIA_IMAGEM[c] ?? c })),
                ]}
                valor={lista("na_imagem")}
                onChange={marcar("na_imagem")}
              />
            </Campo>
          )}
          {mostrar.tipo_imagem && (
            <Campo
              rotulo="Tipo de imagem"
              dica="Como a IA de visão classificou a imagem (sugestão, a conferir). Uma imagem pode estar em dois tipos: o print de um comprovante é comprovante e captura de tela. Só imagens já descritas; vídeos em geral ficam de fora. Clique: qualquer um; E: tem que ter; ⊘: não pode ter"
              vazio={vazioM("tipo_imagem")}
            >
              <Opcoes
                estados={estados("tipo_imagem")}
                opcoes={Object.entries(TIPO_IMAGEM)
                  .filter(([v]) => imagemDoCaso.has(v) || marcados("tipo_imagem").includes(v))
                  .map(([v, rotulo]) => ({ v, rotulo, n: n("tipo_imagem", v, imagemDoCaso.get(v)) }))}
                valor={lista("tipo_imagem")}
                onChange={marcar("tipo_imagem")}
              />
            </Campo>
          )}
        </>
      ),
    },
    {
      titulo: "Processamento",
      chaves: ["status", "com_midia", "transcricao_manual", "voz_remetente", "dur_min", "dur_max"],
      campos: (
        <>
          {mostrar.status && (
            <Campo rotulo="Transcrição" vazio={vazio("status", "todas")}>
              <Opcoes
                opcoes={[
                  ...statusCaso.map(([k, c]) => ({ v: k, rotulo: STATUS[k as keyof typeof STATUS] ?? k, n: n("status", k, c) })),
                  ...lista("status")
                    .filter((k) => !(meta?.status ?? {})[k])
                    .map((k) => ({ v: k, rotulo: STATUS[k as keyof typeof STATUS] ?? k })),
                ]}
                valor={lista("status")}
                onChange={marcar("status")}
              />
            </Campo>
          )}
          {mostrar.transcricao_manual && (
            <Campo
              rotulo="Transcrição manual"
              dica="Áudios e vídeos cuja transcrição foi escrita ou corrigida pelo analista"
              vazio={vazio("transcricao_manual")}
            >
              <Opcoes
                unico
                opcoes={simNaoN("transcricao_manual", "Com transcrição manual", "Só a automática", meta?.transcricoes_manuais)}
                valor={lista("transcricao_manual")}
                onChange={marcar("transcricao_manual")}
              />
            </Campo>
          )}
          {mostrar.com_midia && (
            <Campo rotulo="Texto das mídias" dica="Texto lido das imagens, documentos e vídeos anexados" vazio={vazio("com_midia")}>
              <Opcoes
                unico
                opcoes={simNaoN("com_midia", "Com texto extraído", "Sem texto extraído", meta?.com_midia)}
                valor={lista("com_midia")}
                onChange={marcar("com_midia")}
              />
            </Campo>
          )}
          {mostrar.voz && (
            <Campo
              rotulo="Voz × remetente"
              dica="Áudios originais cuja voz é (ou não é) a da maioria dos áudios que o remetente enviou (encaminhados não entram)"
              vazio={vazio("voz_remetente")}
            >
              <Opcoes
                unico
                opcoes={[
                  { v: "diverge", rotulo: "Voz diferente da do remetente", n: n("voz_remetente", "diverge", meta?.voz_remetente.diverge ?? 0) },
                  { v: "confere", rotulo: "Voz do remetente", n: n("voz_remetente", "confere", meta?.voz_remetente.confere ?? 0) },
                ]}
                valor={lista("voz_remetente")}
                onChange={marcar("voz_remetente")}
              />
            </Campo>
          )}
          {mostrar.duracao && (
            <Campo rotulo="Duração (segundos)" dica="Áudios, vídeos e ligações" vazio={!filtros.dur_min && !filtros.dur_max ? "qualquer" : undefined}>
              <Faixa
                min={0}
                phDe="0"
                phAte="sem limite"
                de={filtros.dur_min}
                ate={filtros.dur_max}
                onDe={(v) => set({ dur_min: v })}
                onAte={(v) => set({ dur_max: v })}
              />
            </Campo>
          )}
        </>
      ),
    },
    {
      titulo: "Repetições",
      chaves: ["espelhado", "duplicatas"],
      campos: (
        <>
          <Campo
            rotulo="Encaminhado / espelho"
            dica="O mesmo arquivo aparece mais de uma vez no aparelho (encaminhado ou em várias conversas)"
            vazio={vazio("espelhado")}
          >
            <Opcoes unico opcoes={simNaoN("espelhado", "Só os que se repetem", "Só os únicos")} valor={lista("espelhado")} onChange={marcar("espelhado")} />
          </Campo>
          {variasFontes && (
            <Campo rotulo="Repetido entre fontes" dica="A mesma mensagem registrada por mais de um aparelho (fonte)">
              <Opcoes
                unico
                opcoes={[
                  { v: "", rotulo: "Mostrar uma vez" },
                  { v: "todas", rotulo: "Todas as cópias" },
                  { v: "so", rotulo: "Só as cópias" },
                ]}
                valor={lista("duplicatas")}
                onChange={marcar("duplicatas")}
              />
            </Campo>
          )}
        </>
      ),
    },
  ];
}
