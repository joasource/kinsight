// Administração → Produtos: tudo o que o programa gerou e sabe refazer, com quanto há de cada um. Zerar exige o
// modo administrador e passa pelo registro de operações (instantâneo + desfazer).

import { useQuery } from "@tanstack/react-query";
import { Eraser, RotateCcw, Trash2 } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import type { ContagensProdutos, PaginaDados as Pagina } from "@/api/types";
import { Carregando, Vazio } from "@/components/ui";
import { num } from "@/lib/format";
import { useConfirmar } from "./admin/confirmar";

type Linha = Pagina["linhas"][number];
type Confirmar = ReturnType<typeof useConfirmar>["abrir"];

const DECISOES: { tabela: string; rotulo: string }[] = [
  { tabela: "entidade_ids", rotulo: "Identificadores de pessoas" },
  { tabela: "resolucoes", rotulo: "Resoluções de identidade" },
  { tabela: "voz_sugestoes", rotulo: "Sugestões de voz" },
  { tabela: "rosto_sugestoes", rotulo: "Sugestões de rosto" },
  { tabela: "fatos", rotulo: "Fatos da síntese" },
  { tabela: "fios", rotulo: "Fios (pendências das conversas)" },
  { tabela: "rede_relacoes", rotulo: "Relações da Rede" },
  { tabela: "rede_papeis", rotulo: "Papéis da Rede" },
  { tabela: "glossario", rotulo: "Termos do glossário" },
];

const TIPOS_MIDIA = [
  { tipo: "ocr", rotulo: "Texto nas imagens" },
  { tipo: "documento", rotulo: "Texto dos documentos" },
  { tipo: "fala", rotulo: "Fala dos vídeos" },
  { tipo: "descricao", rotulo: "Descrição por IA" },
];

const onde = (c: string) => (c ? `da conversa #${c}` : "de todo o caso");
const escopo = (c: string) => ({ conversa_id: c ? Number(c) : null });

function Grupo({ titulo, children }: { titulo: string; children: ReactNode }) {
  return (
    <section className="space-y-2">
      <h2 className="label">{titulo}</h2>
      <div className="grid gap-4 lg:grid-cols-2">{children}</div>
    </section>
  );
}

function Cartao({
  titulo,
  sub,
  quanto,
  refazer,
  children,
}: {
  titulo: string;
  sub: string;
  quanto?: string;
  refazer?: { rotulo: string; para: string };
  children: ReactNode;
}) {
  return (
    <div className="card flex flex-col p-4" data-produto={titulo}>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div className="font-medium">{titulo}</div>
        {quanto && <div className="text-xs tabular-nums text-muted">{quanto}</div>}
      </div>
      <div className="mb-3 mt-0.5 text-xs text-muted">{sub}</div>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
      {refazer && (
        <div className="mt-3 text-xs text-faint">
          Refazer em{" "}
          <Link className="underline" to={refazer.para}>
            {refazer.rotulo}
          </Link>
        </div>
      )}
    </div>
  );
}

function CampoConversa({ valor, onChange }: { valor: string; onChange: (v: string) => void }) {
  return (
    <input
      className="input w-52 py-1 text-xs"
      placeholder="conversa nº (ou tudo)"
      value={valor}
      onChange={(e) => onChange(e.target.value.replace(/\D/g, ""))}
    />
  );
}

function Opcao({ marcada, onChange, children }: { marcada: boolean; onChange: (v: boolean) => void; children: ReactNode }) {
  return (
    <label className="flex items-center gap-1.5 text-xs text-muted">
      <input type="checkbox" checked={marcada} onChange={(e) => onChange(e.target.checked)} />
      {children}
    </label>
  );
}

function Zerar({ rotulo, desligado, onClick }: { rotulo: string; desligado?: boolean; onClick: () => void }) {
  return (
    <button className="btn text-xs text-danger" disabled={desligado} onClick={onClick}>
      <Eraser className="size-3.5" /> {rotulo}
    </button>
  );
}

/** Vetores são grandes: avisa quanto o desfazer vai ocupar, para o analista escolher "sem rastro" se quiser. */
function TamanhoDesfazer({ mb }: { mb: number }) {
  if (!mb) return null;
  return (
    <>
      Guardar o desfazer ocupa cerca de {num(mb)} MB (no caso inteiro), além do backup do caso; <b>sem rastro</b> não ocupa e não se desfaz.
    </>
  );
}

const CENTRAL = { rotulo: "Central de processamento", para: "/processamento" };

/** Cartões que têm escolha de conversa: a contagem é a do caso, então com conversa o botão fica sempre ligado. */
function Cartoes({ c, abrir }: { c: ContagensProdutos; abrir: Confirmar }) {
  const [conv, setConv] = useState<Record<string, string>>({});
  const [tipos, setTipos] = useState<Set<string>>(new Set(TIPOS_MIDIA.map((t) => t.tipo)));
  const [comVetores, setComVetores] = useState(false);
  const [comDeteccao, setComDeteccao] = useState(false);
  const [comRevisadas, setComRevisadas] = useState(false);
  const conversa = (k: string) => conv[k] ?? "";
  const campo = (k: string) => <CampoConversa valor={conversa(k)} onChange={(v) => setConv((x) => ({ ...x, [k]: v }))} />;

  /** Zerar com escopo: no caso inteiro pede para digitar "zerar". */
  const porEscopo = (k: string, p: { titulo: string; texto: ReactNode; botao: string; rota: string; msg: string; corpo?: Record<string, unknown> }) =>
    abrir({
      ...p,
      titulo: `${p.titulo} ${onde(conversa(k))}`,
      perigo: true,
      digitar: conversa(k) ? undefined : "zerar",
      corpo: { ...escopo(conversa(k)), ...p.corpo },
    });
  const doCaso = (p: { titulo: string; texto: ReactNode; botao: string; rota: string; msg: string; corpo?: Record<string, unknown> }) =>
    abrir({ ...p, perigo: true, digitar: "zerar" });

  const nMidia = TIPOS_MIDIA.filter((t) => tipos.has(t.tipo)).reduce((s, t) => s + (c.midia[t.tipo] ?? 0), 0);

  return (
    <>
      <Grupo titulo="Texto lido das mídias">
        <Cartao
          titulo="Transcrições por IA"
          sub="Transcrições dos áudios feitas pelo Whisper. O áudio volta ao texto da fonte ou fica pendente. As da fonte e as do analista ficam."
          quanto={`${num(c.transcricoes)} transcrições`}
          refazer={CENTRAL}
        >
          {campo("transcricoes")}
          <Zerar
            rotulo="Zerar transcrições"
            desligado={!conversa("transcricoes") && !c.transcricoes}
            onClick={() =>
              porEscopo("transcricoes", {
                titulo: "Zerar as transcrições por IA",
                texto: <>Apaga as transcrições automáticas. As usadas em avaliações às cegas ficam.</>,
                botao: "Zerar transcrições",
                rota: "/admin/produtos/transcricoes/zerar",
                msg: "Transcrições zeradas.",
              })
            }
          />
        </Cartao>

        <Cartao
          titulo="Texto das mídias"
          sub="OCR, texto de documentos, fala dos vídeos e descrição por IA, inclusive as tentativas com falha. Correções do analista ficam."
          quanto={`${num(nMidia)} leituras marcadas`}
          refazer={CENTRAL}
        >
          <div className="grid w-full gap-1 sm:grid-cols-2">
            {TIPOS_MIDIA.map((t) => (
              <Opcao
                key={t.tipo}
                marcada={tipos.has(t.tipo)}
                onChange={(v) =>
                  setTipos((s) => {
                    const n = new Set(s);
                    if (v) n.add(t.tipo);
                    else n.delete(t.tipo);
                    return n;
                  })
                }
              >
                {t.rotulo} ({num(c.midia[t.tipo] ?? 0)})
              </Opcao>
            ))}
          </div>
          {campo("midia")}
          <Zerar
            rotulo="Zerar texto das mídias"
            desligado={!tipos.size || (!conversa("midia") && !nMidia)}
            onClick={() =>
              porEscopo("midia", {
                titulo: "Zerar o texto das mídias",
                texto: (
                  <>
                    Apaga:{" "}
                    {TIPOS_MIDIA.filter((t) => tipos.has(t.tipo))
                      .map((t) => t.rotulo.toLowerCase())
                      .join(", ")}
                    . A busca deixa de achar esse texto.
                  </>
                ),
                botao: "Zerar texto",
                rota: "/admin/produtos/midia/zerar",
                corpo: { tipos: [...tipos].sort() },
                msg: "Texto das mídias zerado.",
              })
            }
          />
        </Cartao>
      </Grupo>

      <Grupo titulo="Análise e sugestões da IA">
        <Cartao
          titulo="Análise por IA"
          sub="Itens (resumo, relevância, categorias), menções, memória das conversas e blocos."
          quanto={`${num(c.analise)} itens`}
          refazer={CENTRAL}
        >
          {campo("analise")}
          <Zerar
            rotulo="Zerar análise"
            desligado={!conversa("analise") && !c.analise}
            onClick={() =>
              porEscopo("analise", {
                titulo: "Zerar a análise por IA",
                texto: (
                  <>
                    Apaga o resultado da IA {onde(conversa("analise"))}.{" "}
                    {conversa("analise") ? "O histórico das execuções fica." : "As execuções também saem do histórico."}
                  </>
                ),
                botao: "Zerar análise",
                rota: "/admin/produtos/analise/zerar",
                msg: "Análise por IA zerada.",
              })
            }
          />
        </Cartao>

        <Cartao
          titulo="Síntese"
          sub="Fatos, dossiês e fios; no caso inteiro, também os temas e o cache de pedidos à IA."
          quanto={`${num(c.sintese)} registros`}
          refazer={CENTRAL}
        >
          {campo("sintese")}
          <Zerar
            rotulo="Zerar síntese"
            desligado={!conversa("sintese") && !c.sintese}
            onClick={() =>
              porEscopo("sintese", {
                titulo: "Zerar a síntese",
                texto: <>Apaga a síntese {onde(conversa("sintese"))}, inclusive fatos e fios já decididos pelo analista.</>,
                botao: "Zerar síntese",
                rota: "/admin/produtos/sintese/zerar",
                msg: "Síntese zerada.",
              })
            }
          />
        </Cartao>

        <Cartao
          titulo="Identificação de pessoas"
          sub="Sugestões de pessoas e de vínculos ainda não decididas (regra e IA) e o cache dos pedidos. O que o analista confirmou fica."
          quanto={`${num(c.identificacao)} sugestões`}
          refazer={{ rotulo: "Pessoas", para: "/pessoas" }}
        >
          <Zerar
            rotulo="Zerar sugestões"
            desligado={!c.identificacao}
            onClick={() =>
              doCaso({
                titulo: "Zerar as sugestões de identificação",
                texto: <>Apaga as sugestões pendentes e as respostas guardadas da IA.</>,
                botao: "Zerar sugestões",
                rota: "/admin/produtos/identificacao/zerar",
                msg: "Sugestões zeradas.",
              })
            }
          />
        </Cartao>

        <Cartao
          titulo="Rede: relações e papéis"
          sub="O que a IA descreveu sobre os vínculos e sobre o papel de cada participante. As visões salvas ficam."
          quanto={`${num(c.rede)} sugestões · ${num(c.rede_revisadas)} revisadas`}
          refazer={{ rotulo: "Rede", para: "/rede" }}
        >
          <Opcao marcada={comRevisadas} onChange={setComRevisadas}>
            também as confirmadas e descartadas
          </Opcao>
          <Zerar
            rotulo="Zerar Rede da IA"
            desligado={!(c.rede + (comRevisadas ? c.rede_revisadas : 0))}
            onClick={() =>
              doCaso({
                titulo: "Zerar as relações e papéis da Rede",
                texto: <>Apaga o que a IA escreveu{comRevisadas ? ", inclusive o que o analista já revisou" : " e ainda não foi revisado"}.</>,
                botao: "Zerar Rede",
                rota: "/admin/produtos/rede/zerar",
                corpo: { com_revisadas: comRevisadas },
                msg: "Rede da IA zerada.",
              })
            }
          />
        </Cartao>

        <Cartao
          titulo="Pergunte à IA"
          sub="Perguntas feitas e respostas guardadas. A que estiver sendo respondida fica."
          quanto={`${num(c.perguntas)} perguntas`}
        >
          <Zerar
            rotulo="Apagar perguntas"
            desligado={!c.perguntas}
            onClick={() =>
              doCaso({
                titulo: "Apagar as perguntas à IA",
                texto: <>Apaga o histórico de perguntas e respostas do caso.</>,
                botao: "Apagar perguntas",
                rota: "/admin/produtos/perguntas/apagar",
                msg: "Perguntas apagadas.",
              })
            }
          />
        </Cartao>

        <Cartao
          titulo="Calibração e glossário"
          sub="Experimentos de calibração e termos do glossário só sugeridos. Amostras revisadas e termos confirmados ficam."
          quanto={`${num(c.calibracao)} registros`}
          refazer={{ rotulo: "Calibração", para: "/calibracao" }}
        >
          <Zerar
            rotulo="Zerar calibração"
            desligado={!c.calibracao}
            onClick={() =>
              doCaso({
                titulo: "Zerar a calibração da IA",
                texto: <>Apaga os experimentos terminados e os termos sugeridos.</>,
                botao: "Zerar calibração",
                rota: "/admin/produtos/calibracao/zerar",
                msg: "Calibração zerada.",
              })
            }
          />
        </Cartao>
      </Grupo>

      <Grupo titulo="Índices, vozes, rostos e vídeos">
        <Cartao titulo="Busca por significado" sub="O índice (vetores) usado na busca semântica." quanto={`${num(c.busca)} itens indexados`} refazer={CENTRAL}>
          {campo("busca")}
          <Zerar
            rotulo="Zerar índice"
            desligado={!conversa("busca") && !c.busca}
            onClick={() =>
              porEscopo("busca", {
                titulo: "Zerar o índice de busca",
                texto: (
                  <>
                    A busca por significado deixa de achar os itens até indexar de novo. <TamanhoDesfazer mb={c.busca_mb} />
                  </>
                ),
                botao: "Zerar índice",
                rota: "/admin/produtos/busca/zerar",
                msg: "Índice de busca zerado.",
              })
            }
          />
        </Cartao>

        <Cartao
          titulo="Identificadores citados"
          sub="Telefones, CPF/CNPJ, placas e chaves achados no texto. O que o analista decidiu sobre eles fica."
          quanto={`${num(c.identificadores)} citações`}
          refazer={CENTRAL}
        >
          {campo("identificadores")}
          <Zerar
            rotulo="Zerar identificadores"
            desligado={!conversa("identificadores") && !c.identificadores}
            onClick={() =>
              porEscopo("identificadores", {
                titulo: "Zerar os identificadores citados",
                texto: <>Apaga as citações; a extração lê tudo de novo.</>,
                botao: "Zerar identificadores",
                rota: "/admin/produtos/identificadores/zerar",
                msg: "Identificadores zerados.",
              })
            }
          />
        </Cartao>

        <Cartao
          titulo="Vozes"
          sub="Vozes, vínculos com os áudios, exclusões, separações e sugestões (inclusive as confirmadas)."
          quanto={`${num(c.vozes)} áudios em vozes · ${num(c.impressoes_voz)} impressões`}
          refazer={CENTRAL}
        >
          <Opcao marcada={comVetores} onChange={setComVetores}>
            também as impressões de voz (recalcular leva horas)
          </Opcao>
          <Zerar
            rotulo="Zerar vozes"
            desligado={!(c.vozes + (comVetores ? c.impressoes_voz : 0))}
            onClick={() =>
              doCaso({
                titulo: "Zerar o agrupamento de vozes",
                texto: <>Apaga todas as vozes e o que o analista decidiu sobre elas{comVetores ? ", e as impressões de voz de cada áudio" : ""}.</>,
                botao: "Zerar vozes",
                rota: "/admin/produtos/vozes/zerar",
                corpo: { com_vetores: comVetores },
                msg: "Vozes zeradas.",
              })
            }
          />
        </Cartao>

        <Cartao
          titulo="Rostos"
          sub="Grupos de rostos e o que o analista decidiu sobre eles. As fotos usadas em buscas ficam."
          quanto={`${num(c.rostos_agrupados)} agrupados · ${num(c.rostos_detectados)} detectados`}
          refazer={CENTRAL}
        >
          <Opcao marcada={comDeteccao} onChange={setComDeteccao}>
            também os rostos detectados e recortes ({num(c.rostos_marcados)} com marca do analista)
          </Opcao>
          <Zerar
            rotulo="Zerar rostos"
            desligado={!(c.rostos_agrupados + (comDeteccao ? c.rostos_detectados : 0))}
            onClick={() =>
              doCaso({
                titulo: comDeteccao ? "Zerar os rostos detectados" : "Zerar o agrupamento de rostos",
                texto: comDeteccao ? (
                  <>
                    Apaga os grupos, os rostos detectados, os recortes e as {num(c.rostos_marcados)} marcas do analista. <TamanhoDesfazer mb={c.rostos_mb} />
                  </>
                ) : (
                  <>Apaga os grupos e as decisões sobre eles; os rostos detectados ficam.</>
                ),
                botao: "Zerar rostos",
                rota: "/admin/produtos/rostos/zerar",
                corpo: { com_deteccao: comDeteccao },
                msg: "Rostos zerados.",
              })
            }
          />
        </Cartao>

        <Cartao
          titulo="Cópias de vídeo para o navegador"
          sub="Cópias H.264 dos vídeos que o navegador não toca. O original não muda e a cópia é refeita ao abrir."
          quanto={`${num(c.videos)} vídeos examinados`}
          refazer={CENTRAL}
        >
          <Zerar
            rotulo="Zerar cópias"
            desligado={!c.videos}
            onClick={() =>
              doCaso({
                titulo: "Zerar as cópias de vídeo",
                texto: <>Apaga as cópias geradas e o exame de cada vídeo.</>,
                botao: "Zerar cópias",
                rota: "/admin/produtos/videos/zerar",
                msg: "Cópias de vídeo zeradas.",
              })
            }
          />
        </Cartao>
      </Grupo>

      <Grupo titulo="Decisões do analista">
        <Cartao titulo="Reabrir decisões" sub="Volta confirmações e descartes a pendentes (a sugestão continua lá).">
          {DECISOES.map((d) => (
            <button
              key={d.tabela}
              className="btn text-xs"
              disabled={!c.decisoes[d.tabela]}
              onClick={() =>
                abrir({
                  titulo: `Reabrir: ${d.rotulo.toLowerCase()}`,
                  texto: <>Todas as decisões já tomadas em “{d.rotulo}” voltam a pendentes. Para reabrir só algumas, use a aba Dados.</>,
                  botao: "Reabrir decisões",
                  rota: `/admin/produtos/decisoes/${d.tabela}/reabrir`,
                  msg: "Decisões reabertas.",
                })
              }
            >
              <RotateCcw className="size-3.5" /> {d.rotulo} ({num(c.decisoes[d.tabela] ?? 0)})
            </button>
          ))}
        </Cartao>
      </Grupo>
    </>
  );
}

export function ProdutosTab() {
  const { abrir, modal } = useConfirmar();
  const [comResultados, setComResultados] = useState(false);
  const contagens = useQuery({ queryKey: ["admin-dados", "contagens"], queryFn: () => api.get<ContagensProdutos>("/admin/produtos/contagens") });
  const analises = useQuery({ queryKey: ["admin-dados", "analises"], queryFn: () => api.get<Pagina>("/admin/dados/analises", { limit: 200 }) });
  const pix = useQuery({ queryKey: ["admin-dados", "pix_importacoes"], queryFn: () => api.get<Pagina>("/admin/dados/pix_importacoes", { limit: 200 }) });

  return (
    <div className="space-y-4">
      <div className="text-xs text-muted">
        Apaga ou reabre o que o programa produziu. O acervo que veio nas fontes (mensagens, áudios, arquivos, transcrições da própria fonte) não é tocado; o que
        sair pode ser refeito rodando a tarefa de novo, e cada ação pode ser desfeita em Operações.
      </div>
      {contagens.data ? <Cartoes c={contagens.data} abrir={abrir} /> : <Carregando />}

      <div className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-3 border-b border-border px-4 py-2.5">
          <div className="font-medium">Execuções da análise por IA</div>
          <div className="ml-auto">
            <Opcao marcada={comResultados} onChange={setComResultados}>
              apagar também os resultados gravados pela execução
            </Opcao>
          </div>
        </div>
        {analises.isLoading ? (
          <Carregando />
        ) : !analises.data?.linhas.length ? (
          <Vazio titulo="Nenhuma execução registrada" />
        ) : (
          <TabelaSimples
            linhas={analises.data.linhas}
            colunas={["id", "iniciado_em", "estado", "modelo", "blocos", "blocos_falha"]}
            acao={(l) =>
              abrir({
                titulo: `Apagar a execução #${l.id}`,
                texto: comResultados ? (
                  <>Apaga a execução e os itens, menções e memórias que ela gravou (o que outra execução regravou depois fica).</>
                ) : (
                  <>Apaga só o registro da execução e seus blocos; os resultados ficam, sem a referência.</>
                ),
                botao: "Apagar execução",
                perigo: true,
                rota: `/admin/produtos/analises/${l.id}/apagar`,
                corpo: { com_resultados: comResultados },
                msg: `Execução #${l.id} apagada.`,
              })
            }
          />
        )}
      </div>

      <div className="card overflow-hidden">
        <div className="border-b border-border px-4 py-2.5 font-medium">Importações de consultas PIX</div>
        {pix.isLoading ? (
          <Carregando />
        ) : !pix.data?.linhas.length ? (
          <Vazio titulo="Nenhuma consulta PIX importada" />
        ) : (
          <TabelaSimples
            linhas={pix.data.linhas}
            colunas={["id", "arquivo", "registros", "importado_em", "importado_por"]}
            acao={(l) =>
              abrir({
                titulo: `Desfazer a importação PIX #${l.id}`,
                texto: (
                  <>
                    As chaves de <span className="font-mono">{String(l.arquivo)}</span> saem, e a titularidade passa a vir só das outras importações. Titulares
                    já escolhidos e sugestões aceitas não mudam.
                  </>
                ),
                botao: "Desfazer importação",
                perigo: true,
                rota: `/admin/produtos/pix/importacoes/${l.id}/apagar`,
                msg: `Importação PIX #${l.id} desfeita.`,
              })
            }
          />
        )}
      </div>
      {modal}
    </div>
  );
}

function TabelaSimples({ linhas, colunas, acao }: { linhas: Linha[]; colunas: string[]; acao: (l: Linha) => void }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="bg-surface-2/60 text-left">
          <tr className="[&>th]:label [&>th]:px-3 [&>th]:py-2">
            {colunas.map((c) => (
              <th key={c}>{c}</th>
            ))}
            <th />
          </tr>
        </thead>
        <tbody>
          {linhas.map((l, i) => (
            <tr key={i} className="border-t border-border/60 [&>td]:px-3 [&>td]:py-1.5">
              {colunas.map((c) => (
                <td key={c} className="max-w-72 truncate font-mono text-xs">
                  {l[c] == null ? "" : String(l[c])}
                </td>
              ))}
              <td className="text-right">
                <button className="btn btn-ghost text-xs text-danger" title="Apagar" onClick={() => acao(l)}>
                  <Trash2 className="size-3.5" />
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
