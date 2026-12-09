import { keepPreviousData, useQuery } from "@tanstack/react-query";
import type * as echarts from "echarts";
import { X } from "lucide-react";
import { useCallback, useMemo, useRef, useState } from "react";
import { api } from "@/api/client";
import type { LinhaTempo as Dados } from "@/api/types";
import EChart, { baseTema } from "@/components/EChart";
import { corDaFonte } from "@/components/FontesChips";
import { Erro } from "@/components/ui";
import { GRANULARIDADES_LT, SERIES_LT, type GranularidadeLt, type SerieLt } from "@/lib/analise";
import type { Filtros } from "@/lib/filtros";
import { data, num, TIPO_ITEM } from "@/lib/format";
import { definir } from "@/lib/preferencias";
import { cor } from "@/lib/theme";
import { COR_TIPO, mesCurto } from "@/pages/painel/comum";

// Linha do tempo da página Análise: itens do resultado atual por intervalo, sem o filtro de período (o gráfico mostra
// o recorte e deixa mudá-lo). Arrastar sobre o gráfico ou clicar numa barra filtra de/até (dias inteiros); a roda do
// mouse e a barrinha de baixo só aproximam, sem filtrar.

type Intervalo = Dados["intervalos"][number];

const SOMBRA = "período filtrado";

export const ROTULO_GRANULARIDADE: Record<GranularidadeLt, string> = { auto: "Automática", hora: "Hora", dia: "Dia", semana: "Semana", mes: "Mês" };

/** Rótulo curto do intervalo no eixo: "06/03/24 14h", "06/03/24", "sem. 04/03/24", "mar/24". */
export function rotuloIntervalo(i: Pick<Intervalo, "inicio" | "de">, gran: Dados["granularidade"]): string {
  const d = data(i.de).replace(/\/(\d{2})(\d{2})$/, "/$2");
  if (gran === "hora") return `${d} ${i.inicio.slice(11, 13)}h`;
  if (gran === "semana") return `sem. ${d}`;
  if (gran === "mes") return mesCurto(i.de.slice(0, 7));
  return d;
}

/** Filtro de/até de um arraste do intervalo ``a`` ao ``b`` (em qualquer ordem): do 1º dia de um ao último do outro. */
export function periodoDe(intervalos: Pick<Intervalo, "de" | "ate">[], a: number, b: number): { de: string; ate: string } | null {
  const i = Math.max(0, Math.min(a, b));
  const j = Math.min(intervalos.length - 1, Math.max(a, b));
  if (!intervalos.length || i > j) return null;
  return { de: intervalos[i].de, ate: intervalos[j].ate };
}

/** Intervalos que o filtro de/até toca (para sombrear), ou null se ele não pega nenhum. */
export function faixaDe(intervalos: Pick<Intervalo, "de" | "ate">[], de?: string, ate?: string): [number, number] | null {
  if (!de && !ate) return null;
  const i = intervalos.findIndex((x) => !de || x.ate >= de);
  let j = -1;
  for (let k = intervalos.length - 1; k >= 0; k--)
    if (!ate || intervalos[k].de <= ate) {
      j = k;
      break;
    }
  return i < 0 || j < i ? null : [i, j];
}

/** Intervalo em que cai o instante ``t`` (segundos), ou -1 fora do gráfico. */
export function intervaloDoInstante(intervalos: Pick<Intervalo, "t">[], t: number | null | undefined): number {
  if (t == null || !intervalos.length || t < intervalos[0].t) return -1;
  let k = 0;
  while (k + 1 < intervalos.length && intervalos[k + 1].t <= t) k++;
  return k;
}

export function LinhaTempo({
  filtros,
  set,
  granularidade,
  serie,
  instante,
  fontes,
  nomeFonte,
}: {
  filtros: Filtros;
  set: (f: Partial<Filtros>) => void;
  granularidade: GranularidadeLt;
  serie: SerieLt;
  /** Instante do item destacado (linha vertical no gráfico). */
  instante?: number | null;
  fontes: { id: number }[];
  nomeFonte: (id: number) => string;
}) {
  const semPeriodo = useMemo(() => ({ ...filtros, de: undefined, ate: undefined }), [filtros]);
  const q = useQuery({
    queryKey: ["audios", "linha-tempo", semPeriodo, granularidade, serie],
    queryFn: () => api.get<Dados>("/audios/linha-tempo", { ...semPeriodo, granularidade, serie }),
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });
  const d = q.data;
  const intervalos = useMemo(() => d?.intervalos ?? [], [d]);
  // Aproximação (roda/barrinha) guardada aqui: o gráfico é redesenhado a cada filtro e voltaria ao todo.
  const [zoom, setZoom] = useState<{ chave: string; start: number; end: number } | null>(null);
  const chaveZoom = `${d?.granularidade}|${intervalos[0]?.t}|${intervalos.length}`;
  const zoomAtual = zoom?.chave === chaveZoom ? zoom : null;
  const grafico = useRef<echarts.ECharts | null>(null);
  // O nome da fonte só muda com a lista de fontes (que já redesenha); a função em si é nova a cada render da página.
  const nomeDaFonte = useRef(nomeFonte);
  nomeDaFonte.current = nomeFonte;

  const faixa = faixaDe(intervalos, filtros.de, filtros.ate);
  const [faixaIni, faixaFim] = faixa ?? [-1, -1];
  const marca = intervaloDoInstante(intervalos, instante);

  const opcao = useMemo(() => {
    if (!d) return {};
    const totais = new Map<string, number>();
    for (const i of intervalos) for (const [k, n] of Object.entries(i.series)) totais.set(k, (totais.get(k) ?? 0) + n);
    const chaves = [...totais.keys()].sort((a, b) => totais.get(b)! - totais.get(a)!);
    const nome = (k: string) => (d.serie === "fonte" ? nomeDaFonte.current(Number(k)) : (TIPO_ITEM[k] ?? k));
    const corDe = (k: string) => (d.serie === "fonte" ? corDaFonte(fontes, Number(k)) : (COR_TIPO[k] ?? COR_TIPO.outro));
    const rotulos = intervalos.map((i) => rotuloIntervalo(i, d.granularidade));
    const series = chaves.map((k, n) => ({
      type: "bar" as const,
      name: nome(k),
      stack: "total",
      barCategoryGap: "15%",
      itemStyle: { color: corDe(k) },
      emphasis: { focus: "series" as const },
      data: intervalos.map((i) => i.series[k] ?? 0),
      // A linha do item destacado vai na primeira série (vale para o gráfico todo).
      ...(n === 0 && {
        markLine:
          marca >= 0
            ? {
                silent: true,
                symbol: "none",
                label: { show: false },
                lineStyle: { color: cor("accent"), width: 2, type: "solid" as const },
                data: [{ xAxis: marca }],
              }
            : undefined,
      }),
    }));
    // Sombra do período filtrado: barras de fundo num eixo próprio, sem vão entre elas, para cobrir a largura inteira
    // de cada intervalo (o markArea vai do centro de uma barra ao centro da outra e some num intervalo só).
    const sombra = {
      type: "bar" as const,
      name: SOMBRA,
      xAxisIndex: 1,
      yAxisIndex: 1,
      barCategoryGap: 0,
      silent: true,
      z: 1,
      itemStyle: { color: cor("danger"), opacity: 0.2 },
      tooltip: { show: false },
      data: intervalos.map((_, k) => (k >= faixaIni && k <= faixaFim ? 1 : 0)),
    };
    // Com dois eixos (listas), o gráfico não herda o estilo dos eixos do tema: vai aqui no principal.
    const { xAxis: eixoX, yAxis: eixoY } = baseTema() as { xAxis: { axisLabel: object }; yAxis: object };
    return {
      animation: false,
      grid: { left: 48, right: 16, top: 30, bottom: 58 },
      legend: { top: 0, type: "scroll", data: series.map((x) => x.name) },
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow" },
        formatter: (ps: { dataIndex: number; seriesName: string; value: number; color: string }[]) => {
          const i = intervalos[ps[0]?.dataIndex];
          if (!i) return "";
          const periodo = i.de === i.ate ? data(i.de) : `${data(i.de)} a ${data(i.ate)}`;
          const cab = d.granularidade === "hora" ? `${data(i.de)} ${i.inicio.slice(11, 13)}h` : periodo;
          const linhas = ps
            .filter((p) => p.value && p.seriesName !== SOMBRA)
            .map((p) => `<span style="color:${p.color}">●</span> ${p.seriesName}: <b>${num(p.value)}</b>`);
          return `<b>${cab}</b> · ${num(i.n)} itens<br/>${linhas.join("<br/>")}`;
        },
      },
      xAxis: [
        { ...eixoX, type: "category", data: rotulos, axisLabel: { ...eixoX.axisLabel, hideOverlap: true } },
        { type: "category", data: rotulos, show: false },
      ],
      yAxis: [
        { ...eixoY, type: "value", minInterval: 1 },
        { type: "value", min: 0, max: 1, show: false },
      ],
      dataZoom: [
        { type: "inside", xAxisIndex: [0, 1], zoomOnMouseWheel: true, moveOnMouseMove: false, moveOnMouseWheel: false, ...zoomAtual },
        { type: "slider", xAxisIndex: [0, 1], height: 16, bottom: 6, showDetail: false, brushSelect: false, ...zoomAtual },
      ],
      brush: {
        xAxisIndex: 0,
        brushType: "lineX",
        brushMode: "single",
        transformable: false,
        brushStyle: { color: `${cor("danger")}26`, borderColor: cor("danger") },
      },
      toolbox: { show: false },
      series: [sombra, ...series],
    };
  }, [d, intervalos, faixaIni, faixaFim, marca, zoomAtual, fontes]);

  // O pincel fica sempre ligado: arrastar na área do gráfico seleciona intervalos.
  const aoDesenhar = useCallback((c: echarts.ECharts) => {
    grafico.current = c;
    c.dispatchAction({ type: "takeGlobalCursor", key: "brush", brushOption: { brushType: "lineX", brushMode: "single" } });
  }, []);

  const filtrar = useCallback(
    (p: { de: string; ate: string } | null) => {
      if (!p) return;
      // Clicar de novo no período que já filtra tira o filtro.
      if (p.de === filtros.de && p.ate === filtros.ate) set({ de: undefined, ate: undefined });
      else set(p);
    },
    [filtros.de, filtros.ate, set],
  );
  const eventos = useMemo(
    () => ({
      brushEnd: (e: { areas?: { coordRange?: number[] }[] }) => {
        const r = e.areas?.[0]?.coordRange;
        grafico.current?.dispatchAction({ type: "brush", areas: [] });
        if (r && r.length === 2) filtrar(periodoDe(intervalos, Math.round(r[0]), Math.round(r[1])));
      },
      click: (e: { dataIndex?: number }) => {
        if (e.dataIndex != null) filtrar(periodoDe(intervalos, e.dataIndex, e.dataIndex));
      },
      datazoom: () => {
        const z = (grafico.current?.getOption() as { dataZoom?: { start: number; end: number }[] } | undefined)?.dataZoom?.[0];
        if (z) setZoom({ chave: chaveZoom, start: z.start, end: z.end });
      },
    }),
    [intervalos, filtrar, chaveZoom],
  );

  if (q.error)
    return (
      <div className="p-4">
        <Erro erro={q.error} />
      </div>
    );
  if (!d) return <div className="p-4 text-sm text-muted">Carregando…</div>;
  return (
    <div className="absolute inset-0 flex flex-col">
      {d.total === 0 ? (
        <div className="flex flex-1 items-center justify-center text-sm text-muted">Nenhum item com data no resultado.</div>
      ) : (
        <EChart opcao={opcao as never} altura="100%" className="min-h-0 flex-1" eventos={eventos} aoDesenhar={aoDesenhar} />
      )}
      <div className="flex shrink-0 flex-wrap items-center gap-x-3 border-t border-border px-3 py-1 text-xs text-muted">
        <span>
          {num(d.total)} itens com data, por {ROTULO_GRANULARIDADE[d.granularidade].toLowerCase()}
          {granularidade !== "auto" && granularidade !== d.granularidade && " (período longo demais para a escolhida)"}
          {d.sem_data > 0 && ` · ${num(d.sem_data)} sem data`}
          {d.sem_busca && " · sem a busca por significado"}
        </span>
        <span className="text-faint">Arraste ou clique numa barra para filtrar o período (dias inteiros) · roda do mouse aproxima</span>
      </div>
    </div>
  );
}

/** Controles no cabeçalho da região: granularidade, série (com várias fontes) e o período filtrado. */
export function ControlesLinhaTempo({
  filtros,
  set,
  granularidade,
  serie,
  variasFontes,
}: {
  filtros: Filtros;
  set: (f: Partial<Filtros>) => void;
  granularidade: GranularidadeLt;
  serie: SerieLt;
  variasFontes: boolean;
}) {
  const periodo = filtros.de || filtros.ate;
  return (
    <span className="mr-1 flex items-center gap-1 text-xs">
      {periodo && (
        <button
          className="btn px-2 py-0.5 text-xs bg-danger/15 text-danger"
          onClick={() => set({ de: undefined, ate: undefined })}
          title="Limpar o período (filtro de/até)"
        >
          {filtros.de ? data(filtros.de) : "…"} a {filtros.ate ? data(filtros.ate) : "…"} <X className="size-3" />
        </button>
      )}
      <select
        className="input py-0.5 text-xs"
        value={granularidade}
        onChange={(e) => definir("analise.linha.granularidade", e.target.value as GranularidadeLt)}
        aria-label="Granularidade"
        title="Tamanho de cada barra"
      >
        {GRANULARIDADES_LT.map((g) => (
          <option key={g} value={g}>
            {ROTULO_GRANULARIDADE[g]}
          </option>
        ))}
      </select>
      {variasFontes && (
        <select
          className="input py-0.5 text-xs"
          value={serie}
          onChange={(e) => definir("analise.linha.serie", e.target.value as SerieLt)}
          aria-label="Cores por"
          title="O que as cores separam"
        >
          {SERIES_LT.map((s) => (
            <option key={s} value={s}>
              {s === "tipo" ? "Cores por tipo" : "Cores por fonte"}
            </option>
          ))}
        </select>
      )}
    </span>
  );
}
