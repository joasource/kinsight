import { useMemo } from "react";
import { Link, useNavigate } from "react-router-dom";
import type { PainelConteudo } from "@/api/types";
import EChart from "@/components/EChart";
import { num, RELEVANCIA } from "@/lib/format";
import { rotuloChave, TRIAGEM } from "@/lib/llm";
import { cor } from "@/lib/theme";
import { Bloco, blocos, Linha, mesCurto, meses, Nada, reais, Sinal, ultimoDia, useExplorar } from "./comum";

const TIPO_FATO: Record<string, string> = { transacao: "Transações", bem: "Bens", evento: "Eventos", vinculo: "Vínculos" };

function Sinais({ d }: { d: PainelConteudo }) {
  const explorar = useExplorar();
  const rel = Object.fromEntries(d.relevancia.map((r) => [r.relevancia, r.n]));
  const tri = Object.fromEntries(d.triagem.map((r) => [r.triagem, r.n]));
  return (
    <div className="grid grid-cols-2 gap-2 md:grid-cols-4 xl:grid-cols-8">
      {[3, 2, 1, 0].map((r) => (
        <Sinal
          key={r}
          rotulo={`IA: ${RELEVANCIA[r].toLowerCase()}`}
          valor={rel[r] ?? 0}
          tom={r === 3 ? "danger" : r === 2 ? "warn" : "muted"}
          onClick={() => explorar({ llm_rel_min: String(r) })}
        />
      ))}
      {(["pendente", "confirmado", "ajustado", "descartado"] as const).map((t) => (
        <Sinal
          key={t}
          rotulo={`Triagem: ${TRIAGEM[t].toLowerCase()}`}
          valor={tri[t] ?? 0}
          tom={t === "pendente" ? "warn" : t === "descartado" ? "muted" : "ok"}
          onClick={() => explorar({ triagem: t, llm_rel_min: "2" })}
          titulo="Itens de relevância média ou alta"
        />
      ))}
    </div>
  );
}

const alturaCategorias = (d: PainelConteudo) => Math.max(180, d.categorias.length * 26 + 50);

function Categorias({ d }: { d: PainelConteudo }) {
  const explorar = useExplorar();
  const opcao = useMemo(() => {
    const cats = [...d.categorias].reverse();
    return {
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
      legend: { top: 0, right: 0 },
      grid: { left: 150, right: 16, top: 28, bottom: 20 },
      xAxis: { type: "value" },
      yAxis: { type: "category", data: cats.map((c) => rotuloChave(c.categoria)), axisLabel: { width: 140, overflow: "truncate" } },
      series: [1, 2, 3].map((r) => ({
        name: RELEVANCIA[r],
        type: "bar",
        stack: "r",
        barMaxWidth: 16,
        itemStyle: { color: cor(`rel-${r}`) },
        data: cats.map((c) => c.relevancia[r]),
      })),
    };
  }, [d]);
  return (
    <Bloco titulo="Categorias" sub="Itens por categoria atribuída pela IA, por relevância. Clique para ver os itens.">
      {d.categorias.length === 0 ? (
        <Nada texto="Nenhum item classificado pela IA." />
      ) : (
        <EChart
          opcao={opcao as never}
          altura={alturaCategorias(d)}
          eventos={{ click: (e: { dataIndex: number }) => explorar({ categoria: [...d.categorias].reverse()[e.dataIndex].categoria }) }}
        />
      )}
    </Bloco>
  );
}

function Assuntos({ d }: { d: PainelConteudo }) {
  const explorar = useExplorar();
  const op = useMemo(() => {
    const ms = meses(d.no_tempo.map((x) => x.mes));
    const nomes = d.categorias.map((c) => c.categoria);
    let max = 1;
    const pontos = d.no_tempo.map((x) => {
      max = Math.max(max, x.n);
      return [ms.indexOf(x.mes), nomes.indexOf(x.categoria), x.n];
    });
    const calor = {
      tooltip: { formatter: (p: { value: number[] }) => `${rotuloChave(nomes[p.value[1]])} · ${mesCurto(ms[p.value[0]])}: <b>${num(p.value[2])}</b>` },
      grid: { left: 150, right: 8, top: 8, bottom: 28 },
      xAxis: { type: "category", data: ms.map(mesCurto), splitArea: { show: false } },
      yAxis: { type: "category", data: nomes.map(rotuloChave), inverse: true, axisLabel: { width: 140, overflow: "truncate" } },
      visualMap: { show: false, min: 0, max, inRange: { color: [cor("surface-2"), cor("warn")] } },
      series: [{ type: "heatmap", data: pontos, itemStyle: { borderColor: cor("surface"), borderWidth: 2, borderRadius: 3 } }],
    };
    return { calor, ms, nomes };
  }, [d]);
  return (
    <Bloco titulo="Assuntos ao longo do tempo" sub="Itens com alguma relevância, por categoria e mês. Clique numa célula.">
      {d.no_tempo.length === 0 ? (
        <Nada />
      ) : (
        <EChart
          opcao={op.calor as never}
          altura={alturaCategorias(d)}
          eventos={{
            click: (e: { value: number[] }) => {
              const m = op.ms[e.value[0]];
              explorar({ categoria: op.nomes[e.value[1]], de: `${m}-01`, ate: ultimoDia(m), llm_rel_min: "1" });
            },
          }}
        />
      )}
    </Bloco>
  );
}

function Fatos({ d }: { d: PainelConteudo }) {
  const fatos = Object.keys(TIPO_FATO).map((t) => {
    const linhas = d.fatos.filter((f) => f.tipo === t);
    const s = (e: string) => linhas.filter((f) => f.estado === e).reduce((a, f) => a + f.n, 0);
    const v = (e: string) => linhas.filter((f) => f.estado === e).reduce((a, f) => a + (f.valor ?? 0), 0);
    return { tipo: t, sugerido: s("sugerido"), confirmado: s("confirmado"), descartado: s("descartado"), vConf: v("confirmado"), vSug: v("sugerido") };
  });
  return (
    <Bloco
      titulo="Fatos extraídos"
      sub="Sugeridos pela IA; o analista confirma ou descarta na Síntese"
      acoes={
        <Link to="/sintese?aba=fatos" className="btn px-2 py-1 text-xs">
          Abrir fatos
        </Link>
      }
    >
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-[0.6875rem] text-muted">
            <th className="py-1 font-normal">Tipo</th>
            <th className="py-1 text-right font-normal">Sugeridos</th>
            <th className="py-1 text-right font-normal">Confirm.</th>
            <th className="py-1 text-right font-normal">Valor conf.</th>
          </tr>
        </thead>
        <tbody>
          {fatos.map((f) => (
            <tr key={f.tipo} className="border-t border-border">
              <td className="py-1.5">{TIPO_FATO[f.tipo]}</td>
              <td className="py-1.5 text-right font-mono tabular-nums">{num(f.sugerido)}</td>
              <td className="py-1.5 text-right font-mono tabular-nums text-ok">{num(f.confirmado)}</td>
              <td className="py-1.5 text-right font-mono text-xs tabular-nums" title={f.vSug ? `Sugeridos: ${reais(f.vSug)}` : undefined}>
                {f.vConf ? reais(f.vConf) : f.vSug ? <span className="text-faint">({reais(f.vSug)})</span> : "—"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="mt-2 text-[0.6875rem] text-faint">Entre parênteses: soma dos valores ainda não confirmados.</div>
    </Bloco>
  );
}

function Dossies({ d }: { d: PainelConteudo }) {
  const nav = useNavigate();
  return (
    <Bloco
      titulo="Dossiês por conversa"
      todoCaso
      acoes={
        <Link to="/sintese" className="btn px-2 py-1 text-xs">
          Abrir
        </Link>
      }
    >
      <div className="grid grid-cols-2 gap-2">
        <Sinal rotulo="Gerados" valor={d.dossies.gerados} tom="ok" />
        <Sinal rotulo="Revisados" valor={d.dossies.revisados} tom="ok" />
        <Sinal rotulo="Falta gerar" valor={d.dossies.pendentes} tom="warn" onClick={() => nav("/processamento")} />
        <Sinal rotulo="Desatualizados" valor={d.dossies.desatualizados} tom="warn" onClick={() => nav("/processamento")} />
      </div>
      <div className="mt-2 text-[0.6875rem] text-faint">{num(d.dossies.conversas)} conversas com itens relevantes podem ter dossiê.</div>
    </Bloco>
  );
}

function Temas({ d }: { d: PainelConteudo }) {
  const nav = useNavigate();
  return (
    <Bloco titulo="Temas" sub="Grupos de assuntos semelhantes" todoCaso>
      {d.temas.length === 0 && <Nada texto="Temas ainda não gerados (Síntese → Temas)." />}
      {d.temas.map((t) => (
        <Linha
          key={t.id}
          rotulo={t.nome}
          valor={t.n_audios}
          max={d.temas[0].n_audios}
          titulo={t.descricao ?? undefined}
          onClick={() => nav(`/sintese?aba=temas&tema=${t.id}`)}
        />
      ))}
    </Bloco>
  );
}

export const BLOCOS_CONTEUDO = blocos<PainelConteudo>("conteudo", [
  { id: "conteudo-sinais", rotulo: "Relevância e triagem", largura: 6, el: Sinais },
  { id: "conteudo-categorias", rotulo: "Categorias", largura: 3, el: Categorias },
  { id: "conteudo-assuntos", rotulo: "Assuntos ao longo do tempo", largura: 3, el: Assuntos },
  { id: "conteudo-fatos", rotulo: "Fatos extraídos", largura: 2, el: Fatos },
  { id: "conteudo-dossies", rotulo: "Dossiês por conversa", largura: 2, el: Dossies },
  { id: "conteudo-temas", rotulo: "Temas", largura: 2, el: Temas },
]);
