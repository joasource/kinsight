import * as echarts from "echarts";
import { useEffect, useRef } from "react";
import { cor, useVersaoTema } from "@/lib/theme";

type Opcao = echarts.EChartsOption;
type Handlers = Record<string, (p: any) => void>; // eslint-disable-line @typescript-eslint/no-explicit-any

/** Tema base derivado dos tokens CSS (funciona nos temas claro e escuro). */
export function baseTema(): Opcao {
  const texto = cor("muted");
  const grade = cor("border");
  return {
    backgroundColor: "transparent",
    textStyle: { fontFamily: "Inter Variable, system-ui, sans-serif", color: texto },
    grid: { left: 44, right: 16, top: 28, bottom: 28, containLabel: false },
    tooltip: {
      backgroundColor: cor("surface-2"),
      borderColor: cor("border-strong"),
      textStyle: { color: cor("text"), fontSize: 12 },
      extraCssText: "border-radius:10px;box-shadow:var(--shadow);",
    },
    xAxis: {
      axisLine: { lineStyle: { color: grade } },
      axisTick: { show: false },
      axisLabel: { color: texto, fontSize: 11 },
      splitLine: { show: false },
    },
    yAxis: {
      axisLine: { show: false },
      axisLabel: { color: texto, fontSize: 11 },
      splitLine: { lineStyle: { color: grade, type: "dashed" } },
    },
    legend: { textStyle: { color: texto, fontSize: 11 }, icon: "roundRect", itemWidth: 10, itemHeight: 10 },
  };
}

function mesclar(base: Opcao, op: Opcao): Opcao {
  const r: Record<string, unknown> = { ...base, ...op };
  // Gráficos sem eixos (pizza, etc.) não herdam os eixos do tema base.
  if (!("xAxis" in op)) delete r.xAxis;
  if (!("yAxis" in op)) delete r.yAxis;
  for (const k of ["xAxis", "yAxis", "tooltip", "legend", "grid", "textStyle"] as const) {
    const b = (base as Record<string, unknown>)[k];
    const o = (op as Record<string, unknown>)[k];
    if (b && o && !Array.isArray(o) && typeof o === "object") r[k] = { ...(b as object), ...(o as object) };
  }
  return r as Opcao;
}

export default function EChart({
  opcao,
  altura = 260,
  eventos,
  aoDesenhar,
  className,
}: {
  opcao: Opcao;
  altura?: number | string;
  eventos?: Handlers;
  /** Chamado depois de cada desenho, com o gráfico (para ações como ligar o pincel). */
  aoDesenhar?: (c: echarts.ECharts) => void;
  className?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const chart = useRef<echarts.ECharts | null>(null);
  const versao = useVersaoTema();

  useEffect(() => {
    if (!ref.current) return;
    chart.current = echarts.init(ref.current, undefined, { renderer: "canvas" });
    const ro = new ResizeObserver(() => chart.current?.resize());
    ro.observe(ref.current);
    return () => {
      ro.disconnect();
      chart.current?.dispose();
      chart.current = null;
    };
  }, []);

  const desenhou = useRef(aoDesenhar);
  desenhou.current = aoDesenhar;
  useEffect(() => {
    if (!chart.current) return;
    chart.current.setOption(mesclar(baseTema(), opcao), true);
    desenhou.current?.(chart.current);
  }, [opcao, versao]);

  useEffect(() => {
    const c = chart.current;
    if (!c || !eventos) return;
    for (const [ev, fn] of Object.entries(eventos)) c.on(ev, fn);
    return () => {
      for (const [ev, fn] of Object.entries(eventos)) c.off(ev, fn);
    };
  }, [eventos]);

  return <div ref={ref} className={className} style={{ height: altura, width: "100%" }} />;
}
