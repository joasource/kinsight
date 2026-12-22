import clsx from "clsx";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, BookOpen, ChevronDown, ChevronRight, FlaskConical, Info, Play, Shuffle, Target, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, urlLeitor } from "@/api/client";
import type { AmostraRef, ConfigCaso, ExperimentoRef, Glossario, MetricasRef, RelatorioRef, Tarefa } from "@/api/types";
import GlossarioCaso from "@/components/GlossarioCaso";
import { Cabecalho } from "@/components/Layout";
import Rotulagem, { ROTULOS, TIPO } from "@/components/Rotulagem";
import { Carregando, Kpi, RelBadge, Segmentado, Vazio, useToast } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { dataHora, num } from "@/lib/format";

type Aba = "amostra" | "glossario" | "experimentos";
type Parte = "todas" | "ajuste" | "teste";

const pct = (x: number | null | undefined) => (x == null ? "—" : `${Math.round(x * 100)}%`);

function Matriz({ m }: { m: MetricasRef }) {
  const max = Math.max(1, ...m.matriz.flat());
  return (
    <table className="text-sm">
      <thead>
        <tr>
          <th className="px-2 py-1 text-left text-xs font-normal text-faint">IA ↓ · analista →</th>
          {ROTULOS.map((r) => (
            <th key={r.n} className="px-2 py-1 text-xs font-medium" style={{ color: `var(--rel-${r.n})` }} title={r.titulo}>
              {r.n}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {m.matriz.map((linha, ia) => (
          <tr key={ia}>
            <td className="px-2 py-1 text-xs font-medium" style={{ color: `var(--rel-${ia})` }}>
              {ia} · {ROTULOS[ia].titulo}
            </td>
            {linha.map((v, an) => {
              const perdido = ia < 2 && an >= 2;
              const alarme = ia >= 2 && an < 2;
              return (
                <td key={an} className="p-0.5">
                  <div
                    className={clsx(
                      "flex size-11 items-center justify-center rounded-md font-mono tabular-nums",
                      ia === an && "ring-1 ring-ok/60",
                      perdido && v > 0 && "text-danger",
                      alarme && v > 0 && "text-warn",
                    )}
                    style={{
                      background: v
                        ? `color-mix(in srgb, var(--${perdido ? "danger" : alarme ? "warn" : ia === an ? "ok" : "accent"}) ${8 + (v / max) * 30}%, transparent)`
                        : undefined,
                    }}
                    title={perdido ? "relevante para o analista, nota baixa da IA" : alarme ? "IA marcou relevante, analista não" : undefined}
                  >
                    {v || <span className="text-faint">·</span>}
                  </div>
                </td>
              );
            })}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Relatorio({ amostra }: { amostra: AmostraRef }) {
  const [parte, setParte] = useState<Parte>("todas");
  const [errosTeste, setErrosTeste] = useState(false);
  const { data: r, isLoading } = useQuery({
    queryKey: ["calibracao-relatorio", amostra.id],
    queryFn: () => api.get<RelatorioRef>(`/calibracao/amostras/${amostra.id}/relatorio`),
  });
  if (isLoading || !r) return <Carregando />;
  if (!r.rotulados) return null;
  const m = r.partes[parte];
  const e = r.estimativa;
  const erros = r.erros.filter((x) => errosTeste || x.parte === "ajuste");
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="text-base font-semibold">Relatório: IA × analista</h2>
        <Segmentado
          valor={parte}
          onChange={setParte}
          opcoes={[
            { valor: "todas", rotulo: `Todos (${r.partes.todas.n})` },
            { valor: "ajuste", rotulo: `Ajuste (${r.partes.ajuste.n})` },
            { valor: "teste", rotulo: `Teste (${r.partes.teste.n})` },
          ]}
        />
        {r.pendentes > 0 && <span className="text-xs text-warn">{r.pendentes} itens ainda sem rótulo: os números mudam até terminar.</span>}
      </div>
      <div className="grid gap-3 md:grid-cols-4">
        <Kpi
          rotulo="Relevantes perdidos"
          valor={num(m.perdidos)}
          detalhe={`de ${m.relevantes_analista} relevantes para o analista · ${m.perdidos_graves} eram 3 e a IA deu 0`}
          tom="danger"
          icone={<AlertTriangle />}
        />
        <Kpi
          rotulo="Falsos alarmes"
          valor={num(m.falsos_alarmes)}
          detalhe={`IA deu 2–3, analista 0–1 · ${m.exagero_3} de ${m.ia_3} notas 3 eram exagero`}
          tom="warn"
          icone={<AlertTriangle />}
        />
        <Kpi rotulo="Sensibilidade" valor={pct(m.sensibilidade)} detalhe="dos relevantes, quantos a IA marcou 2–3" tom="ok" icone={<Target />} />
        <Kpi rotulo="Nota exata" valor={pct(m.exata)} detalhe={`${pct(m.perto)} com no máximo 1 ponto de diferença`} icone={<Target />} />
      </div>
      <div className="grid gap-4 lg:grid-cols-[auto_1fr]">
        <div className="card p-4">
          <div className="label mb-2">Quadro ({m.n} itens)</div>
          <Matriz m={m} />
        </div>
        <div className="card p-4">
          <div className="label mb-2">Projeção para o caso inteiro</div>
          <p className="text-sm">
            Estimamos <b className="text-danger">~{num(e.perdidos)}</b> itens relevantes entre os que a IA deixou com nota 0 ou 1
            <span className="text-muted">
              {" "}
              (entre {num(e.perdidos_intervalo[0])} e {num(e.perdidos_intervalo[1])}, com 95% de confiança)
            </span>
            . Sensibilidade no caso ~{pct(e.sensibilidade)}, precisão ~{pct(e.precisao)}.
          </p>
          {!e.completa && <p className="mt-1 text-xs text-warn">Alguma faixa ainda não tem rótulos: a projeção está incompleta.</p>}
          <table className="mt-3 w-full text-sm">
            <thead>
              <tr className="[&>th]:label text-left [&>th]:py-1.5 [&>th]:pr-3">
                <th>Nota da IA</th>
                <th className="text-right">Itens no caso</th>
                <th className="text-right">Rotulados</th>
                <th className="text-right">Relevantes p/ analista</th>
                <th className="text-right">Estimativa no caso</th>
              </tr>
            </thead>
            <tbody>
              {["3", "2", "1", "0"].map((f) => {
                const x = e.faixas[f];
                return (
                  <tr key={f} className="border-t border-border/60 [&>td]:py-1.5 [&>td]:pr-3">
                    <td>
                      <RelBadge n={Number(f)} />
                    </td>
                    <td className="text-right font-mono">{num(x.populacao)}</td>
                    <td className="text-right font-mono">{x.rotulados}</td>
                    <td className="text-right font-mono">
                      {x.relevantes} <span className="text-faint">({pct(x.fracao)})</span>
                    </td>
                    <td className="text-right font-mono">
                      {x.estimados == null ? "—" : `~${num(x.estimados)}`}
                      {x.intervalo && (
                        <span className="text-faint">
                          {" "}
                          ({num(x.intervalo[0])}–{num(x.intervalo[1])})
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <p className="mt-2 text-xs text-muted">
            A amostra é sorteada por faixa; cada faixa pesa pelo seu tamanho no caso. Com amostra pequena, leia como ordem de grandeza.
          </p>
        </div>
      </div>

      <div className="space-y-2">
        <div className="flex flex-wrap items-center gap-3">
          <h3 className="text-sm font-semibold">Onde a IA errou ({r.divergentes})</h3>
          <label className="flex items-center gap-1.5 text-xs text-muted">
            <input type="checkbox" checked={errosTeste} onChange={(ev) => setErrosTeste(ev.target.checked)} /> mostrar também os da parte de teste
          </label>
        </div>
        <p className="text-xs text-muted">
          Use os erros da parte de <b>ajuste</b> para entender o padrão (termos que a IA não conhece, critério do briefing). Os da parte de <b>teste</b> ficam
          guardados para medir se a mudança funcionou: ajustar olhando para eles faria a melhora parecer maior do que é.
        </p>
        {erros.length === 0 ? (
          <div className="text-sm text-faint">Nenhum erro {errosTeste ? "" : "na parte de ajuste"} até aqui.</div>
        ) : (
          erros.map((x) => (
            <div key={x.audio_id} className="card px-4 py-3">
              <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
                <span>IA</span> <RelBadge n={x.rel_ia} compacto />
                <span>analista</span> <RelBadge n={x.relevancia} compacto />
                <span className={clsx("chip", x.relevancia >= 2 ? "text-danger" : "text-warn")}>
                  {x.relevancia >= 2 ? "relevante perdido" : "falso alarme"}
                </span>
                <span className="chip">{x.parte}</span>
                <span>{dataHora(x.ts)}</span>
                {x.de && <span>· {x.de}</span>}
                {x.tipo && <span>· {TIPO[x.tipo] ?? x.tipo}</span>}
                {x.conversa_id != null && (
                  <span className="ml-auto flex items-center gap-3">
                    <Link to={`/conversas/${x.conversa_id}?audio=${x.audio_id}`} className="text-accent hover:underline">
                      abrir na conversa
                    </Link>
                    <a href={urlLeitor(x.conversa_id, x.audio_id)} target="_blank" rel="noopener noreferrer" className="text-accent hover:underline">
                      abrir no leitor
                    </a>
                  </span>
                )}
              </div>
              <p className="mt-1.5 text-sm leading-relaxed">{x.texto}</p>
              {x.resumo_ia && <p className="mt-1 text-xs text-muted">IA: {x.resumo_ia}</p>}
              {x.nota && <p className="mt-1 text-xs text-accent">Sua nota: {x.nota}</p>}
            </div>
          ))
        )}
      </div>
    </div>
  );
}

function AbaAmostra({ podeEditar, admin, onRotular }: { podeEditar: boolean; admin: boolean; onRotular: (id: number) => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { data, isLoading } = useQuery({ queryKey: ["calibracao-amostras"], queryFn: () => api.get<AmostraRef[]>("/calibracao/amostras") });
  const [sel, setSel] = useState<number | null>(null);
  const sortear = useMutation({
    mutationFn: () => api.post<AmostraRef>("/calibracao/amostras", { n: 120 }),
    onSuccess: (a) => {
      qc.invalidateQueries({ queryKey: ["calibracao-amostras"] });
      setSel(a.id);
      toast(`Amostra #${a.id} sorteada com ${a.itens} itens.`);
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const apagar = useMutation({
    mutationFn: (id: number) => api.delete(`/calibracao/amostras/${id}`),
    onSuccess: () => {
      setSel(null);
      qc.invalidateQueries({ queryKey: ["calibracao-amostras"] });
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  if (isLoading || !data) return <Carregando />;
  if (!data.length)
    return (
      <div className="card mx-auto max-w-2xl p-6">
        <div className="flex items-center gap-2 text-base font-semibold">
          <Target className="size-5 text-accent" /> Amostra de referência
        </div>
        <p className="mt-2 text-sm text-muted">
          O sistema sorteia 120 itens já classificados pela IA (30 de cada nota, de 0 a 3, no máximo 8 por conversa) e você dá a sua nota a cada um, sem ver a
          da IA. Leva de 30 a 40 minutos e pode ser feito em várias sessões. Com isso, o relatório mostra onde a IA erra neste caso e quantos itens relevantes
          ela provavelmente deixou passar no caso inteiro.
        </p>
        <p className="mt-2 text-xs text-muted">
          30% dos itens ficam reservados para medir (parte de teste). Os seus rótulos também valem como revisão dos itens que ainda não tinham uma.
        </p>
        {podeEditar && (
          <button className="btn btn-primary mt-4" disabled={sortear.isPending} onClick={() => sortear.mutate()}>
            <Shuffle className="size-4" /> Sortear amostra de 120 itens
          </button>
        )}
      </div>
    );
  const a = data.find((x) => x.id === sel) ?? data[0];
  const pf = a.parametros.por_faixa;
  return (
    <div className="space-y-6">
      <div className="card p-4">
        <div className="flex flex-wrap items-center gap-3">
          <div>
            <div className="font-semibold">
              Amostra #{a.id}
              {data.length > 1 && (
                <select className="input ml-2 h-7 w-auto py-0 text-xs" value={a.id} onChange={(e) => setSel(Number(e.target.value))}>
                  {data.map((x) => (
                    <option key={x.id} value={x.id}>
                      #{x.id} · {dataHora(x.criada_em)}
                    </option>
                  ))}
                </select>
              )}
            </div>
            <div className="text-xs text-muted">
              sorteada em {dataHora(a.criada_em)} por {a.criada_por ?? "—"} · notas da IA: 3 → {pf["3"]}, 2 → {pf["2"]}, 1 → {pf["1"]}, 0 → {pf["0"]}
            </div>
          </div>
          <div className="flex min-w-48 flex-1 items-center gap-3">
            <div className="h-2 flex-1 overflow-hidden rounded-full bg-surface-3">
              <div className="h-full bg-accent" style={{ width: `${(a.rotulados / a.itens) * 100}%` }} />
            </div>
            <span className="text-sm tabular-nums">
              {a.rotulados} / {a.itens}
              {a.incertos > 0 && <span className="text-faint"> ({a.incertos} “não sei”)</span>}
            </span>
          </div>
          <div className="flex gap-2">
            <button className="btn btn-primary" onClick={() => onRotular(a.id)}>
              <Play className="size-4" /> {a.rotulados === 0 ? "Começar a rotular" : a.rotulados < a.itens ? "Continuar" : "Rever rótulos"}
            </button>
            {podeEditar && a.rotulados === a.itens && (
              <button className="btn" disabled={sortear.isPending} onClick={() => sortear.mutate()} title="Itens de amostras anteriores não entram de novo">
                <Shuffle className="size-4" /> Nova amostra
              </button>
            )}
            {admin && (
              <button
                className="btn btn-ghost text-danger"
                title="Apagar amostra (os rótulos e experimentos dela; as revisões gravadas ficam)"
                onClick={() => {
                  if (window.confirm(`Apagar a amostra #${a.id} com ${a.rotulados} rótulos? As revisões já gravadas nos itens ficam.`)) apagar.mutate(a.id);
                }}
              >
                <Trash2 className="size-4" />
              </button>
            )}
          </div>
        </div>
      </div>
      <Relatorio amostra={a} />
    </div>
  );
}

function Comparacao({ base, variante, rotulo }: { base: MetricasRef; variante: MetricasRef; rotulo: string }) {
  const linhas: [string, number | null, number | null, boolean, (x: number | null) => string][] = [
    ["Relevantes perdidos", base.perdidos, variante.perdidos, false, (x) => num(x)],
    ["Falsos alarmes", base.falsos_alarmes, variante.falsos_alarmes, false, (x) => num(x)],
    ["Sensibilidade", base.sensibilidade, variante.sensibilidade, true, pct],
    ["Precisão", base.precisao, variante.precisao, true, pct],
    ["Nota exata", base.exata, variante.exata, true, pct],
  ];
  return (
    <div>
      <div className="label mb-1">
        {rotulo} ({variante.n} itens)
      </div>
      <table className="w-full text-sm">
        <tbody>
          {linhas.map(([nome, b, v, maior, f]) => {
            const melhor = b != null && v != null && (maior ? v > b : v < b);
            const pior = b != null && v != null && (maior ? v < b : v > b);
            return (
              <tr key={nome} className="border-t border-border/60 [&>td]:py-1">
                <td className="text-muted">{nome}</td>
                <td className="text-right font-mono">{f(b)}</td>
                <td className="px-1 text-center text-faint">→</td>
                <td className={clsx("text-right font-mono", melhor && "text-ok", pior && "text-danger")}>{f(v)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function Experimento({ e }: { e: ExperimentoRef }) {
  const [aberto, setAberto] = useState(false);
  const { data } = useQuery({
    queryKey: ["calibracao-experimento", e.id],
    queryFn: () => api.get<ExperimentoRef>(`/calibracao/experimentos/${e.id}`),
    enabled: aberto,
  });
  const r = data?.atual ?? e.resultado;
  return (
    <div className="card">
      <button className="flex w-full items-center gap-3 px-4 py-3 text-left" onClick={() => setAberto(!aberto)}>
        {aberto ? <ChevronDown className="size-4 text-faint" /> : <ChevronRight className="size-4 text-faint" />}
        <div className="flex-1">
          <div className="font-medium">
            #{e.id} · {e.variante === "glossario" ? "com glossário" : "prompt atual"} · {e.parte === "teste" ? "só teste" : "todos os itens"}
          </div>
          <div className="text-xs text-muted">
            {dataHora(e.criado_em)} · {e.modelo ?? "—"} · amostra #{e.amostra_id} · {e.estado}
          </div>
        </div>
        {r && (
          <div className="text-right text-xs">
            <div>
              teste: perdidos {r.partes.teste.base.perdidos} → <b>{r.partes.teste.variante.perdidos}</b> · alarmes {r.partes.teste.base.falsos_alarmes} →{" "}
              <b>{r.partes.teste.variante.falsos_alarmes}</b>
            </div>
            <div className="text-muted">
              <span className="text-ok">{r.melhorou} melhoraram</span> · <span className="text-danger">{r.piorou} pioraram</span>
            </div>
          </div>
        )}
      </button>
      {aberto && r && (
        <div className="space-y-4 border-t border-border px-4 py-4">
          <div className="grid gap-4 md:grid-cols-3">
            <Comparacao rotulo="Teste (vale para decidir)" base={r.partes.teste.base} variante={r.partes.teste.variante} />
            <Comparacao rotulo="Ajuste" base={r.partes.ajuste.base} variante={r.partes.ajuste.variante} />
            <Comparacao rotulo="Todos" base={r.partes.todas.base} variante={r.partes.todas.variante} />
          </div>
          <p className="text-xs text-muted">
            Linha de base = a nota que a IA deu no sorteio. {r.blocos != null && <>{r.blocos} pedidos refeitos</>}
            {r.blocos_com_glossario != null && e.variante === "glossario" && <>, {r.blocos_com_glossario} com a seção do glossário</>}
            {r.sem_resposta ? <> · {r.sem_resposta} itens sem resposta do modelo</> : null}.
          </p>
          {data?.atual?.mudaram.length ? (
            <div className="space-y-1.5">
              <div className="label">Itens com nota diferente</div>
              {data.atual.mudaram.map((m) => (
                <div key={m.audio_id} className="rounded-lg bg-surface-2 px-3 py-2 text-sm">
                  <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
                    <RelBadge n={m.rel_ia} compacto /> → <RelBadge n={m.nova} compacto />
                    <span>analista</span> <RelBadge n={m.analista} compacto />
                    <span className={clsx("chip", m.efeito === "melhorou" ? "text-ok" : m.efeito === "piorou" ? "text-danger" : "")}>{m.efeito}</span>
                    <span className="chip">{m.parte}</span>
                    {m.conversa_id != null && (
                      <span className="ml-auto flex items-center gap-3">
                        <Link to={`/conversas/${m.conversa_id}?audio=${m.audio_id}`} className="text-accent hover:underline">
                          abrir na conversa
                        </Link>
                        <a href={urlLeitor(m.conversa_id, m.audio_id)} target="_blank" rel="noopener noreferrer" className="text-accent hover:underline">
                          abrir no leitor
                        </a>
                      </span>
                    )}
                  </div>
                  <p className="mt-1 line-clamp-3 leading-relaxed">{m.texto}</p>
                </div>
              ))}
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
}

function AbaExperimentos({ podeEditar, admin }: { podeEditar: boolean; admin: boolean }) {
  const nav = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const [variante, setVariante] = useState<"glossario" | "atual">("glossario");
  const [parte, setParte] = useState<"todas" | "teste">("todas");
  const { data, isLoading } = useQuery({ queryKey: ["calibracao-experimentos"], queryFn: () => api.get<ExperimentoRef[]>("/calibracao/experimentos") });
  const glossario = useQuery({ queryKey: ["glossario"], queryFn: () => api.get<Glossario>("/calibracao/glossario") });
  const iniciar = useMutation({
    mutationFn: () => api.post<Tarefa>("/tarefas", { operacao: "experimento_calibracao", parametros: { variante, parte } }),
    onSuccess: (t) => nav(`/tarefas/${t.id}`),
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const ligar = useMutation({
    mutationFn: (v: boolean) => api.put<{ config: ConfigCaso }>("/caso/config", { glossario_na_analise: v }),
    onSuccess: (r) => {
      toast(r.config.glossario_na_analise ? "Glossário ligado na análise por IA." : "Glossário desligado da análise por IA.");
      qc.invalidateQueries({ queryKey: ["glossario"] });
      qc.invalidateQueries({ queryKey: ["caso-config"] });
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const ligarTr = useMutation({
    mutationFn: (v: boolean) => api.put<{ config: ConfigCaso }>("/caso/config", { glossario_na_transcricao: v }),
    onSuccess: (r) => {
      toast(r.config.glossario_na_transcricao ? "Glossário ligado na transcrição (Whisper)." : "Glossário desligado da transcrição (Whisper).");
      qc.invalidateQueries({ queryKey: ["glossario"] });
      qc.invalidateQueries({ queryKey: ["caso-config"] });
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const na = glossario.data?.na_analise;
  const nt = glossario.data?.na_transcricao;
  return (
    <div className="space-y-4">
      <div className="card p-4">
        <div className="flex items-center gap-2 font-semibold">
          <FlaskConical className="size-4 text-accent" /> Novo experimento
        </div>
        <p className="mt-1 text-sm text-muted">
          Refaz os pedidos que deram a nota dos itens rotulados (mesma conversa, mesma memória, mesmos vizinhos), mudando só o prompt, e compara com os seus
          rótulos. Os resultados do caso não mudam.
        </p>
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <Segmentado
            valor={variante}
            onChange={setVariante}
            opcoes={[
              { valor: "glossario", rotulo: "Com glossário" },
              { valor: "atual", rotulo: "Prompt atual (sem glossário)" },
            ]}
          />
          <Segmentado
            valor={parte}
            onChange={setParte}
            opcoes={[
              { valor: "todas", rotulo: "Todos os itens rotulados" },
              { valor: "teste", rotulo: "Só a parte de teste (mais rápido)" },
            ]}
          />
          {podeEditar && (
            <button className="btn btn-primary" disabled={iniciar.isPending} onClick={() => iniciar.mutate()}>
              <Play className="size-4" /> Iniciar
            </button>
          )}
        </div>
        <p className="mt-2 flex items-start gap-1.5 text-xs text-muted">
          <Info className="mt-0.5 size-3.5 shrink-0" />O “prompt atual” mostra quanto a nota muda só por rodar de novo: se o glossário melhora mais do que isso,
          a melhora é dele.
        </p>
      </div>

      <div className="card flex flex-wrap items-center gap-3 p-4">
        <BookOpen className="size-4 text-accent" />
        <div className="flex-1 text-sm">
          <b>Glossário na análise por IA:</b> {na ? <span className="text-ok">ligado</span> : <span className="text-muted">desligado</span>}
          <div className="text-xs text-muted">
            Ligado, as próximas análises enviam os termos confirmados nos trechos em que aparecem. Para refazer o caso, rode a Análise por LLM de novo: só as
            conversas com algum termo são refeitas (do primeiro trecho com termo em diante); o resto é reaproveitado.
          </div>
        </div>
        {admin ? (
          <button className={clsx("btn", !na && "btn-primary")} disabled={ligar.isPending} onClick={() => ligar.mutate(!na)}>
            {na ? "Desligar" : "Ligar na análise"}
          </button>
        ) : (
          <span className="text-xs text-faint">Só o administrador liga ou desliga.</span>
        )}
      </div>

      <div className="card flex flex-wrap items-center gap-3 p-4">
        <BookOpen className="size-4 text-accent" />
        <div className="flex-1 text-sm">
          <b>Glossário na transcrição (Whisper):</b> {nt ? <span className="text-ok">ligado</span> : <span className="text-muted">desligado</span>}
          <div className="text-xs text-muted">
            Ligado, o Whisper recebe só a grafia dos nomes dos investigados, dos termos confirmados e dos apelidos confirmados em Pessoas (sem significado, sem
            briefing), para escrevê-los certo. Gera uma versão à parte (terminada em “:glossario”) que não substitui nada: compare às cegas com a versão sem
            glossário antes de adotar. Em áudio ruim, pode “ouvir” um nome que não foi dito.
          </div>
        </div>
        {admin ? (
          <button className={clsx("btn", !nt && "btn-primary")} disabled={ligarTr.isPending} onClick={() => ligarTr.mutate(!nt)}>
            {nt ? "Desligar" : "Ligar na transcrição"}
          </button>
        ) : (
          <span className="text-xs text-faint">Só o administrador liga ou desliga.</span>
        )}
      </div>

      {isLoading || !data ? (
        <Carregando />
      ) : data.length === 0 ? (
        <Vazio titulo="Nenhum experimento ainda">Rotule a amostra e confirme termos do glossário antes do primeiro experimento.</Vazio>
      ) : (
        <div className="space-y-2">
          {data.map((e) => (
            <Experimento key={e.id} e={e} />
          ))}
        </div>
      )}
    </div>
  );
}

export default function Calibracao() {
  const { podeEditar, admin } = useAuth();
  const [sp, setSp] = useSearchParams();
  const aba = (sp.get("aba") as Aba) || "amostra";
  const [rotulando, setRotulando] = useState<number | null>(null);
  const qc = useQueryClient();
  return (
    <div className="flex h-full flex-col">
      <Cabecalho titulo="Calibração da IA" sub="Medir onde a IA erra neste caso e ensinar a ela os termos do caso, com experimento antes de aplicar.">
        <Segmentado
          valor={aba}
          onChange={(v) => setSp({ aba: v }, { replace: true })}
          opcoes={[
            { valor: "amostra", rotulo: "Amostra e relatório" },
            { valor: "glossario", rotulo: "Glossário" },
            { valor: "experimentos", rotulo: "Experimentos" },
          ]}
        />
      </Cabecalho>
      <div className="min-h-0 flex-1 overflow-y-auto p-6">
        {aba === "amostra" && <AbaAmostra podeEditar={podeEditar} admin={admin} onRotular={setRotulando} />}
        {aba === "glossario" && <GlossarioCaso podeEditar={podeEditar} />}
        {aba === "experimentos" && <AbaExperimentos podeEditar={podeEditar} admin={admin} />}
      </div>
      {rotulando != null && (
        <Rotulagem
          amostraId={rotulando}
          podeEditar={podeEditar}
          onSair={() => {
            setRotulando(null);
            qc.invalidateQueries({ queryKey: ["calibracao-relatorio"] });
            qc.invalidateQueries({ queryKey: ["calibracao-amostras"] });
          }}
        />
      )}
    </div>
  );
}
