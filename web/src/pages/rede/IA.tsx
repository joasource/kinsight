import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Globe, RotateCcw, Route, Sparkles, TriangleAlert, X } from "lucide-react";
import { type ReactNode, useState } from "react";
import { Link } from "react-router-dom";
import { api, previaDe } from "@/api/client";
import type { CandidatoPapel, ComunidadeRede, EntradaRelacao, EstadoIA, ItemRefRede, ListaRedeIA, PapelRede, Previas, RelacaoRede, Tarefa } from "@/api/types";
import { Carregando, Erro, useToast } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { emPacote } from "@/lib/pacote";
import { data as dataCurta, dataHora, num } from "@/lib/format";
import { paramContas, useEscolhaRede } from "./Aparelhos";

export const NATUREZA: Record<string, string> = {
  familiar: "Familiar",
  afetiva: "Afetiva",
  comercial: "Comercial",
  financeira: "Financeira",
  trabalho: "Trabalho / hierarquia",
  coordenacao: "Coordenação de atividade",
  social: "Social",
  indeterminada: "Indeterminada",
};

export const PAPEL: Record<string, string> = {
  lideranca: "Liderança / coordenação",
  operador_financeiro: "Operador financeiro",
  interposta_pessoa: "Interposta pessoa (laranja)",
  intermediario: "Intermediário / elo",
  executor: "Executor / operacional",
  fornecedor: "Fornecedor",
  cliente: "Cliente / comprador",
  circulo_pessoal: "Círculo pessoal",
  prestador: "Prestador de serviço / profissional",
  contato_eventual: "Contato eventual",
  outro: "Outro",
};

const CONFIANCA: Record<string, string> = { baixa: "confiança baixa", media: "confiança média", alta: "confiança alta" };
export const ESTADO: Record<EstadoIA, { rotulo: string; classe: string }> = {
  sugestao: { rotulo: "sugestão da IA, não revisada", classe: "text-warn" },
  confirmado: { rotulo: "confirmado pelo analista", classe: "text-ok" },
  descartado: { rotulo: "descartado pelo analista", classe: "text-faint line-through" },
};

const minutos = (s: number) => (s < 90 ? `${s} s` : `${Math.round(s / 60)} min`);

/** Os itens que sustentam uma afirmação, como chips que abrem o item na conversa. */
function Refs({ ids, itens }: { ids: number[]; itens: Record<string, ItemRefRede> }) {
  if (!ids.length) return null;
  return (
    <span className="ml-1 inline-flex flex-wrap gap-0.5 align-middle">
      {ids.map((id) => {
        const it = itens[String(id)];
        return it?.conversa_id ? (
          <Link
            key={id}
            to={`/conversas/${it.conversa_id}?audio=${id}`}
            className="chip px-1 py-0 font-mono text-[0.625rem] hover:border-accent"
            title={`${dataHora(it.ts_local)} · ${it.conversa ?? ""}\n${it.texto ?? ""}`}
          >
            #{id}
          </Link>
        ) : (
          <span key={id} className="chip px-1 py-0 font-mono text-[0.625rem] text-faint">
            #{id}
          </span>
        );
      })}
    </span>
  );
}

function SemFonte() {
  return (
    <span className="chip ml-1 px-1 py-0 text-[0.625rem] text-danger" title="A IA não apontou nenhum item válido para isto: confira antes de usar">
      sem item de apoio
    </span>
  );
}

/** Pede a prévia da tarefa e, confirmada, a lança. */
export function GerarIA({ parametros: pedido, rotulo, desabilitado }: { parametros: Record<string, unknown>; rotulo: string; desabilitado?: string | null }) {
  const toast = useToast();
  // A tarefa monta a mesma rede da página: aparelhos juntos e o estado escolhido de cada conta.
  const { juntar, contas } = useEscolhaRede();
  const parametros = { juntar, contas, ...pedido };
  const [previa, setPrevia] = useState<Previas["rede_ia"] | null>(null);
  const pedir = useMutation({
    mutationFn: () => previaDe("rede_ia", parametros),
    onSuccess: setPrevia,
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const lancar = useMutation({
    mutationFn: () => api.post<Tarefa>("/tarefas", { operacao: "rede_ia", parametros }),
    onSuccess: (t) => {
      setPrevia(null);
      toast(`Tarefa #${t.id} na fila: o resultado aparece aqui quando terminar.`, "ok");
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  if (desabilitado) return <div className="text-xs text-faint">{desabilitado}</div>;
  if (!previa)
    return (
      <button type="button" className="btn w-full justify-center" disabled={pedir.isPending} onClick={() => pedir.mutate()}>
        <Sparkles className="size-4" /> {pedir.isPending ? "Conferindo…" : rotulo}
      </button>
    );
  const chamadas = previa.chamadas_relacao + previa.chamadas_papel;
  return (
    <div className="space-y-2 rounded-lg border border-border p-2.5 text-xs">
      <div>
        {previa.pares > 0 && (
          <div>
            {num(previa.pares)} relacionamento(s) · {num(previa.itens)} itens a ler
            {previa.amostras > 0 && ` (${previa.amostras} como amostra: itens demais)`}
            {previa.sem_material > 0 && ` · ${previa.sem_material} sem itens para ler`}
          </div>
        )}
        {previa.pessoas > 0 && <div>Papel provável de {num(previa.pessoas)} pessoa(s)</div>}
        <div className="text-muted">
          {num(chamadas)} chamada(s) à IA · ~{minutos(previa.segundos)} (o que não mudou é reaproveitado)
        </div>
      </div>
      {previa.remoto && (
        <div className="flex items-start gap-1.5 text-warn">
          <Globe className="mt-0.5 size-3.5 shrink-0" /> O perfil do caso é externo: o conteúdo dos itens sai da máquina.
        </div>
      )}
      <div className="flex gap-1.5">
        <button type="button" className="btn btn-primary flex-1 justify-center" disabled={lancar.isPending || chamadas === 0} onClick={() => lancar.mutate()}>
          <Sparkles className="size-4" /> Iniciar
        </button>
        <button type="button" className="btn" onClick={() => setPrevia(null)}>
          Cancelar
        </button>
      </div>
    </div>
  );
}

/** Confirmar, descartar ou voltar a sugestão, com nota (sem auditoria: escolha de análise). */
export function Revisao({
  estado,
  nota,
  revisadoPor,
  revisadoEm,
  onSalvar,
  salvando,
}: {
  estado: EstadoIA;
  nota: string | null;
  revisadoPor: string | null;
  revisadoEm: string | null;
  onSalvar: (estado: EstadoIA, nota: string | null) => void;
  salvando: boolean;
}) {
  const { podeEditar } = useAuth();
  const [texto, setTexto] = useState(nota ?? "");
  return (
    <div className="mt-3 space-y-1.5 border-t border-border pt-2">
      <div className={`text-xs ${ESTADO[estado].classe}`}>
        {ESTADO[estado].rotulo}
        {revisadoPor && (
          <span className="text-faint">
            {" "}
            · {revisadoPor} em {dataHora(revisadoEm)}
          </span>
        )}
      </div>
      {podeEditar ? (
        <>
          <textarea
            className="input min-h-14 w-full text-sm"
            placeholder="Nota do analista (opcional)"
            value={texto}
            onChange={(e) => setTexto(e.target.value)}
          />
          <div className="flex flex-wrap gap-1">
            <button type="button" className="btn text-ok" disabled={salvando} onClick={() => onSalvar("confirmado", texto)}>
              <Check className="size-4" /> Confirmar
            </button>
            <button type="button" className="btn text-danger" disabled={salvando} onClick={() => onSalvar("descartado", texto)}>
              <X className="size-4" /> Descartar
            </button>
            {estado !== "sugestao" && (
              <button type="button" className="btn" disabled={salvando} onClick={() => onSalvar("sugestao", texto)} title="Volta a ser sugestão não revisada">
                <RotateCcw className="size-4" />
              </button>
            )}
          </div>
        </>
      ) : (
        nota && <div className="text-sm text-muted">{nota}</div>
      )}
    </div>
  );
}

function Lista({ titulo, entradas, itens, data }: { titulo: string; entradas: EntradaRelacao[]; itens: Record<string, ItemRefRede>; data?: boolean }) {
  if (!entradas.length) return null;
  return (
    <div className="mt-2.5">
      <div className="label mb-1">{titulo}</div>
      <ul className="space-y-1 text-sm">
        {entradas.map((e, i) => (
          <li key={i} className="leading-snug">
            {data && <span className="mr-1 font-mono text-[0.6875rem] text-faint">{e.data ? dataCurta(e.data) : "sem data"}</span>}
            {e.texto}
            <Refs ids={e.itens} itens={itens} />
            {e.sem_fonte && <SemFonte />}
          </li>
        ))}
      </ul>
    </div>
  );
}

function AvisoIA() {
  return (
    <p className="text-[0.6875rem] text-faint">
      Texto gerado pela IA a partir dos itens citados: é sugestão para orientar a análise, não prova. Confira os itens antes de usar.
    </p>
  );
}

/** Relacionamento de duas pessoas descrito pela IA (na gaveta da ligação). */
export function RelacaoIA({ a, b }: { a: string; b: string }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { podeEditar } = useAuth();
  const contas = paramContas(useEscolhaRede().contas);
  const chave = ["rede-relacao", ...[a, b].sort(), contas];
  const { data: v, isLoading, error } = useQuery({ queryKey: chave, queryFn: () => api.get<RelacaoRede>("/rede/relacao", { a, b, contas }) });
  const revisar = useMutation({
    mutationFn: (x: { estado: EstadoIA; nota: string | null }) => api.patch("/rede/relacao", { a, b, ...x }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: chave });
      qc.invalidateQueries({ queryKey: ["rede-ia"] });
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  return (
    <div className="mt-4 rounded-lg border border-warn/40 p-3">
      <div className="label mb-1 flex items-center gap-1 text-warn">
        <Sparkles className="size-3.5" /> Relacionamento (IA)
      </div>
      {isLoading && <Carregando />}
      {error && <Erro erro={error} />}
      {v && !v.relacao && emPacote() && <p className="text-xs text-faint">A IA não descreveu esta ligação neste pacote.</p>}
      {v && !v.relacao && !emPacote() && (
        <>
          <p className="mb-2 text-xs text-muted">
            A IA lê os {num(v.material.total)} itens entre {v.rotulos.a} e {v.rotulos.b} (conversa direta, respostas e marcações em grupo, repasses, citações e
            fatos) e descreve a relação: natureza, marcos, assuntos e pontos de atenção, cada afirmação com os itens que a sustentam.
            {v.material.itens < v.material.total &&
              ` São itens demais: vai uma amostra de ${num(v.material.itens)} (os relevantes da triagem e o resto espaçado no tempo).`}
          </p>
          <GerarIA
            parametros={{ pares: [`${a}|${b}`] }}
            rotulo="Descrever com IA"
            desabilitado={
              !podeEditar ? "Só quem tem escrita no caso pede à IA." : v.material.itens === 0 ? "Não há itens com conteúdo entre as duas para a IA ler." : null
            }
          />
        </>
      )}
      {v?.relacao && (
        <ConteudoRelacao v={v} onRevisar={(estado, nota) => revisar.mutate({ estado, nota })} salvando={revisar.isPending} podeEditar={podeEditar} />
      )}
    </div>
  );
}

function ConteudoRelacao({
  v,
  onRevisar,
  salvando,
  podeEditar,
}: {
  v: RelacaoRede;
  onRevisar: (estado: EstadoIA, nota: string | null) => void;
  salvando: boolean;
  podeEditar: boolean;
}) {
  const r = v.relacao!;
  const c = r.conteudo;
  return (
    <>
      <AvisoIA />
      {v.desatualizado && (
        <div className="mt-2 space-y-1.5 rounded-lg bg-surface-2 p-2 text-xs text-warn">
          <div className="flex items-start gap-1.5">
            <TriangleAlert className="mt-0.5 size-3.5 shrink-0" /> O material mudou desde que foi gerado (itens, triagem ou nomes).
          </div>
          {podeEditar && <GerarIA parametros={{ pares: [`${v.a}|${v.b}`] }} rotulo="Gerar de novo" />}
        </div>
      )}
      <div className="mt-2 flex flex-wrap gap-1">
        {c.natureza.map((n, i) => (
          <span key={i} className="chip text-[0.6875rem]" title={n.texto}>
            {NATUREZA[n.tipo ?? "indeterminada"]}
          </span>
        ))}
      </div>
      <div className="mt-1 text-[0.6875rem] text-faint">
        {c.periodo} · {num(r.itens ?? 0)} itens lidos{c.amostra && ` (amostra de ${num(c.amostra.total)})`}
        {c.ligacoes > 0 && ` · ${num(c.ligacoes)} ligações como contexto`} · {r.modelo}
      </div>
      <Lista titulo="Síntese" entradas={c.sintese} itens={v.itens} />
      <Lista titulo="Natureza" entradas={c.natureza.map((n) => ({ ...n, texto: `${NATUREZA[n.tipo ?? "indeterminada"]}: ${n.texto}` }))} itens={v.itens} />
      <Lista titulo="Marcos" entradas={c.marcos} itens={v.itens} data />
      <Lista titulo="Assuntos" entradas={c.assuntos} itens={v.itens} />
      <Lista titulo="Pontos de atenção" entradas={c.pontos_atencao} itens={v.itens} />
      {c.contexto.length > 0 && (
        <details className="mt-2 text-xs text-muted">
          <summary className="cursor-pointer text-faint">Registros de contexto que a IA leu (sem item)</summary>
          <ul className="mt-1 list-disc space-y-0.5 pl-4">
            {c.contexto.map((x, i) => (
              <li key={i}>{x}</li>
            ))}
          </ul>
        </details>
      )}
      {(r.refs_invalidas ?? 0) > 0 && (
        <div className="mt-1 text-[0.6875rem] text-faint">{r.refs_invalidas} referência(s) a itens inexistentes removida(s).</div>
      )}
      <Revisao
        key={r.id + r.estado}
        estado={r.estado}
        nota={r.nota}
        revisadoPor={r.revisado_por}
        revisadoEm={r.revisado_em}
        onSalvar={onRevisar}
        salvando={salvando}
      />
      {podeEditar && !v.desatualizado && (
        <details className="mt-2 text-xs">
          <summary className="cursor-pointer text-faint">Gerar de novo</summary>
          <div className="mt-1.5">
            <GerarIA parametros={{ pares: [`${v.a}|${v.b}`], refazer: true }} rotulo="Gerar de novo (mesmo material)" />
          </div>
        </details>
      )}
    </>
  );
}

/** Papel provável de uma pessoa sugerido pela IA (na gaveta do nó). */
export function PapelIA({ no, onPar }: { no: string; onPar: (a: string, b: string) => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { podeEditar } = useAuth();
  const contas = paramContas(useEscolhaRede().contas);
  const chave = ["rede-papel", no, contas];
  const { data: v, isLoading, error } = useQuery({ queryKey: chave, queryFn: () => api.get<PapelRede>("/rede/papel", { no, contas }) });
  const revisar = useMutation({
    mutationFn: (x: { estado: EstadoIA; nota: string | null }) => api.patch("/rede/papel", { no, ...x }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: chave });
      qc.invalidateQueries({ queryKey: ["rede-ia"] });
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const m = v?.metricas;
  return (
    <div className="mt-4 rounded-lg border border-warn/40 p-3">
      <div className="label mb-1 flex items-center gap-1 text-warn">
        <Sparkles className="size-3.5" /> Papel provável (IA)
      </div>
      {isLoading && <Carregando />}
      {error && <Erro erro={error} />}
      {m && (
        <div className="mb-2 text-[0.6875rem] text-muted" title="Calculado pelo programa a partir da rede do caso todo, não pela IA">
          Na rede do caso: {num(m.grau)} vínculos
          {m.posicao_intermediacao && ` · ${m.posicao_intermediacao}ª em intermediação entre ${num(m.pessoas)} pessoas`}
          {m.comunidade != null && ` · comunidade ${m.comunidade}`}
          {m.ponte_para.length > 0 && ` · ponte para ${m.ponte_para.map((x) => `comunidade ${x}`).join(", ")}`}
        </div>
      )}
      {v && !v.papel && (
        <>
          {v.material ? (
            <p className="mb-2 text-xs text-muted">
              A IA lê o que já foi produzido sobre a pessoa — {num(v.material.por_tipo.relacao ?? 0)} relacionamento(s) descrito(s),{" "}
              {num(v.material.por_tipo.dossie ?? 0)} papel(is) nos dossiês, {num(v.material.por_tipo.fato ?? 0)} fato(s) — e as métricas acima, e sugere até
              três papéis com a confiança, a justificativa e o que contradiz.
            </p>
          ) : (
            <p className="text-xs text-faint">{v.motivo}</p>
          )}
          {v.material && (
            <GerarIA
              parametros={{ nos: [no] }}
              rotulo="Sugerir com IA"
              desabilitado={
                !podeEditar
                  ? "Só quem tem escrita no caso pede à IA."
                  : v.material.total === 0
                    ? "Ainda não há evidências: descreva antes os relacionamentos desta pessoa (clique numa ligação) ou rode a síntese (dossiês e fatos)."
                    : null
              }
            />
          )}
        </>
      )}
      {v?.papel && (
        <>
          <AvisoIA />
          {v.desatualizado && (
            <div className="mt-2 space-y-1.5 rounded-lg bg-surface-2 p-2 text-xs text-warn">
              <div className="flex items-start gap-1.5">
                <TriangleAlert className="mt-0.5 size-3.5 shrink-0" /> As evidências ou as métricas mudaram desde que foi gerado.
              </div>
              {podeEditar && v.material && <GerarIA parametros={{ nos: [no] }} rotulo="Gerar de novo" />}
            </div>
          )}
          <div className="mt-2 space-y-2">
            {v.papel.conteudo.candidatos.map((k, i) => (
              <Candidato key={i} k={k} v={v} onPar={onPar} />
            ))}
          </div>
          <div className="mt-1.5 text-[0.6875rem] text-faint">
            {v.papel.conteudo.evidencias_lidas} de {v.papel.conteudo.evidencias_total} evidências lidas · {v.papel.modelo}
            {(v.papel.refs_invalidas ?? 0) > 0 && ` · ${v.papel.refs_invalidas} referência(s) inexistente(s) removida(s)`}
          </div>
          <Revisao
            key={v.papel.id + v.papel.estado}
            estado={v.papel.estado}
            nota={v.papel.nota}
            revisadoPor={v.papel.revisado_por}
            revisadoEm={v.papel.revisado_em}
            onSalvar={(estado, nota) => revisar.mutate({ estado, nota })}
            salvando={revisar.isPending}
          />
        </>
      )}
    </div>
  );
}

function Candidato({ k, v, onPar }: { k: CandidatoPapel; v: PapelRede; onPar: (a: string, b: string) => void }) {
  const evs = v.papel!.conteudo.evidencias;
  const Evs = ({ ns }: { ns: number[] }) => (
    <ul className="mt-1 space-y-0.5">
      {ns.map((n) => {
        const e = evs[String(n)];
        if (!e) return null;
        return (
          <li key={n} className="rounded bg-surface-2 px-1.5 py-1 text-[0.6875rem] text-muted">
            {e.par ? (
              <button type="button" className="text-left hover:text-accent" onClick={() => onPar(e.par![0], e.par![1])}>
                {e.texto.slice(0, 220)}
                {e.texto.length > 220 && "…"}
              </button>
            ) : (
              e.texto
            )}
            <Refs ids={e.itens.slice(0, 6)} itens={v.itens} />
          </li>
        );
      })}
    </ul>
  );
  return (
    <div className="rounded-lg bg-surface-2/50 p-2 text-sm">
      <div className="flex flex-wrap items-center gap-1.5">
        <b>{PAPEL[k.papel]}</b>
        <span className="chip px-1 py-0 text-[0.625rem]">{CONFIANCA[k.confianca]}</span>
        {k.sem_fonte && <SemFonte />}
      </div>
      {k.detalhe && <div className="text-xs text-muted">{k.detalhe}</div>}
      <div className="mt-1 leading-snug">{k.justificativa}</div>
      <Evs ns={k.evidencias} />
      {k.contradiz && (
        <div className="mt-1.5 text-xs">
          <span className="font-medium text-warn">O que contradiz: </span>
          {k.contradiz}
          <Evs ns={k.evidencias_contradiz} />
        </div>
      )}
    </div>
  );
}

/** Campo de busca de uma pessoa da rede (o da página, para não duplicar). */
export type EscolherPessoa = (valor: string | null, onEscolher: (id: string | null) => void, rotulo: string) => ReactNode;

const chavePar = (a: string, b: string) => [a, b].sort().join("|");

export const MAX_ESCOLHIDOS = 12;

/** Pessoas escolhidas (clique no gráfico ou busca): relacionamentos entre todas e papel de cada uma, com o material conferido antes. */
function EscolhaIA({
  escolhidos,
  setEscolhidos,
  escolher,
  rotulo,
  onCaminho,
  onRelacao,
  onNo,
}: {
  escolhidos: string[];
  setEscolhidos: (f: (o: string[]) => string[]) => void;
  escolher: EscolherPessoa;
  rotulo: (id: string) => string;
  onCaminho: (a: string, b: string) => void;
  onRelacao: (a: string, b: string) => void;
  onNo: (id: string) => void;
}) {
  const contas = paramContas(useEscolhaRede().contas);
  const [comRelacoes, setComRelacoes] = useState(true);
  const [comPapeis, setComPapeis] = useState(false);
  const pares: [string, string][] = comRelacoes ? escolhidos.flatMap((a, i) => escolhidos.slice(i + 1).map((b) => [a, b] as [string, string])) : [];
  const pessoas = comPapeis ? escolhidos : [];
  const rels = useQueries({
    queries: pares.map(([x, y]) => ({
      queryKey: ["rede-relacao", ...[x, y].sort(), contas],
      queryFn: () => api.get<RelacaoRede>("/rede/relacao", { a: x, b: y, contas }),
    })),
  });
  const paps = useQueries({
    queries: pessoas.map((no) => ({ queryKey: ["rede-papel", no, contas], queryFn: () => api.get<PapelRede>("/rede/papel", { no, contas }) })),
  });
  const addPessoa = (id: string | null) => id && setEscolhidos((o) => (o.includes(id) || o.length >= MAX_ESCOLHIDOS ? o : [...o, id]));
  const comMaterial = pares.filter((_, i) => (rels[i].data?.material.itens ?? 0) > 0);
  const semMaterial = pares.filter((_, i) => rels[i].data?.material.itens === 0);
  const paresOk = comMaterial.map(([x, y]) => `${x}|${y}`);
  const paresComMaterial = new Set(comMaterial.flat());
  // Papel sem evidência ainda vale se um par desta mesma tarefa a descreve antes.
  const nosOk = pessoas.filter((no, i) => {
    const m = paps[i].data?.material;
    return m && (m.total > 0 || paresComMaterial.has(no));
  });
  const carregando = rels.some((q) => q.isLoading) || paps.some((q) => q.isLoading);
  const erros = [...rels, ...paps].map((q) => q.error).filter(Boolean) as Error[];
  const jaFeito = (estado: EstadoIA, desat: boolean, abrir: () => void) => (
    <button type="button" className={`hover:underline ${desat ? "text-warn" : ESTADO[estado].classe}`} onClick={abrir} title="Abrir o que já foi gerado">
      {desat ? "feito, desatualizado" : estado === "sugestao" ? "já feito" : ESTADO[estado].rotulo.split(" ")[0]}
    </button>
  );
  return (
    <div className="space-y-3">
      <p className="text-xs text-muted">
        Com esta gaveta aberta, <b>clique nas pessoas no gráfico</b> para escolher ou tirar (ficam com borda grossa), ou busque pelo nome. Até {MAX_ESCOLHIDOS}.
      </p>
      {escolhidos.length < MAX_ESCOLHIDOS && escolher(null, addPessoa, "Acrescentar pessoa")}
      {escolhidos.length > 0 && (
        <div>
          <div className="mb-1 flex items-center justify-between text-sm">
            Pessoas escolhidas ({escolhidos.length})
            <button type="button" className="text-xs text-faint hover:text-text" onClick={() => setEscolhidos(() => [])}>
              limpar
            </button>
          </div>
          <div className="flex flex-wrap gap-1">
            {escolhidos.map((id) => (
              <span key={id} className="chip gap-1 text-xs">
                <button type="button" className="max-w-40 truncate hover:text-accent" onClick={() => onNo(id)} title="Abrir a pessoa">
                  {rotulo(id)}
                </button>
                <button type="button" className="text-faint hover:text-text" onClick={() => setEscolhidos((o) => o.filter((x) => x !== id))} title="Tirar">
                  <X className="size-3" />
                </button>
              </span>
            ))}
          </div>
        </div>
      )}
      {escolhidos.length > 0 && (
        <div className="space-y-2">
          <label className="flex cursor-pointer items-start gap-2 text-sm">
            <input type="checkbox" className="mt-1 accent-[var(--accent)]" checked={comRelacoes} onChange={(e) => setComRelacoes(e.target.checked)} />
            <span>
              Relacionamentos entre elas
              {escolhidos.length < 2 && <span className="text-xs text-faint"> (escolha ao menos duas)</span>}
              {escolhidos.length >= 2 && comRelacoes && <span className="text-xs text-faint"> · {pares.length} par(es)</span>}
            </span>
          </label>
          {comRelacoes && pares.length > 0 && (
            <ul className="space-y-0.5 pl-6 text-xs">
              {pares.map(([x, y], i) => {
                const v = rels[i].data;
                if (v && v.material.itens === 0) return null;
                return (
                  <li key={chavePar(x, y)} className="flex flex-wrap gap-x-1">
                    <button type="button" className="truncate text-left hover:text-accent" onClick={() => onRelacao(x, y)}>
                      {rotulo(x)} – {rotulo(y)}
                    </button>
                    <span className="text-muted">
                      {!v ? "…" : `· ${num(v.material.itens)} itens${v.material.itens < v.material.total ? ` (amostra de ${num(v.material.total)})` : ""}`}
                    </span>
                    {v?.relacao && <span>· {jaFeito(v.relacao.estado, v.desatualizado, () => onRelacao(x, y))}</span>}
                  </li>
                );
              })}
              {semMaterial.length > 0 && (
                <li className="pt-1 text-warn">
                  {semMaterial.length} par(es) sem itens entre si (não vão à IA) — ver como se ligam:
                  <div className="mt-0.5 flex flex-col gap-0.5">
                    {semMaterial.map(([x, y]) => (
                      <button
                        key={chavePar(x, y)}
                        type="button"
                        className="inline-flex items-center gap-1 text-left text-accent hover:underline"
                        onClick={() => onCaminho(x, y)}
                      >
                        <Route className="size-3 shrink-0" /> {rotulo(x)} – {rotulo(y)}
                      </button>
                    ))}
                  </div>
                </li>
              )}
            </ul>
          )}
          <label className="flex cursor-pointer items-start gap-2 text-sm">
            <input type="checkbox" className="mt-1 accent-[var(--accent)]" checked={comPapeis} onChange={(e) => setComPapeis(e.target.checked)} />
            <span>
              Papel provável de cada uma
              <span className="block text-xs text-faint">Usa os relacionamentos descritos (os pedidos junto vêm antes), os dossiês e os fatos.</span>
            </span>
          </label>
          {comPapeis && (
            <ul className="space-y-0.5 pl-6 text-xs">
              {pessoas.map((no, i) => {
                const v = paps[i].data;
                const m = v?.material;
                return (
                  <li key={no}>
                    <button type="button" className="hover:text-accent" onClick={() => onNo(no)}>
                      {rotulo(no)}
                    </button>{" "}
                    {!v && <span className="text-faint">…</span>}
                    {v && !m && <span className="text-warn">· {v.motivo} Não vai à IA.</span>}
                    {m && m.total === 0 && !paresComMaterial.has(no) && <span className="text-warn">· sem evidências ainda: não vai à IA</span>}
                    {m && m.total === 0 && paresComMaterial.has(no) && <span className="text-muted">· usa os relacionamentos pedidos junto</span>}
                    {m && m.total > 0 && (
                      <span className="text-muted">
                        · {num(m.total)} evidência(s)
                        {v.papel && <> · {jaFeito(v.papel.estado, v.desatualizado, () => onNo(no))}</>}
                      </span>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
          {erros.length > 0 && <div className="text-xs text-danger">{erros[0].message}</div>}
          <GerarIA
            key={`${paresOk.join(",")}/${nosOk.join(",")}`}
            parametros={{ pares: paresOk, nos: nosOk }}
            rotulo="Pedir à IA"
            desabilitado={
              carregando
                ? "Conferindo o material…"
                : paresOk.length + nosOk.length === 0
                  ? !comRelacoes && !comPapeis
                    ? "Marque o que pedir à IA."
                    : "Nada do escolhido tem material para a IA ler."
                  : null
            }
          />
        </div>
      )}
    </div>
  );
}

/** Gaveta da IA na rede: pedidos escolhidos a dedo ou em lote, e o que já foi sugerido. */
export function PainelIA({
  comunidades,
  escolhidos,
  setEscolhidos,
  escolher,
  rotulo,
  onCaminho,
  onRelacao,
  onNo,
}: {
  comunidades: ComunidadeRede[];
  escolhidos: string[];
  setEscolhidos: (f: (o: string[]) => string[]) => void;
  escolher: EscolherPessoa;
  rotulo: (id: string) => string;
  onCaminho: (a: string, b: string) => void;
  onRelacao: (a: string, b: string) => void;
  onNo: (id: string) => void;
}) {
  const { podeEditar } = useAuth();
  const [fortes, setFortes] = useState(10);
  const [comunidade, setComunidade] = useState<number | "">("");
  const { data, isLoading, error } = useQuery({ queryKey: ["rede-ia"], queryFn: () => api.get<ListaRedeIA>("/rede/ia") });
  const estado = (e: EstadoIA, desat: boolean | null) => (
    <span className={`text-[0.625rem] ${ESTADO[e].classe}`}>
      {e === "sugestao" ? "sugestão" : e}
      {desat && <span className="ml-1 text-warn">· desatualizado</span>}
    </span>
  );
  return (
    <>
      <div className="label">Análise</div>
      <div className="mt-1 pr-6 text-lg font-semibold">IA na rede</div>
      <p className="mt-2 text-xs text-faint">
        A IA descreve relacionamentos (natureza, marcos, assuntos, pontos de atenção) e sugere o papel provável das pessoas, sempre com os itens que sustentam
        cada afirmação. É sugestão: confirme ou descarte em cada um. Uma ligação ou pessoa também tem o botão na sua gaveta.
      </p>
      {podeEditar && (
        <div className="mt-3 rounded-lg border border-border p-2.5">
          <div className="label mb-1.5">Escolher pessoas</div>
          <EscolhaIA
            escolhidos={escolhidos}
            setEscolhidos={setEscolhidos}
            escolher={escolher}
            rotulo={rotulo}
            onCaminho={onCaminho}
            onRelacao={onRelacao}
            onNo={onNo}
          />
        </div>
      )}
      {podeEditar && (
        <div className="mt-3 space-y-3 rounded-lg border border-border p-2.5">
          <div className="label">Em lote</div>
          <div>
            <label className="flex items-center gap-2 text-sm">
              Relacionamentos dos
              <input
                className="input w-16"
                type="number"
                min={1}
                max={50}
                value={fortes}
                onChange={(e) => setFortes(Math.min(50, Math.max(1, Number(e.target.value))))}
              />
              pares mais fortes
            </label>
            <div className="mt-1.5">
              <GerarIA key={`f${fortes}`} parametros={{ mais_fortes: fortes }} rotulo="Descrever com IA" />
            </div>
          </div>
          <div>
            <label className="flex items-center gap-2 text-sm">
              Papel das pessoas da
              <select className="input flex-1" value={comunidade} onChange={(e) => setComunidade(e.target.value ? Number(e.target.value) : "")}>
                <option value="">comunidade…</option>
                {comunidades.map((k) => (
                  <option key={k.id} value={k.id}>
                    Comunidade {k.id} ({k.pessoas} pessoas)
                  </option>
                ))}
              </select>
            </label>
            {comunidade !== "" && (
              <div className="mt-1.5">
                <GerarIA key={`c${comunidade}`} parametros={{ comunidade }} rotulo="Sugerir com IA" />
              </div>
            )}
          </div>
        </div>
      )}
      {isLoading && <Carregando />}
      {error && <Erro erro={error} />}
      {data && (
        <>
          <div className="label mb-1 mt-4">Relacionamentos ({data.relacoes.length})</div>
          {data.relacoes.length === 0 && <div className="text-xs text-faint">Nenhum ainda.</div>}
          <div className="space-y-0.5">
            {data.relacoes.map((x) => (
              <button
                type="button"
                key={`${x.a}|${x.b}`}
                className="block w-full rounded-lg px-2 py-1.5 text-left text-sm hover:bg-surface-2"
                onClick={() => onRelacao(x.a, x.b)}
              >
                <div className="truncate">
                  {x.rotulos.a} – {x.rotulos.b}
                </div>
                <div className="flex flex-wrap items-center gap-1 text-[0.6875rem] text-muted">
                  {x.natureza.map((n) => NATUREZA[n]).join(", ")} · {estado(x.estado, x.desatualizado)}
                  {x.existe === false && <span className="text-faint">· fora da rede atual</span>}
                </div>
              </button>
            ))}
          </div>
          <div className="label mb-1 mt-4">Papéis ({data.papeis.length})</div>
          {data.papeis.length === 0 && <div className="text-xs text-faint">Nenhum ainda.</div>}
          <div className="space-y-0.5">
            {data.papeis.map((x) => (
              <button
                type="button"
                key={x.no}
                className="block w-full rounded-lg px-2 py-1.5 text-left text-sm hover:bg-surface-2 disabled:opacity-60"
                disabled={x.existe === false}
                onClick={() => onNo(x.no)}
              >
                <div className="truncate">{x.rotulo}</div>
                <div className="flex flex-wrap items-center gap-1 text-[0.6875rem] text-muted">
                  {x.papel ? PAPEL[x.papel] : "—"}
                  {x.confianca && ` (${CONFIANCA[x.confianca]})`} · {estado(x.estado, x.desatualizado)}
                </div>
              </button>
            ))}
          </div>
        </>
      )}
    </>
  );
}
