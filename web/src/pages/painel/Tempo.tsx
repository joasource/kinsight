import { Flame } from "lucide-react";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import type { PainelTempo } from "@/api/types";
import EChart from "@/components/EChart";
import { data, DIAS_CURTOS, num, pct, TIPO_ITEM } from "@/lib/format";
import { rotuloChave } from "@/lib/llm";
import { cor } from "@/lib/theme";
import { Bloco, blocos, COR_TIPO, Linha, mesCurto, meses, Nada, ultimoDia, useExplorar } from "./comum";

const FAIXAS = [
  { k: "madrugada", rotulo: "Madrugada (0–6h)", de: 0, ate: 5 },
  { k: "manha", rotulo: "Manhã (6–12h)", de: 6, ate: 11 },
  { k: "tarde", rotulo: "Tarde (12–18h)", de: 12, ate: 17 },
  { k: "noite", rotulo: "Noite (18–24h)", de: 18, ate: 23 },
];

const dia = (s: string) => new Date(s + "T00:00:00Z").getTime();

function Habitos({ d }: { d: PainelTempo }) {
  const explorar = useExplorar();
  const [tipo, setTipo] = useState<string>("");
  const tipos = [...new Set(d.calor.map((c) => c.tipo))];
  const opcao = useMemo(() => {
    const m = [...Array(7)].map(() => Array(24).fill(0) as number[]);
    for (const c of d.calor) if (!tipo || c.tipo === tipo) m[c.dia][c.hora] += c.n;
    let max = 1;
    const pts: number[][] = [];
    m.forEach((l, di) => l.forEach((v, h) => (pts.push([h, di, v]), (max = Math.max(max, v)))));
    return {
      tooltip: { formatter: (x: { value: number[] }) => `${DIAS_CURTOS[x.value[1]]} ${String(x.value[0]).padStart(2, "0")}h: <b>${num(x.value[2])}</b> itens` },
      grid: { left: 40, right: 8, top: 8, bottom: 24 },
      xAxis: { type: "category", data: [...Array(24).keys()].map((h) => `${h}h`), splitArea: { show: false } },
      yAxis: { type: "category", data: DIAS_CURTOS, inverse: true },
      visualMap: { show: false, min: 0, max, inRange: { color: [cor("surface-2"), cor("accent")] } },
      series: [{ type: "heatmap", data: pts, itemStyle: { borderColor: cor("surface"), borderWidth: 2, borderRadius: 3 } }],
    };
  }, [d, tipo]);
  return (
    <Bloco
      titulo="Hábitos: dia da semana × hora"
      sub="Horário local. Clique numa célula para ver os itens."
      acoes={
        <select className="input py-1 text-xs" value={tipo} onChange={(e) => setTipo(e.target.value)}>
          <option value="">Todos os tipos</option>
          {tipos.map((t) => (
            <option key={t} value={t}>
              {TIPO_ITEM[t] ?? t}
            </option>
          ))}
        </select>
      }
    >
      <EChart
        opcao={opcao as never}
        altura={250}
        eventos={{
          click: (e: { value: number[] }) =>
            explorar({
              dia_semana: String(e.value[1]),
              hora_de: String(e.value[0]),
              hora_ate: String(e.value[0]),
              ...(tipo ? { itens: tipo } : {}),
            }),
        }}
      />
    </Bloco>
  );
}

function Periodo({ d }: { d: PainelTempo }) {
  const explorar = useExplorar();
  const totalFaixas = Object.values(d.faixas).reduce((a, b) => a + b, 0);
  return (
    <Bloco titulo="Período do dia">
      {FAIXAS.map((f) => (
        <Linha
          key={f.k}
          rotulo={f.rotulo}
          valor={d.faixas[f.k] ?? 0}
          max={Math.max(1, ...Object.values(d.faixas))}
          detalhe={pct(d.faixas[f.k] ?? 0, totalFaixas)}
          cor={f.k === "madrugada" ? "color-mix(in srgb, var(--warn) 22%, transparent)" : undefined}
          onClick={() => explorar({ hora_de: String(f.de), hora_ate: String(f.ate) })}
        />
      ))}
    </Bloco>
  );
}

function Picos({ d }: { d: PainelTempo }) {
  const explorar = useExplorar();
  return (
    <Bloco titulo="Picos de atividade" sub="Dias com volume anormal (z-score ≥ 3) e o assunto predominante segundo a IA">
      {d.picos.length === 0 && <Nada texto="Nenhum pico detectado." />}
      <div className="grid gap-x-4 md:grid-cols-2 xl:grid-cols-3">
        {d.picos.map((r) => (
          <button
            key={r.dia}
            onClick={() => explorar({ de: r.dia, ate: r.dia })}
            className="flex w-full items-center gap-3 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-surface-2"
          >
            <Flame className="size-4 shrink-0" style={{ color: r.z >= 5 ? "var(--danger)" : "var(--warn)" }} />
            <span className="w-20 font-medium tabular-nums">{data(r.dia)}</span>
            <span className="min-w-0 flex-1 truncate text-xs text-muted">{r.categoria ? rotuloChave(r.categoria) : `${r.conversas} conversas`}</span>
            <span className="w-12 text-right font-mono text-xs tabular-nums">{num(r.n)}</span>
          </button>
        ))}
      </div>
    </Bloco>
  );
}

function Cobertura({ d }: { d: PainelTempo }) {
  // Cobertura de cada fonte (barra do início ao fim) com as lacunas de 7+ dias marcadas por cima.
  const opcao = useMemo(() => {
    const nomes = d.cobertura.map((c) => c.rotulo || `Fonte ${c.fonte_id}`);
    return {
      tooltip: {
        formatter: (p: { seriesName: string; value: number[]; data: { txt: string } }) => p.data.txt,
      },
      grid: { left: 130, right: 16, top: 8, bottom: 28 },
      xAxis: { type: "time" },
      yAxis: { type: "category", data: nomes, axisLabel: { width: 120, overflow: "truncate" } },
      series: [
        {
          name: "Período",
          type: "custom",
          renderItem: barraTempo(cor("accent"), 0.55),
          encode: { x: [0, 1], y: 2 },
          data: d.cobertura.map((c, i) => ({
            value: [dia(c.inicio), dia(c.fim) + 86400000, i],
            txt: `<b>${nomes[i]}</b><br/>${data(c.inicio)} – ${data(c.fim)}<br/>${num(c.dias_ativos)} dias com atividade · ${c.lacunas.length} lacuna(s)`,
          })),
        },
        {
          name: "Lacuna",
          type: "custom",
          renderItem: barraTempo(cor("danger"), 0.55),
          encode: { x: [0, 1], y: 2 },
          data: d.cobertura.flatMap((c, i) =>
            c.lacunas.map((l) => ({
              value: [dia(l.de) + 86400000, dia(l.ate), i],
              txt: `Lacuna de ${l.dias} dias sem itens<br/>${data(l.de)} → ${data(l.ate)}`,
            })),
          ),
        },
      ],
    };
  }, [d]);
  return (
    <Bloco
      titulo="Cobertura de cada fonte"
      sub="Do primeiro ao último item de cada extração; em vermelho, períodos de 7 dias ou mais sem nenhum item (podem indicar apagamento ou troca de aparelho)"
    >
      {d.cobertura.length === 0 ? <Nada /> : <EChart opcao={opcao as never} altura={Math.max(110, d.cobertura.length * 34 + 40)} />}
    </Bloco>
  );
}

function Apagados({ d }: { d: PainelTempo }) {
  const explorar = useExplorar();
  const op = useMemo(() => {
    const mesesAp = meses(d.apagados_mes.map((x) => x.mes));
    const tiposAp = [...new Set(d.apagados_mes.map((x) => x.tipo))];
    const grafico = {
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
      legend: { top: 0, right: 0 },
      grid: { left: 40, right: 8, top: 28, bottom: 24 },
      xAxis: { type: "category", data: mesesAp.map(mesCurto) },
      yAxis: { type: "value" },
      series: tiposAp.map((t) => ({
        name: TIPO_ITEM[t] ?? t,
        type: "bar",
        stack: "a",
        barMaxWidth: 22,
        itemStyle: { color: COR_TIPO[t] ?? COR_TIPO.outro },
        data: mesesAp.map((ms) => d.apagados_mes.find((x) => x.mes === ms && x.tipo === t)?.n ?? 0),
      })),
    };
    return { grafico, mesesAp };
  }, [d]);
  return (
    <Bloco
      titulo="Itens apagados ao longo do tempo"
      sub="Recuperados pela extração. Concentrações repentinas podem indicar apagamento deliberado. Clique num mês."
    >
      {d.exclusoes_massa.map((m) => (
        <div key={`${m.fonte_id}-${m.dia}`} className="mb-2 text-xs text-warn">
          Exclusão em massa na conta Google ({m.rotulo ?? `fonte #${m.fonte_id}`}): {num(m.quantas)} registros distintos
          {m.linhas ? ` (${num(m.linhas)} linhas no arquivo do Google)` : ""} de atividades apagadas em {m.dia.split("-").reverse().join("/")}. Não são itens:
          ficam só as marcas.
        </div>
      ))}
      {d.apagados_mes.length === 0 ? (
        <Nada texto="Nenhum item apagado." />
      ) : (
        <EChart
          opcao={op.grafico as never}
          altura={240}
          eventos={{
            click: (e: { dataIndex: number }) => {
              const m = op.mesesAp[e.dataIndex];
              explorar({ apagado: "true", de: `${m}-01`, ate: ultimoDia(m) });
            },
          }}
        />
      )}
    </Bloco>
  );
}

function ApagadosConversas({ d }: { d: PainelTempo }) {
  const nav = useNavigate();
  return (
    <Bloco titulo="Conversas com mais apagados">
      {d.apagados_conversas.length === 0 && <Nada />}
      {d.apagados_conversas.map((c) => (
        <Linha
          key={c.id}
          rotulo={c.conversa}
          valor={c.apagados}
          max={d.apagados_conversas[0].apagados}
          detalhe={pct(c.apagados, c.total)}
          cor="color-mix(in srgb, var(--warn) 20%, transparent)"
          onClick={() => nav(`/conversas/${c.id}`)}
        />
      ))}
    </Bloco>
  );
}

function Direcao({ d }: { d: PainelTempo }) {
  const opcao = useMemo(
    () => ({
      tooltip: { trigger: "axis" },
      legend: { top: 0, right: 0 },
      grid: { left: 44, right: 8, top: 28, bottom: 24 },
      xAxis: { type: "category", data: d.direcao.map((x) => mesCurto(x.mes)) },
      yAxis: { type: "value" },
      series: [
        {
          name: "Enviados pelo titular",
          type: "line",
          smooth: true,
          symbol: "none",
          areaStyle: { opacity: 0.15 },
          itemStyle: { color: cor("accent") },
          data: d.direcao.map((x) => x.enviados),
        },
        {
          name: "Recebidos",
          type: "line",
          smooth: true,
          symbol: "none",
          areaStyle: { opacity: 0.15 },
          itemStyle: { color: cor("accent-2") },
          data: d.direcao.map((x) => x.recebidos),
        },
      ],
    }),
    [d],
  );
  return (
    <Bloco titulo="Enviados × recebidos pelo titular" sub="Por mês; itens sem direção conhecida ficam de fora">
      {d.direcao.length === 0 ? <Nada /> : <EChart opcao={opcao as never} altura={220} />}
    </Bloco>
  );
}

export const BLOCOS_TEMPO = blocos<PainelTempo>("tempo", [
  { id: "tempo-habitos", rotulo: "Hábitos: dia da semana × hora", largura: 4, el: Habitos },
  { id: "tempo-periodo", rotulo: "Período do dia", largura: 2, el: Periodo },
  { id: "tempo-picos", rotulo: "Picos de atividade (com assunto)", largura: 6, el: Picos },
  { id: "tempo-cobertura", rotulo: "Cobertura de cada fonte", largura: 6, el: Cobertura },
  { id: "tempo-apagados", rotulo: "Itens apagados ao longo do tempo", largura: 4, el: Apagados },
  { id: "tempo-apagados-conversas", rotulo: "Conversas com mais apagados", largura: 2, el: ApagadosConversas },
  { id: "tempo-direcao", rotulo: "Enviados × recebidos pelo titular", largura: 6, el: Direcao },
]);

/** Barra horizontal de um intervalo de tempo (série "custom" do ECharts). */
function barraTempo(c: string, alt: number) {
  // O ECharts não exporta o tipo da api do renderItem.
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  return (_p: unknown, api: any) => {
    const ini = api.coord([api.value(0), api.value(2)]);
    const fim = api.coord([api.value(1), api.value(2)]);
    const h = api.size([0, 1])[1] * alt;
    return {
      type: "rect",
      shape: { x: ini[0], y: ini[1] - h / 2, width: Math.max(2, fim[0] - ini[0]), height: h, r: 3 },
      style: { fill: c },
    };
  };
}
