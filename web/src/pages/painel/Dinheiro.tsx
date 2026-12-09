import { Banknote } from "lucide-react";
import { useMemo } from "react";
import { Link, useNavigate } from "react-router-dom";
import type { PainelDinheiro } from "@/api/types";
import EChart from "@/components/EChart";
import { Kpi } from "@/components/ui";
import { data, num, RELEVANCIA } from "@/lib/format";
import { rotuloChave } from "@/lib/llm";
import { cor } from "@/lib/theme";
import { Bloco, blocos, emPacote, Linha, mesCurto, meses, Nada, reais, ultimoDia, useExplorar } from "./comum";

function Numeros({ d }: { d: PainelDinheiro }) {
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <Kpi rotulo="Valores confirmados" valor={reais(d.totais.confirmado ?? 0)} detalhe="Transações confirmadas pelo analista" icone={<Banknote />} tom="ok" />
      <Kpi
        rotulo="Valores sugeridos"
        valor={reais(d.totais.sugerido ?? 0)}
        detalhe={`${num(d.totais.fatos)} transações extraídas pela IA`}
        icone={<Banknote />}
        tom="warn"
      />
      {!emPacote() && (
        <>
          <Kpi
            rotulo="Chaves PIX consultadas"
            valor={num(d.pix.chaves)}
            detalhe={`${num(d.pix.consultas)} arquivo(s) do BACEN importado(s)`}
            icone={<Banknote />}
          />
          <Kpi rotulo="Titulares PIX" valor={num(d.pix.titulares)} detalhe="CPFs/CNPJs distintos" icone={<Banknote />} tom="accent-2" />
        </>
      )}
    </div>
  );
}

function PorMes({ d }: { d: PainelDinheiro }) {
  const explorar = useExplorar();
  const op = useMemo(() => {
    const ms = meses(d.por_mes.map((x) => x.mes));
    const val = (m: string, e: string) => d.por_mes.find((x) => x.mes === m && x.estado === e)?.valor ?? 0;
    return {
      ms,
      grafico: {
        tooltip: { trigger: "axis", valueFormatter: (v: number) => reais(v) },
        legend: { top: 0, right: 0 },
        grid: { left: 70, right: 8, top: 28, bottom: 24 },
        xAxis: { type: "category", data: ms.map(mesCurto) },
        yAxis: { type: "value", axisLabel: { formatter: (v: number) => reais(v) } },
        series: [
          { name: "Confirmados", type: "bar", stack: "v", barMaxWidth: 22, itemStyle: { color: cor("ok") }, data: ms.map((m) => val(m, "confirmado")) },
          {
            name: "Sugeridos pela IA",
            type: "bar",
            stack: "v",
            barMaxWidth: 22,
            itemStyle: { color: cor("warn"), opacity: 0.6 },
            data: ms.map((m) => val(m, "sugerido")),
          },
        ],
      },
    };
  }, [d]);
  return (
    <Bloco titulo="Valores citados por mês" sub="Soma dos valores das transações extraídas (data do item). Clique num mês.">
      {d.por_mes.length === 0 ? (
        <Nada texto="Nenhuma transação com valor." />
      ) : (
        <EChart
          opcao={op.grafico as never}
          altura={260}
          eventos={{
            click: (e: { dataIndex: number }) => {
              const m = op.ms[e.dataIndex];
              explorar({ categoria: "movimentacao_financeira", de: `${m}-01`, ate: ultimoDia(m) });
            },
          }}
        />
      )}
    </Bloco>
  );
}

function PorConversa({ d }: { d: PainelDinheiro }) {
  const nav = useNavigate();
  return (
    <Bloco titulo="Conversas com mais valores">
      {d.por_conversa.length === 0 && <Nada />}
      {d.por_conversa.map((c) => (
        <Linha
          key={c.id}
          rotulo={c.conversa}
          valor={c.n}
          max={Math.max(...d.por_conversa.map((x) => x.n))}
          detalhe={reais(c.valor)}
          onClick={() => nav(`/conversas/${c.id}`)}
        />
      ))}
    </Bloco>
  );
}

function Transacoes({ d }: { d: PainelDinheiro }) {
  const nav = useNavigate();
  return (
    <Bloco
      titulo="Transações e bens"
      sub="Maiores valores primeiro. Clique para abrir o item."
      acoes={
        <Link to="/sintese?aba=fatos" className="btn px-2 py-1 text-xs">
          Decidir na Síntese
        </Link>
      }
    >
      {d.transacoes.length === 0 && <Nada />}
      <div className="overflow-x-auto">
        <table className="w-full min-w-[640px] text-sm">
          <thead>
            <tr className="text-left text-[0.6875rem] text-muted">
              <th className="py-1 font-normal">Data</th>
              <th className="py-1 font-normal">Valor</th>
              <th className="py-1 font-normal">Descrição</th>
              <th className="py-1 font-normal">Partes</th>
              <th className="py-1 font-normal">Situação</th>
            </tr>
          </thead>
          <tbody>
            {d.transacoes.map((t) => (
              <tr key={t.id} className="cursor-pointer border-t border-border hover:bg-surface-2" onClick={() => nav(`/explorar?audio=${t.audio_id}`)}>
                <td className="py-1.5 pr-2 text-xs tabular-nums">{data(t.ts_local)}</td>
                <td className="py-1.5 pr-2 font-mono text-xs tabular-nums">{t.valor_num != null ? reais(t.valor_num) : (t.valor ?? "—")}</td>
                <td className="py-1.5 pr-2">
                  <div className="line-clamp-2">{t.descricao}</div>
                  {t.quando && <div className="text-[0.6875rem] text-faint">quando: {t.quando}</div>}
                </td>
                <td className="py-1.5 pr-2 text-xs text-muted">{t.partes.join(", ")}</td>
                <td className={t.estado === "confirmado" ? "py-1.5 text-xs text-ok" : "py-1.5 text-xs text-faint"}>{t.estado}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Bloco>
  );
}

function Valores({ d }: { d: PainelDinheiro }) {
  const explorar = useExplorar();
  return (
    <Bloco titulo="Valores mais citados" sub="Menções extraídas pela IA. Clique para buscar.">
      {d.mencoes.valor.length === 0 && <Nada />}
      {d.mencoes.valor.map((m) => (
        <Linha key={m.valor} rotulo={m.valor} valor={m.n} max={d.mencoes.valor[0].n} onClick={() => explorar({ q: `"${m.valor}"` })} />
      ))}
    </Bloco>
  );
}

function ContasCitadas({ d }: { d: PainelDinheiro }) {
  const explorar = useExplorar();
  return (
    <Bloco titulo="Contas e chaves citadas" sub="Bancos, contas, chaves PIX mencionadas nas conversas">
      {d.mencoes.conta_financeira.length === 0 && <Nada />}
      {d.mencoes.conta_financeira.map((m) => (
        <Linha key={m.valor} rotulo={m.valor} valor={m.n} max={d.mencoes.conta_financeira[0].n} onClick={() => explorar({ q: `"${m.valor}"` })} />
      ))}
    </Bloco>
  );
}

function Categorias({ d }: { d: PainelDinheiro }) {
  const explorar = useExplorar();
  const cats = [...new Set(d.categorias.map((c) => c.categoria))].map((c) => ({
    categoria: c,
    porRel: [0, 1, 2, 3].map((r) => d.categorias.find((x) => x.categoria === c && x.relevancia === r)?.n ?? 0),
  }));
  return (
    <Bloco titulo="Categorias financeiras" sub="Itens por relevância. Clique para ver.">
      {cats.length === 0 && <Nada />}
      {cats.map((c) => (
        <button
          key={c.categoria}
          onClick={() => explorar({ categoria: c.categoria, llm_rel_min: "1" })}
          className="block w-full rounded-lg px-2 py-1.5 text-left hover:bg-surface-2"
        >
          <div className="flex items-center justify-between text-sm">
            <span>{rotuloChave(c.categoria)}</span>
            <span className="font-mono text-xs tabular-nums">{num(c.porRel[1] + c.porRel[2] + c.porRel[3])}</span>
          </div>
          <div className="mt-1 flex h-1.5 overflow-hidden rounded-full bg-surface-2">
            {[1, 2, 3].map((r) => (
              <div key={r} title={`${RELEVANCIA[r]}: ${c.porRel[r]}`} style={{ flex: c.porRel[r], background: `var(--rel-${r})` }} />
            ))}
          </div>
        </button>
      ))}
    </Bloco>
  );
}

function ContasPix({ d }: { d: PainelDinheiro }) {
  return (
    <Bloco titulo="Contas ligadas às chaves PIX" sub="Da consulta ao BACEN; mais recentes primeiro (contas abertas há pouco merecem atenção)" todoCaso>
      {d.pix.contas.length === 0 && <Nada texto="Nenhuma consulta PIX importada (Participantes → PIX)." />}
      <div className="overflow-x-auto">
        <table className="w-full min-w-[640px] text-sm">
          <thead>
            <tr className="text-left text-[0.6875rem] text-muted">
              <th className="py-1 font-normal">Titular</th>
              <th className="py-1 font-normal">CPF/CNPJ</th>
              <th className="py-1 font-normal">Instituição</th>
              <th className="py-1 font-normal">Conta aberta</th>
              <th className="py-1 font-normal">Chave</th>
            </tr>
          </thead>
          <tbody>
            {d.pix.contas.map((c) => (
              <tr key={c.chave + c.cpf_cnpj} className="border-t border-border">
                <td className="py-1.5 pr-2">
                  {c.nome ?? "—"}
                  {c.pessoa && c.pessoa !== c.nome && <div className="text-[0.6875rem] text-accent">{c.pessoa}</div>}
                </td>
                <td className="py-1.5 pr-2 font-mono text-xs">{c.cpf_cnpj ?? "—"}</td>
                <td className="py-1.5 pr-2 text-xs" title={c.instituicao ?? undefined}>
                  {c.instituicao_nome ?? <span className="font-mono">{c.instituicao ?? "—"}</span>}
                </td>
                <td className="py-1.5 pr-2 text-xs tabular-nums">{data(c.abertura_conta)}</td>
                <td className="py-1.5 font-mono text-xs">
                  {c.chave}
                  {c.status && c.status !== "ATIVO" && <span className="ml-1 text-warn">{c.status}</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Bloco>
  );
}

function Instituicoes({ d }: { d: PainelDinheiro }) {
  return (
    <Bloco titulo="Instituições" sub="Chaves PIX por instituição" todoCaso>
      {d.pix.instituicoes.length === 0 && <Nada />}
      {d.pix.instituicoes.map((i) => (
        <Linha
          key={i.instituicao}
          rotulo={i.instituicao_nome ?? <span className="font-mono text-xs">{i.instituicao}</span>}
          valor={i.n}
          max={d.pix.instituicoes[0].n}
          titulo={i.instituicao}
        />
      ))}
    </Bloco>
  );
}

export const BLOCOS_DINHEIRO = blocos<PainelDinheiro>("dinheiro", [
  { id: "dinheiro-numeros", rotulo: "Totais e PIX", largura: 6, el: Numeros },
  { id: "dinheiro-mes", rotulo: "Valores citados por mês", largura: 4, el: PorMes },
  { id: "dinheiro-conversas", rotulo: "Conversas com mais valores", largura: 2, el: PorConversa },
  { id: "dinheiro-transacoes", rotulo: "Transações e bens", largura: 6, el: Transacoes },
  { id: "dinheiro-valores", rotulo: "Valores mais citados", largura: 2, el: Valores },
  { id: "dinheiro-contas-citadas", rotulo: "Contas e chaves citadas", largura: 2, el: ContasCitadas },
  { id: "dinheiro-categorias", rotulo: "Categorias financeiras", largura: 2, el: Categorias },
  { id: "dinheiro-pix-contas", rotulo: "Contas ligadas às chaves PIX", largura: 4, el: ContasPix },
  { id: "dinheiro-instituicoes", rotulo: "Instituições", largura: 2, el: Instituicoes },
]);
