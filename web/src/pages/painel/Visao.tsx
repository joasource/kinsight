import { Clock, Flame, MessagesSquare, Sparkles, Users } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import type { PainelVisao } from "@/api/types";
import EChart from "@/components/EChart";
import { Kpi, Segmentado } from "@/components/ui";
import { data, horas, num, pct, RELEVANCIA, TIPO_ITEM } from "@/lib/format";
import { TRIAGEM } from "@/lib/llm";
import { cor } from "@/lib/theme";
import { Bloco, blocos, COR_TIPO, emPacote, Nada, reais, Sinal, useExplorar } from "./comum";

type Grao = "dia" | "semana" | "mes";

export function chaveGrao(dia: string, g: Grao): string {
  if (g === "dia") return dia;
  if (g === "mes") return dia.slice(0, 7);
  const [y, m, d] = dia.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d));
  dt.setUTCDate(dt.getUTCDate() - ((dt.getUTCDay() + 6) % 7)); // segunda-feira
  return dt.toISOString().slice(0, 10);
}

export function preencher(chaves: string[], g: Grao): string[] {
  if (!chaves.length) return [];
  const out: string[] = [];
  const ini = chaves[0];
  const fim = chaves[chaves.length - 1];
  if (g === "mes") {
    let [y, m] = ini.split("-").map(Number);
    const [yf, mf] = fim.split("-").map(Number);
    while (y < yf || (y === yf && m <= mf)) {
      out.push(`${y}-${String(m).padStart(2, "0")}`);
      if (++m > 12) {
        m = 1;
        y++;
      }
    }
    return out;
  }
  const passo = g === "dia" ? 1 : 7;
  const d = new Date(ini + "T00:00:00Z");
  const f = new Date(fim + "T00:00:00Z");
  while (d <= f && out.length < 5000) {
    out.push(d.toISOString().slice(0, 10));
    d.setUTCDate(d.getUTCDate() + passo);
  }
  return out;
}

/** Intervalo de datas (de, até) de uma chave do grão. */
export function intervalo(k: string, g: Grao): { de: string; ate: string } {
  if (g === "dia") return { de: k, ate: k };
  if (g === "semana") {
    const d = new Date(k + "T00:00:00Z");
    d.setUTCDate(d.getUTCDate() + 6);
    return { de: k, ate: d.toISOString().slice(0, 10) };
  }
  const [y, m] = k.split("-").map(Number);
  return { de: `${k}-01`, ate: `${k}-${String(new Date(Date.UTC(y, m, 0)).getUTCDate()).padStart(2, "0")}` };
}

const rotuloGrao = (k: string, g: Grao) => (g === "mes" ? k.split("-").reverse().join("/") : data(k));

function Atividade({ d }: { d: PainelVisao }) {
  const explorar = useExplorar();
  const [grao, setGrao] = useState<Grao>("semana");
  const opcao = useMemo(() => {
    const tipos = [...new Set(d.atividade.map((a) => a.tipo))];
    const mapa = new Map<string, Map<string, number>>();
    for (const a of d.atividade) {
      const k = chaveGrao(a.dia, grao);
      const m = mapa.get(k) ?? new Map();
      m.set(a.tipo, (m.get(a.tipo) ?? 0) + a.n);
      mapa.set(k, m);
    }
    const marcos = new Map<string, { n: number; valor: number }>();
    for (const m of d.marcos) {
      const k = chaveGrao(m.dia, grao);
      const x = marcos.get(k) ?? { n: 0, valor: 0 };
      marcos.set(k, { n: x.n + m.n, valor: x.valor + (m.valor ?? 0) });
    }
    const eixo = preencher([...new Set([...mapa.keys(), ...marcos.keys()])].sort(), grao);
    const total = (k: string) => [...(mapa.get(k)?.values() ?? [])].reduce((s, x) => s + x, 0);
    return {
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow" },
        formatter: (ps: { name: string; seriesName: string; value: number; color: string }[]) => {
          const k = ps[0].name;
          const mc = marcos.get(k);
          return (
            `<b>${grao === "semana" ? "Semana de " : ""}${rotuloGrao(k, grao)}</b> — ${num(total(k))} itens<br/>` +
            ps
              .filter((x) => x.value && x.seriesName !== "Fatos")
              .map((x) => `<span style="color:${x.color}">●</span> ${x.seriesName}: <b>${num(x.value)}</b>`)
              .join("<br/>") +
            (mc ? `<br/>◆ ${mc.n} fato(s)${mc.valor ? ` · ${reais(mc.valor)}` : ""}` : "")
          );
        },
      },
      legend: { top: 0, right: 0, type: "scroll" },
      grid: { left: 44, right: 12, top: 32, bottom: 56 },
      xAxis: { type: "category", data: eixo, axisLabel: { formatter: (v: string) => rotuloGrao(v, grao) } },
      yAxis: { type: "value" },
      dataZoom: [
        { type: "inside" },
        { type: "slider", height: 18, bottom: 8, borderColor: "transparent", fillerColor: cor("accent-soft"), textStyle: { color: cor("muted") } },
      ],
      series: [
        ...tipos.map((t) => ({
          name: TIPO_ITEM[t] ?? t,
          type: "bar",
          stack: "t",
          barMaxWidth: 18,
          itemStyle: { color: COR_TIPO[t] ?? COR_TIPO.outro, borderRadius: 2 },
          data: eixo.map((k) => mapa.get(k)?.get(t) ?? 0),
        })),
        {
          name: "Fatos",
          type: "scatter",
          symbol: "diamond",
          symbolSize: (v: number[]) => 8 + Math.min(10, (v[2] ?? 1) * 2),
          itemStyle: { color: cor("danger") },
          data: eixo.filter((k) => marcos.has(k)).map((k) => [k, total(k), marcos.get(k)!.n]),
        },
      ],
    };
  }, [d, grao]);
  return (
    <Bloco
      titulo="Atividade no tempo"
      sub="Itens por período, empilhados por tipo; ◆ marca os períodos com fatos extraídos. Arraste para dar zoom; clique numa barra para ver os itens."
      acoes={
        <Segmentado
          valor={grao}
          onChange={setGrao}
          opcoes={[
            { valor: "dia", rotulo: "Dia" },
            { valor: "semana", rotulo: "Semana" },
            { valor: "mes", rotulo: "Mês" },
          ]}
        />
      }
    >
      <EChart opcao={opcao as never} altura={320} eventos={{ click: (e: { name: string }) => explorar(intervalo(e.name, grao)) }} />
    </Bloco>
  );
}

function Numeros({ d }: { d: PainelVisao }) {
  const r = d.resumo;
  const ligacao = d.por_tipo.find((t) => t.tipo === "ligacao");
  const audio = d.por_tipo.find((t) => t.tipo === "audio");
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <Kpi rotulo="Itens" valor={num(r.itens)} detalhe={`${data(r.inicio)} – ${data(r.fim)}`} icone={<MessagesSquare />} />
      <Kpi rotulo="Conversas" valor={num(r.conversas)} detalhe={`${num(r.contas)} contas (aparelhos/backups)`} icone={<Users />} tom="accent-2" />
      {(!emPacote() || r.analisados > 0) && (
        <Kpi rotulo="Analisados pela IA" valor={pct(r.analisados, r.itens)} detalhe={`${num(r.relevantes)} relevantes (média ou alta)`} icone={<Sparkles />} />
      )}
      <Kpi
        rotulo="Tempo de voz"
        valor={horas((audio?.segundos ?? 0) + (ligacao?.segundos ?? 0))}
        detalhe={`${ligacao ? `${horas(ligacao.segundos)} em ligações` : "sem ligações"}${audio?.segundos ? ` · ${horas(audio.segundos)} em áudios` : ""}`}
        icone={<Clock />}
        tom="accent-2"
      />
    </div>
  );
}

function PorTipo({ d }: { d: PainelVisao }) {
  const explorar = useExplorar();
  const maxTipo = Math.max(1, ...d.por_tipo.map((t) => t.n));
  return (
    <Bloco titulo="Volume por tipo" sub="Clique para ver os itens do tipo">
      <div className="space-y-1">
        {d.por_tipo.map((t) => (
          <button
            key={t.tipo}
            onClick={() => explorar({ itens: t.tipo })}
            className="relative flex w-full items-center gap-2 overflow-hidden rounded-lg px-2 py-1.5 text-left text-sm hover:bg-surface-2"
          >
            <div
              className="absolute inset-y-1 left-0 rounded-md opacity-25"
              style={{ width: `${(t.n / maxTipo) * 100}%`, background: COR_TIPO[t.tipo] ?? COR_TIPO.outro }}
            />
            <span className="relative flex-1 truncate">{TIPO_ITEM[t.tipo] ?? t.tipo}</span>
            {!!t.apagados && (
              <span className="relative text-[0.6875rem] text-warn" title="Apagados no aparelho (recuperados)">
                {num(t.apagados)} apag.
              </span>
            )}
            {t.tipo === "ligacao" && !!t.segundos && <span className="relative text-[0.6875rem] text-muted">{horas(t.segundos)}</span>}
            <span className="relative w-14 text-right font-mono text-xs tabular-nums">{num(t.n)}</span>
          </button>
        ))}
      </div>
    </Bloco>
  );
}

function Alertas({ d }: { d: PainelVisao }) {
  const explorar = useExplorar();
  const nav = useNavigate();
  const r = d.resumo;
  return (
    <Bloco titulo="Sinais de alerta" sub="Clique para abrir os itens">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
        {!emPacote() && (
          <Sinal
            rotulo="Relevância alta sem triagem"
            valor={r.graves_pendentes}
            tom="danger"
            onClick={() => explorar({ llm_rel_min: "3", triagem: "pendente" })}
            titulo="Itens que a IA marcou como de relevância alta e ninguém triou ainda"
          />
        )}
        <Sinal
          rotulo="Apagados no aparelho"
          valor={r.apagados}
          tom="warn"
          onClick={() => explorar({ apagado: "true" })}
          titulo="Mensagens apagadas que a extração recuperou"
        />
        {!emPacote() && (
          <Sinal
            rotulo="Fios em aberto"
            valor={r.fios_abertos}
            tom="warn"
            onClick={r.fios_abertos ? () => nav("/sintese?aba=fios") : undefined}
            titulo="Assuntos pendentes que a IA acompanhou nas conversas (caso todo)"
          />
        )}
        <Sinal
          rotulo="Hashes divergentes"
          valor={r.hash_divergente + r.anexos_divergentes}
          tom="danger"
          titulo="Arquivos cuja cópia não confere com o hash da extração (ver aba Custódia)"
        />
        <Sinal
          rotulo="Conteúdo repetido"
          valor={r.repetidos}
          tom="muted"
          onClick={() => explorar({ espelhado: "true" })}
          titulo="Mesmo arquivo (SHA-256) em mais de um lugar: encaminhamento ou espelho"
        />
        {r.encaminhados > 0 ? (
          <Sinal rotulo="Encaminhados" valor={r.encaminhados} tom="muted" titulo="Marcados como encaminhados pelo aplicativo" />
        ) : (
          !emPacote() && <Sinal rotulo="Verificados pelo analista" valor={r.verificados} tom="ok" onClick={() => explorar({ verificado: "true" })} />
        )}
      </div>
    </Bloco>
  );
}

function Destaques({ d }: { d: PainelVisao }) {
  return (
    <Bloco titulo="Itens de relevância alta mais recentes" sub="Segundo a IA; descartados na triagem não aparecem">
      {d.destaques.length === 0 && <Nada texto="Nenhum item de relevância alta." />}
      <div className="divide-y divide-border">
        {d.destaques.map((x) => (
          <Link key={x.id} to={`/explorar?audio=${x.id}`} className="block rounded-lg px-2 py-2 hover:bg-surface-2">
            <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
              <span className="font-medium text-text">{x.conversa}</span>
              <span>{data(x.ts_local)}</span>
              <span className="chip">{TIPO_ITEM[x.tipo] ?? x.tipo}</span>
              <span style={{ color: "var(--rel-3)" }}>{RELEVANCIA[x.relevancia]}</span>
              <span className="text-faint">{x.triagem ? TRIAGEM[x.triagem as keyof typeof TRIAGEM] : "triagem pendente"}</span>
            </div>
            {x.resumo && <div className="mt-0.5 line-clamp-2 text-sm">{x.resumo}</div>}
          </Link>
        ))}
      </div>
    </Bloco>
  );
}

function Fatos({ d }: { d: PainelVisao }) {
  return (
    <Bloco titulo="Fatos de maior valor" sub="Extraídos pela IA; confirme na Síntese">
      {d.fatos.length === 0 && <Nada texto="Nenhum fato com valor." />}
      {d.fatos.map((ft) => (
        <Link key={ft.id} to={`/explorar?audio=${ft.audio_id}`} className="block rounded-lg px-2 py-1.5 hover:bg-surface-2">
          <div className="flex items-center justify-between gap-2">
            <span className="font-mono text-sm font-semibold tabular-nums">{reais(ft.valor_num)}</span>
            <span className={ft.estado === "confirmado" ? "text-[0.6875rem] text-ok" : "text-[0.6875rem] text-faint"}>{ft.estado}</span>
          </div>
          <div className="line-clamp-2 text-xs text-muted">{ft.descricao}</div>
        </Link>
      ))}
    </Bloco>
  );
}

function Fios({ d }: { d: PainelVisao }) {
  return (
    <Bloco titulo="Fios para acompanhar" todoCaso>
      {d.fios.length === 0 && <Nada texto="Nenhum fio marcado para acompanhar." />}
      {d.fios.map((f) => (
        <Link key={f.id} to="/sintese?aba=fios" className="block rounded-lg px-2 py-1.5 hover:bg-surface-2">
          <div className="text-xs font-medium">{f.conversa}</div>
          <div className="line-clamp-2 text-xs text-muted">{f.texto}</div>
        </Link>
      ))}
    </Bloco>
  );
}

function Picos({ d }: { d: PainelVisao }) {
  const explorar = useExplorar();
  return (
    <Bloco titulo="Picos de atividade" sub="Dias com volume anormal (z-score ≥ 3). Clique para ver o dia.">
      {d.picos.length === 0 && <Nada texto="Nenhum pico detectado." />}
      <div className="grid gap-x-4 sm:grid-cols-2 xl:grid-cols-3">
        {d.picos.map((r) => (
          <button
            key={r.dia}
            onClick={() => explorar({ de: r.dia, ate: r.dia })}
            className="flex w-full items-center gap-3 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-surface-2"
          >
            <Flame className="size-4 shrink-0" style={{ color: r.z >= 5 ? "var(--danger)" : "var(--warn)" }} />
            <span className="flex-1 font-medium tabular-nums">{data(r.dia)}</span>
            <span className="text-xs text-muted">{r.conversas} conversas</span>
            <span className="w-12 text-right font-mono text-xs tabular-nums">{num(r.n)}</span>
          </button>
        ))}
      </div>
    </Bloco>
  );
}

export const BLOCOS_VISAO = blocos<PainelVisao>("visao", [
  { id: "visao-numeros", rotulo: "Números do caso", largura: 6, el: Numeros },
  { id: "visao-tipos", rotulo: "Volume por tipo", largura: 2, el: PorTipo },
  { id: "visao-alertas", rotulo: "Sinais de alerta", largura: 4, el: Alertas },
  { id: "visao-atividade", rotulo: "Atividade no tempo", largura: 6, el: Atividade },
  { id: "visao-destaques", rotulo: "Itens de relevância alta mais recentes", largura: 4, alto: true, el: Destaques },
  { id: "visao-fatos", rotulo: "Fatos de maior valor", largura: 2, el: Fatos },
  { id: "visao-fios", rotulo: "Fios para acompanhar", largura: 2, el: Fios },
  { id: "visao-picos", rotulo: "Picos de atividade", largura: 6, el: Picos },
]);
