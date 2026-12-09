import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { Clock, Coins, Gauge, Globe, Info, PhoneCall } from "lucide-react";
import { useMemo } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "@/api/client";
import type { ConsumoIa as TConsumo, ProvedorConsumo, TarefaConsumo } from "@/api/types";
import EChart from "@/components/EChart";
import { Cabecalho } from "@/components/Layout";
import { Carregando, Erro, Kpi, Segmentado, Vazio } from "@/components/ui";
import { useCaso } from "@/lib/caso";
import { dataHora, horas, num, pct } from "@/lib/format";
import { usePreferencia } from "@/lib/preferencias";
import { cor } from "@/lib/theme";
import { useOperacoes } from "./fontes/janelas";
import { Bloco, Linha, Nada } from "./painel/comum";

// Painel do consumo de IA (tabela uso_ia, uma linha por chamada ao modelo). A divisão principal é o provedor, porque
// é ela que decide custo e se o conteúdo saiu da máquina: Ollama local não custa nem sai; Azure e APIs compatíveis
// com a OpenAI podem custar e, fora da rede da instituição, só rodam com autorização registrada no caso.

type Tipo = "ollama" | "openai_compat" | "azure" | "?";
type Metrica = "tokens" | "custo" | "chamadas";
const TIPOS: Tipo[] = ["ollama", "openai_compat", "azure", "?"];
const TIPO: Record<Tipo, string> = {
  ollama: "Ollama",
  openai_compat: "Compatível com a OpenAI",
  azure: "Azure OpenAI",
  "?": "Sem perfil (histórico)",
};
// Cores validadas (daltonismo e contraste) para os fundos claro e escuro; o histórico sem perfil fica neutro.
const CORES: Record<"claro" | "escuro", Record<Tipo, string>> = {
  claro: { ollama: "#1baf7a", openai_compat: "#2a78d6", azure: "#eb6834", "?": "#94a3b8" },
  escuro: { ollama: "#199e70", openai_compat: "#3987e5", azure: "#d95926", "?": "#64748b" },
};
const FINALIDADE: Record<string, string> = {
  triagem: "Triagem das conversas",
  fatos: "Síntese: fatos",
  conclusao: "Relatório: rascunho da conclusão",
  dossie: "Síntese: dossiês",
  dossie_juncao: "Síntese: junção do dossiê",
  descricao_imagem: "Descrição de imagens",
  analise_video: "Análise de vídeos",
  pergunta: "Pergunte à IA",
  relacao: "Rede: relação entre pessoas",
  papel: "Rede: papel da pessoa",
  identificacao: "Pessoas: identificação",
  entidades_briefing: "Pessoas do briefing",
  briefing: "Pessoas do briefing",
  glossario: "Glossário",
};
const ORIGEM: Record<string, string> = { pergunta: "Pergunte à IA", medir_perguntas: "Medição das perguntas (CLI)" };
const ESTADO: Record<string, { rotulo: string; classe: string }> = {
  ok: { rotulo: "respondidas", classe: "text-ok" },
  cortada: { rotulo: "cortadas pelo limite ou em repetição", classe: "text-warn" },
  filtro: { rotulo: "barradas pelo filtro de conteúdo", classe: "text-warn" },
  falha: { rotulo: "com erro", classe: "text-danger" },
};
const PERIODOS = [
  { valor: "7", rotulo: "7 dias" },
  { valor: "30", rotulo: "30 dias" },
  { valor: "90", rotulo: "90 dias" },
  { valor: "365", rotulo: "12 meses" },
  { valor: "tudo", rotulo: "Tudo" },
];

const compacto = new Intl.NumberFormat("pt-BR", { notation: "compact", maximumFractionDigits: 1 });
const tok = (n: number) => (n < 10_000 ? num(n) : compacto.format(n));
function usd(v: number | null | undefined): string {
  if (v == null) return "—";
  if (v > 0 && v < 0.01) return "< US$ 0,01";
  return v.toLocaleString("pt-BR", { style: "currency", currency: "USD", maximumFractionDigits: v < 100 ? 2 : 0 });
}
const tokens = (x: { tokens_entrada: number; tokens_saida: number }) => x.tokens_entrada + x.tokens_saida;

/** "+12%" comparado ao período anterior (nada quando não há base). */
function variacao(atual: number, antes: number | null | undefined): string | null {
  if (!antes) return null;
  const v = ((atual - antes) / antes) * 100;
  return `${v >= 0 ? "+" : ""}${v.toFixed(0)}%`;
}

/** Dias (AAAA-MM-DD) do primeiro ao último, para o gráfico não pular os dias sem uso. */
function serieDias(inicio: string, fim: string): string[] {
  const out: string[] = [];
  const d = new Date(`${inicio}T12:00:00Z`);
  const f = new Date(`${fim}T12:00:00Z`);
  while (d <= f && out.length < 4000) {
    out.push(d.toISOString().slice(0, 10));
    d.setUTCDate(d.getUTCDate() + 1);
  }
  return out;
}

function hojeNoFuso(fuso: string): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: fuso, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
}

export default function ConsumoIa() {
  const [sp, setSp] = useSearchParams();
  const periodo = sp.get("periodo") ?? "30";
  const escopo = sp.get("escopo") === "todos" ? "todos" : "caso";
  const metrica = (["tokens", "custo", "chamadas"].includes(sp.get("metrica") ?? "") ? sp.get("metrica") : "tokens") as Metrica;
  const mudar = (k: string, v: string) =>
    setSp(
      (p) => {
        p.set(k, v);
        return p;
      },
      { replace: true },
    );
  const { caso } = useCaso();
  const dias = periodo === "tudo" ? undefined : periodo;
  const { data, isLoading, error } = useQuery({
    queryKey: ["consumo-ia", escopo, dias, escopo === "caso" ? caso?.slug : null],
    queryFn: () => api.get<TConsumo>(escopo === "todos" ? "/llm/consumo/todos" : "/llm/consumo", dias ? { dias } : {}),
    staleTime: 30_000,
  });

  return (
    <div className="flex h-full flex-col">
      <Cabecalho
        titulo="Consumo de IA"
        sub="Tokens, custo e chamadas ao modelo por provedor, finalidade e tarefa (cada tentativa conta, inclusive as que falham)"
      >
        <Segmentado
          valor={escopo}
          opcoes={[
            { valor: "caso", rotulo: "Este caso" },
            { valor: "todos", rotulo: "Todos os casos" },
          ]}
          onChange={(v) => mudar("escopo", v)}
        />
        <Segmentado valor={periodo} opcoes={PERIODOS} onChange={(v) => mudar("periodo", v)} />
      </Cabecalho>
      <div className="min-h-0 flex-1 overflow-y-auto p-4 md:p-6">
        {error ? (
          <Erro erro={error} />
        ) : isLoading || !data ? (
          <Carregando />
        ) : data.totais.chamadas === 0 ? (
          <Vazio titulo="Nenhuma chamada à IA no período">
            {escopo === "caso" ? "Escolha um período maior ou veja todos os casos." : "Escolha um período maior."}
            {data.sem_registro.length > 0 && <SemRegistro casos={data.sem_registro} />}
          </Vazio>
        ) : (
          <Conteudo d={data} escopo={escopo} metrica={metrica} periodo={periodo} aoMetrica={(m) => mudar("metrica", m)} casoAtual={caso?.slug} />
        )}
      </div>
    </div>
  );
}

function Conteudo({
  d,
  escopo,
  metrica,
  periodo,
  aoMetrica,
  casoAtual,
}: {
  d: TConsumo;
  escopo: "caso" | "todos";
  metrica: Metrica;
  periodo: string;
  aoMetrica: (m: Metrica) => void;
  casoAtual?: string;
}) {
  const t = d.totais;
  const total = tokens(t);
  const ant = d.anterior;
  const nomePeriodo = PERIODOS.find((p) => p.valor === periodo)?.rotulo;
  const comparacao = ant ? variacao(total, tokens(ant)) : null;
  const tokS = t.segundos ? t.tokens_saida / t.segundos : null;
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        <Kpi
          rotulo="Tokens"
          valor={tok(total)}
          icone={<Gauge />}
          detalhe={
            <>
              {tok(t.tokens_entrada)} entrada · {tok(t.tokens_saida)} saída
              {comparacao && (
                <div title={`${nomePeriodo} anteriores: ${num(tokens(ant!))} tokens`}>
                  {comparacao} sobre os {nomePeriodo} anteriores
                </div>
              )}
            </>
          }
        />
        <Kpi
          rotulo="Custo estimado"
          valor={usd(t.custo_usd ?? 0)}
          icone={<Coins />}
          tom={t.remotas_sem_preco ? "warn" : "accent-2"}
          detalhe={
            t.remotas_sem_preco ? (
              <span className="text-warn">{num(t.remotas_sem_preco)} chamadas externas sem preço no perfil: custo subestimado</span>
            ) : (
              "pelo preço de cada perfil na hora da chamada; Ollama local não custa"
            )
          }
        />
        <Kpi
          rotulo="Chamadas"
          valor={num(t.chamadas)}
          icone={<PhoneCall />}
          tom={t.falhas ? "warn" : "ok"}
          detalhe={t.falhas ? `${num(t.falhas)} sem resposta útil (${pct(t.falhas, t.chamadas)})` : "todas respondidas"}
        />
        <Kpi
          rotulo="Saiu da instituição"
          valor={tok(t.remotos)}
          icone={<Globe />}
          tom={t.remotos ? "warn" : "ok"}
          detalhe={t.remotos ? `${pct(t.remotos, total)} dos tokens foram a provedor externo` : "nenhum token foi a provedor externo"}
        />
        <Kpi
          rotulo="Tempo de IA"
          valor={horas(t.segundos)}
          icone={<Clock />}
          detalhe={tokS ? `≈ ${num(Math.round(tokS))} tokens de saída por segundo` : "soma do tempo das chamadas"}
        />
      </div>

      <PorDia d={d} metrica={metrica} aoMetrica={aoMetrica} />

      <div className="grid gap-4 xl:grid-cols-[3fr_2fr]">
        <Provedores lista={d.provedores} />
        <Bloco titulo="Por finalidade" sub="O que foi pedido ao modelo (tokens de entrada + saída)">
          <Ranking itens={d.finalidades.map((f) => ({ chave: f.finalidade, rotulo: FINALIDADE[f.finalidade] ?? f.finalidade, ...f }))} />
        </Bloco>
      </div>

      <div className="grid gap-4 xl:grid-cols-[3fr_2fr]">
        <Tarefas lista={d.tarefas} escopo={escopo} casoAtual={casoAtual} />
        <Origens d={d} />
      </div>

      {escopo === "todos" && <Casos d={d} />}

      <div className="flex items-start gap-2 text-xs text-muted">
        <Info className="mt-0.5 size-3.5 shrink-0" />
        <div className="space-y-1">
          <p>
            Datas no fuso {d.fuso}. Contam as chamadas feitas pelas tarefas e pelo Pergunte à IA; o teste de perfil (texto sintético, fora de caso) não entra.
            Pedido idêntico reaproveitado não chama o modelo e não aparece.
          </p>
          {t.historicas > 0 && (
            <p>
              {num(t.historicas)} chamadas até {dataHora(t.historico_ate)} foram reconstituídas do que cada parte guardava antes deste registro: fora da triagem
              não se sabe o perfil (por isso "sem perfil"), e falhas e pedidos refeitos daquele período não aparecem.
            </p>
          )}
          {d.sem_registro.length > 0 && <SemRegistro casos={d.sem_registro} />}
        </div>
      </div>
    </div>
  );
}

function SemRegistro({ casos }: { casos: string[] }) {
  return <p className="text-warn">Fora da conta (caso ainda não aberto nesta versão ou banco inacessível): {casos.join(", ")}.</p>;
}

function PorDia({ d, metrica, aoMetrica }: { d: TConsumo; metrica: Metrica; aoMetrica: (m: Metrica) => void }) {
  const [tema] = usePreferencia("aparencia.tema");
  const cores = CORES[tema === "claro" ? "claro" : "escuro"];
  const opcao = useMemo(() => {
    const valor = (x: TConsumo["por_dia"][number]) => (metrica === "custo" ? (x.custo_usd ?? 0) : metrica === "chamadas" ? x.chamadas : tokens(x));
    const lista = d.por_dia;
    const inicio = d.desde
      ? new Intl.DateTimeFormat("en-CA", { timeZone: d.fuso, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(d.desde))
      : lista.reduce((m, x) => (x.dia < m ? x.dia : m), lista[0]?.dia ?? hojeNoFuso(d.fuso));
    let eixo = serieDias(inicio, hojeNoFuso(d.fuso));
    // Mais de seis meses: barras por mês (as diárias ficariam finas demais para ler)
    const porMes = eixo.length > 186;
    const chave = (dia: string) => (porMes ? dia.slice(0, 7) : dia);
    if (porMes) eixo = [...new Set(eixo.map(chave))];
    const presentes = TIPOS.filter((tp) => lista.some((x) => x.tipo === tp));
    const series = presentes.map((tp) => {
      const soma = new Map<string, number>();
      for (const x of lista) if (x.tipo === tp) soma.set(chave(x.dia), (soma.get(chave(x.dia)) ?? 0) + valor(x));
      return {
        name: TIPO[tp],
        type: "bar" as const,
        stack: "t",
        barMaxWidth: 28,
        // fresta da cor da superfície entre os segmentos empilhados; cantos arredondados só no fim de cada barra
        itemStyle: { color: cores[tp], borderColor: cor("surface"), borderWidth: 1 },
        emphasis: { focus: "series" as const },
        data: eixo.map((k) => soma.get(k) ?? 0),
      };
    });
    const fmt = (v: number) => (metrica === "custo" ? usd(v) : metrica === "chamadas" ? num(v) : tok(v));
    const rotuloEixo = (k: string) => {
      const [y, m, dd] = k.split("-");
      return porMes ? `${m}/${y.slice(2)}` : `${dd}/${m}`;
    };
    return {
      grid: { left: 56, right: 16, top: 36, bottom: 28 },
      legend: { top: 0, left: 0, data: presentes.map((tp) => TIPO[tp]) },
      tooltip: {
        trigger: "axis" as const,
        axisPointer: { type: "shadow" as const },
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        formatter: (p: any) => {
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          const ps: any[] = Array.isArray(p) ? p : [p];
          const linhas = ps.filter((p) => p.value).map((p) => `${p.marker} ${p.seriesName}: <b>${fmt(p.value)}</b>`);
          const soma = ps.reduce((s, p) => s + (p.value || 0), 0);
          const [y, m, dd] = String(ps[0]?.axisValue ?? "").split("-");
          const titulo = porMes ? `${m}/${y}` : `${dd}/${m}/${y}`;
          return [`<b>${titulo}</b>`, ...(linhas.length ? linhas : ["sem uso"]), linhas.length > 1 ? `Total: <b>${fmt(soma)}</b>` : ""]
            .filter(Boolean)
            .join("<br/>");
        },
      },
      xAxis: { type: "category" as const, data: eixo, axisLabel: { formatter: rotuloEixo, hideOverlap: true } },
      yAxis: { type: "value" as const, axisLabel: { formatter: fmt } },
      series: series.map((s, i) => (i === series.length - 1 ? { ...s, itemStyle: { ...s.itemStyle, borderRadius: [4, 4, 0, 0] } } : s)),
    };
  }, [d, metrica, cores]);

  return (
    <Bloco
      titulo={metrica === "custo" ? "Custo por dia" : metrica === "chamadas" ? "Chamadas por dia" : "Tokens por dia"}
      sub="Empilhado por provedor"
      acoes={
        <Segmentado
          valor={metrica}
          opcoes={[
            { valor: "tokens", rotulo: "Tokens" },
            { valor: "custo", rotulo: "Custo" },
            { valor: "chamadas", rotulo: "Chamadas" },
          ]}
          onChange={aoMetrica}
        />
      }
    >
      <EChart opcao={opcao} altura={280} />
    </Bloco>
  );
}

function Selo({ tipo }: { tipo: string | null }) {
  const [tema] = usePreferencia("aparencia.tema");
  const tp = (tipo ?? "?") as Tipo;
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
      <span className="size-2.5 shrink-0 rounded-sm" style={{ background: CORES[tema === "claro" ? "claro" : "escuro"][tp] ?? CORES.escuro["?"] }} />
      {TIPO[tp] ?? tipo}
    </span>
  );
}

function Provedores({ lista }: { lista: ProvedorConsumo[] }) {
  return (
    <Bloco titulo="Por provedor e modelo" sub="Perfil usado em cada chamada; local = Ollama ou servidor na rede da instituição">
      {!lista.length ? (
        <Nada />
      ) : (
        <div className="-mx-4 overflow-x-auto">
          <table className="w-full min-w-[640px] text-sm">
            <thead className="text-left">
              <tr className="[&>th]:label [&>th]:px-4 [&>th]:py-2">
                <th>Provedor</th>
                <th>Perfil · modelo</th>
                <th className="text-right">Chamadas</th>
                <th className="text-right" title="entrada / saída">
                  Tokens
                </th>
                <th className="text-right">Custo</th>
                <th className="text-right" title="Tokens de saída por segundo de chamada">
                  Velocidade
                </th>
              </tr>
            </thead>
            <tbody>
              {lista.map((p) => (
                <tr key={`${p.perfil}|${p.tipo}|${p.modelo}|${p.remoto}`} className="border-t border-border/60 [&>td]:px-4 [&>td]:py-2">
                  <td>
                    <Selo tipo={p.tipo} />
                    <div className={clsx("text-[0.6875rem]", p.remoto ? "text-warn" : "text-faint")}>
                      {p.remoto == null ? "local ou externo: não registrado" : p.remoto ? "externo" : "local"}
                    </div>
                  </td>
                  <td className="max-w-[16rem]">
                    <div className="truncate">{p.perfil ?? "—"}</div>
                    <div className="truncate font-mono text-[0.6875rem] text-muted">{p.modelo}</div>
                  </td>
                  <td className="text-right tabular-nums">
                    {num(p.chamadas)}
                    {p.falhas > 0 && <div className="text-[0.6875rem] text-warn">{num(p.falhas)} sem resposta</div>}
                  </td>
                  <td className="text-right tabular-nums">
                    {tok(tokens(p))}
                    <div className="text-[0.6875rem] text-muted">
                      {tok(p.tokens_entrada)} / {tok(p.tokens_saida)}
                    </div>
                  </td>
                  <td className="text-right tabular-nums">
                    {p.custo_usd == null ? <span className="text-faint">{p.remoto ? "sem preço" : "—"}</span> : usd(p.custo_usd)}
                  </td>
                  <td className="text-right tabular-nums text-muted">{p.segundos ? `${num(Math.round(p.tokens_saida / p.segundos))} tok/s` : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Bloco>
  );
}

function Ranking({
  itens,
}: {
  itens: { chave: string; rotulo: string; tokens_entrada: number; tokens_saida: number; chamadas: number; custo_usd: number | null }[];
}) {
  if (!itens.length) return <Nada />;
  const max = Math.max(...itens.map(tokens));
  return (
    <div className="space-y-0.5">
      {itens.map((f) => (
        <Linha
          key={f.chave}
          rotulo={f.rotulo}
          valor={tokens(f)}
          max={max}
          titulo={`${num(tokens(f))} tokens · ${num(f.chamadas)} chamadas${f.custo_usd ? ` · ${usd(f.custo_usd)}` : ""}`}
          detalhe={`${num(f.chamadas)} cham.${f.custo_usd ? ` · ${usd(f.custo_usd)}` : ""}`}
        />
      ))}
    </div>
  );
}

function Origens({ d }: { d: TConsumo }) {
  const { data: ops } = useOperacoes();
  const titulo = (o: string) => ORIGEM[o] ?? ops?.find((x) => x.nome === o)?.titulo ?? o;
  const estados = Object.entries(d.estados).sort((a, b) => b[1] - a[1]);
  return (
    <Bloco titulo="Por operação" sub="Quem pediu: tarefa da Central/Fontes ou pergunta no leitor">
      <Ranking itens={d.origens.map((o) => ({ chave: o.origem, rotulo: titulo(o.origem), ...o }))} />
      <div className="mt-3 border-t border-border/60 pt-3">
        <div className="label mb-1.5">Situação das chamadas</div>
        <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs">
          {estados.map(([e, n]) => (
            <span key={e} className="tabular-nums">
              <b className={ESTADO[e]?.classe}>{num(n)}</b> <span className="text-muted">{ESTADO[e]?.rotulo ?? e}</span>
            </span>
          ))}
        </div>
      </div>
    </Bloco>
  );
}

function Tarefas({ lista, escopo, casoAtual }: { lista: TarefaConsumo[]; escopo: "caso" | "todos"; casoAtual?: string }) {
  const { data: ops } = useOperacoes();
  const nome = (t: TarefaConsumo) =>
    t.titulo ??
    (t.ref?.startsWith("pergunta|") ? `Pergunta #${t.ref.split("|")[1]}` : (ORIGEM[t.origem] ?? ops?.find((x) => x.nome === t.origem)?.titulo ?? t.origem));
  return (
    <Bloco titulo="O que mais consumiu" sub="Tarefas e perguntas do período, pelos tokens (histórico reconstituído não tem tarefa)">
      {!lista.length ? (
        <Nada texto="Nenhuma tarefa registrada no período." />
      ) : (
        <div className="-mx-4 overflow-x-auto">
          <table className="w-full min-w-[560px] text-sm">
            <thead className="text-left">
              <tr className="[&>th]:label [&>th]:px-4 [&>th]:py-2">
                <th>Tarefa</th>
                {escopo === "todos" && <th>Caso</th>}
                <th>Quando</th>
                <th className="text-right">Chamadas</th>
                <th className="text-right">Tokens</th>
                <th className="text-right">Custo</th>
              </tr>
            </thead>
            <tbody>
              {lista.map((t) => (
                <tr key={`${t.caso}|${t.tarefa_id}|${t.ref}|${t.origem}`} className="border-t border-border/60 [&>td]:px-4 [&>td]:py-2">
                  <td className="max-w-[18rem]">
                    {t.tarefa_id && t.caso === casoAtual ? (
                      <Link to={`/tarefas/${t.tarefa_id}`} className="block truncate text-accent hover:underline">
                        #{t.tarefa_id} {nome(t)}
                      </Link>
                    ) : (
                      <div className="truncate">
                        {t.tarefa_id ? `#${t.tarefa_id} ` : ""}
                        {nome(t)}
                      </div>
                    )}
                    <div className="text-[0.6875rem] text-muted">{t.usuario ?? "—"}</div>
                  </td>
                  {escopo === "todos" && <td className="max-w-[10rem] truncate text-muted">{t.caso}</td>}
                  <td className="whitespace-nowrap text-muted">{dataHora(t.primeira)}</td>
                  <td className="text-right tabular-nums">{num(t.chamadas)}</td>
                  <td className="text-right tabular-nums">{tok(tokens(t))}</td>
                  <td className="text-right tabular-nums">{t.custo_usd == null ? <span className="text-faint">—</span> : usd(t.custo_usd)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Bloco>
  );
}

function Casos({ d }: { d: TConsumo }) {
  return (
    <Bloco titulo="Por caso" sub="Somente casos com consumo no período">
      <div className="-mx-4 overflow-x-auto">
        <table className="w-full min-w-[560px] text-sm">
          <thead className="text-left">
            <tr className="[&>th]:label [&>th]:px-4 [&>th]:py-2">
              <th>Caso</th>
              <th>Última chamada</th>
              <th className="text-right">Chamadas</th>
              <th className="text-right">Tokens</th>
              <th className="text-right">Externos</th>
              <th className="text-right">Custo</th>
            </tr>
          </thead>
          <tbody>
            {d.casos.map((c) => (
              <tr key={c.caso} className="border-t border-border/60 [&>td]:px-4 [&>td]:py-2">
                <td className="max-w-[18rem] truncate" title={c.caso}>
                  {c.nome}
                </td>
                <td className="whitespace-nowrap text-muted">{dataHora(c.ultima)}</td>
                <td className="text-right tabular-nums">{num(c.chamadas)}</td>
                <td className="text-right tabular-nums">{tok(tokens(c))}</td>
                <td className={clsx("text-right tabular-nums", c.remotos ? "text-warn" : "text-faint")}>{c.remotos ? tok(c.remotos) : "—"}</td>
                <td className="text-right tabular-nums">{c.custo_usd == null ? <span className="text-faint">—</span> : usd(c.custo_usd)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Bloco>
  );
}
