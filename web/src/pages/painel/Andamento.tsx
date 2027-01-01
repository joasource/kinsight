import { Cpu, ShieldAlert } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import type { PainelAndamento } from "@/api/types";
import EChart from "@/components/EChart";
import { horas, num, pct, STATUS } from "@/lib/format";
import { cor, PALETA } from "@/lib/theme";
import { Bloco, blocos, Nada, Sinal, useExplorar } from "./comum";

const EXTRACAO: Record<string, string> = {
  ocr: "OCR (texto em imagens)",
  documento: "Documentos (PDF)",
  pdf: "Documentos (PDF)",
  fala: "Fala dos vídeos",
  descricao: "Descrição por IA",
};
const SIT: Record<string, string> = {
  ok: "ok",
  vazia: "sem texto",
  miniatura: "só miniatura",
  sem_arquivo: "sem arquivo",
  nao_suportado: "não suportado",
  ilegivel: "ilegível",
  protegido: "protegido por senha",
  erro: "erro",
};

function Funil({ d }: { d: PainelAndamento }) {
  const explorar = useExplorar();
  const f = d.funil;
  const etapas = [
    { rotulo: "Itens", n: f.itens, onClick: () => explorar({}) },
    { rotulo: "Com texto (transcrito, digitado ou extraído)", n: f.com_texto },
    { rotulo: "Classificados pela IA", n: f.classificados, onClick: () => explorar({ analisado: "true" }) },
    { rotulo: "Triados pelo analista", n: f.triados },
    { rotulo: "Confirmados (triagem ou revisão)", n: f.confirmados, onClick: () => explorar({ triagem: "confirmado" }) },
    { rotulo: "Sustentam fatos confirmados", n: f.em_fatos_confirmados },
  ];
  return (
    <Bloco titulo="Funil da análise" sub="Quanto do material já passou por cada etapa (sem mensagens de sistema)">
      <div className="space-y-1.5">
        {etapas.map((e, i) => (
          <button
            key={e.rotulo}
            disabled={!e.onClick}
            onClick={e.onClick}
            className="relative flex w-full items-center gap-3 overflow-hidden rounded-lg px-3 py-2 text-left text-sm enabled:hover:bg-surface-2"
          >
            <div
              className="absolute inset-y-0.5 left-0 rounded-md"
              style={{
                width: `${f.itens ? Math.max(0.5, (e.n / f.itens) * 100) : 0}%`,
                background: `color-mix(in srgb, ${PALETA[i % PALETA.length]} 22%, transparent)`,
              }}
            />
            <span className="relative flex-1">{e.rotulo}</span>
            <span className="relative text-xs text-muted">{pct(e.n, f.itens)}</span>
            <span className="relative w-16 text-right font-mono text-xs tabular-nums">{num(e.n)}</span>
          </button>
        ))}
      </div>
    </Bloco>
  );
}

function Pendencias({ d }: { d: PainelAndamento }) {
  const explorar = useExplorar();
  const nav = useNavigate();
  const p = d.pendencias;
  const pend = [
    { rotulo: "Áudios sem transcrição", n: p.transcricao.pendentes, f: "transcricao" },
    { rotulo: "Imagens sem texto (OCR)", n: p.texto_imagens.pendentes, f: "texto_imagens" },
    { rotulo: "Documentos sem texto (PDF)", n: p.texto_documentos.pendentes, f: "texto_documentos" },
    { rotulo: "Vídeos sem fala transcrita", n: p.fala_videos.pendentes, f: "fala_videos" },
    { rotulo: "Imagens/vídeos sem descrição", n: p.descricao.pendentes, f: "descricao" },
    { rotulo: "Itens sem classificação", n: p.classificacao.pendentes + p.classificacao.desatualizados, f: "classificacao" },
    { rotulo: "Dossiês a gerar ou atualizar", n: p.sintese.pendentes + p.sintese.desatualizados },
    { rotulo: "Busca por significado", n: p.busca?.pendentes ?? 0 },
    { rotulo: "Vozes a processar", n: p.vozes?.pendentes ?? 0 },
  ];
  return (
    <Bloco
      titulo="O que falta processar"
      todoCaso
      acoes={
        <Link to="/processamento" className="btn px-2 py-1 text-xs">
          Central
        </Link>
      }
    >
      <div className="space-y-1">
        {pend.map((x) => (
          <button
            key={x.rotulo}
            onClick={() => (x.f && x.n ? explorar({ pendente: x.f }) : nav("/processamento"))}
            className="flex w-full items-center justify-between rounded-lg px-2 py-1.5 text-left text-sm hover:bg-surface-2"
          >
            <span className={x.n ? "" : "text-faint"}>{x.rotulo}</span>
            <span className={x.n ? "font-mono text-xs tabular-nums text-warn" : "text-xs text-ok"}>{x.n ? num(x.n) : "em dia"}</span>
          </button>
        ))}
      </div>
    </Bloco>
  );
}

function Transcricao({ d }: { d: PainelAndamento }) {
  return (
    <Bloco titulo="Transcrição dos áudios">
      {d.status_transcricao.length === 0 ? (
        <Nada texto="Sem áudios." />
      ) : (
        <EChart
          altura={170}
          opcao={
            {
              tooltip: { trigger: "item" },
              legend: { orient: "vertical", right: 0, top: "middle" },
              series: [
                {
                  type: "pie",
                  radius: ["55%", "80%"],
                  center: ["30%", "50%"],
                  label: { show: false },
                  itemStyle: { borderColor: cor("surface"), borderWidth: 2 },
                  data: d.status_transcricao.map((s, i) => ({
                    name: STATUS[(s.status ?? "") as keyof typeof STATUS] ?? s.status ?? "sem situação",
                    value: s.n,
                    itemStyle: { color: PALETA[i % PALETA.length] },
                  })),
                },
              ],
            } as never
          }
        />
      )}
      <div className="mt-1 text-[0.6875rem] text-faint">
        {num(d.pendencias.transcricao.duvidosas)} duvidosas · {num(d.pendencias.transcricao.sem_arquivo)} sem arquivo
      </div>
    </Bloco>
  );
}

function Extracoes({ d }: { d: PainelAndamento }) {
  const ext = [...new Set(d.extracoes.map((x) => x.tipo))];
  return (
    <Bloco titulo="Texto extraído das mídias" sub="Situação de cada extração em uso; confiança média quando o motor informa">
      {ext.length === 0 && <Nada texto="Nenhuma extração." />}
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <tbody>
            {ext.map((t) => {
              const linhas = d.extracoes.filter((x) => x.tipo === t);
              const tot = linhas.reduce((a, x) => a + x.n, 0);
              const ok = linhas.find((x) => x.status === "ok");
              return (
                <tr key={t} className="border-t border-border first:border-0">
                  <td className="py-2 pr-3">{EXTRACAO[t] ?? t}</td>
                  <td className="py-2 pr-3">
                    <div className="flex h-2 min-w-[120px] overflow-hidden rounded-full bg-surface-2">
                      {linhas.map((x, i) => (
                        <div
                          key={x.status}
                          title={`${SIT[x.status] ?? x.status}: ${num(x.n)}`}
                          style={{
                            flex: x.n,
                            background: x.status === "ok" ? cor("ok") : x.status === "erro" ? cor("danger") : PALETA[(i + 2) % PALETA.length],
                            opacity: x.status === "ok" ? 1 : 0.6,
                          }}
                        />
                      ))}
                    </div>
                    <div className="mt-0.5 text-[0.6875rem] text-muted">{linhas.map((x) => `${SIT[x.status] ?? x.status} ${num(x.n)}`).join(" · ")}</div>
                  </td>
                  <td className="py-2 text-right text-xs tabular-nums text-muted">
                    {pct(ok?.n ?? 0, tot)} ok{ok?.confianca != null && ` · conf. ${(ok.confianca * 100).toFixed(0)}%`}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Bloco>
  );
}

function Confianca({ d }: { d: PainelAndamento }) {
  return (
    <Bloco titulo="Confiança da transcrição">
      <Barras itens={d.distribuicoes.confianca} c={cor("accent")} />
    </Bloco>
  );
}

function Duracao({ d }: { d: PainelAndamento }) {
  return (
    <Bloco titulo="Duração dos áudios">
      <Barras itens={d.distribuicoes.duracao} c={cor("accent-2")} />
    </Bloco>
  );
}

function UsoIa({ d }: { d: PainelAndamento }) {
  return (
    <Bloco titulo="Uso da IA" sub="Processamento acumulado no caso" todoCaso>
      <div className="grid grid-cols-2 gap-2 md:grid-cols-3 xl:grid-cols-6">
        <Sinal rotulo="Rodadas de classificação" valor={d.ia.analises} tom="muted" />
        <Sinal rotulo="Tokens (entrada + saída)" valor={(d.ia.tokens_entrada ?? 0) + (d.ia.tokens_saida ?? 0)} tom="muted" />
        <div className="card px-3 py-2">
          <div className="text-xl font-semibold tabular-nums">{horas(d.ia.segundos ?? 0)}</div>
          <div className="text-[0.6875rem] text-muted">classificação e síntese</div>
        </div>
        <div className="card px-3 py-2">
          <div className="text-xl font-semibold tabular-nums">{horas(d.ia.segundos_transcricao)}</div>
          <div className="text-[0.6875rem] text-muted">transcrição (Whisper)</div>
        </div>
        <div className="card px-3 py-2">
          <div className="text-xl font-semibold tabular-nums">{horas(d.ia.segundos_midia)}</div>
          <div className="text-[0.6875rem] text-muted">mídias (OCR, vídeo, descrição)</div>
        </div>
        <Sinal
          rotulo="Rodadas em provedor externo"
          valor={d.ia.remotas ?? 0}
          tom="danger"
          titulo="Conteúdo do caso enviado a um provedor fora deste servidor"
        />
      </div>
      {d.ia.modelos.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {d.ia.modelos.map((m) => (
            <span key={m.modelo + m.provedor} className="chip" title={m.provedor}>
              {m.remoto ? <ShieldAlert className="size-3 text-danger" /> : <Cpu className="size-3" />}
              {m.modelo} · {m.n}
            </span>
          ))}
        </div>
      )}
      {!!d.ia.custo_usd && <div className="mt-2 text-xs text-muted">Custo informado pelos provedores: US$ {d.ia.custo_usd.toFixed(2)}</div>}
    </Bloco>
  );
}

function Equipe({ d }: { d: PainelAndamento }) {
  const equipe = d.equipe ?? [];
  return (
    <Bloco titulo="Produção por analista" sub="Visível só para administradores" todoCaso>
      {equipe.length === 0 && <Nada texto="Nenhuma decisão registrada ainda." />}
      {equipe.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[560px] text-sm">
            <thead>
              <tr className="text-left text-[0.6875rem] text-muted">
                <th className="py-1 font-normal">Analista</th>
                {["Verificados", "Triados", "Fatos", "Fios", "Identificações", "Dossiês"].map((h) => (
                  <th key={h} className="py-1 text-right font-normal">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {equipe.map((u) => (
                <tr key={u.usuario} className="border-t border-border">
                  <td className="py-1.5">{u.usuario}</td>
                  {[u.verificados, u.triados, u.fatos, u.fios, u.identificacoes, u.dossies].map((v, i) => (
                    <td key={i} className="py-1.5 text-right font-mono text-xs tabular-nums">
                      {v ? num(v) : <span className="text-faint">—</span>}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Bloco>
  );
}

export const BLOCOS_ANDAMENTO = blocos<PainelAndamento>("andamento", [
  { id: "andamento-funil", rotulo: "Funil da análise", largura: 4, el: Funil },
  { id: "andamento-pendencias", rotulo: "O que falta processar", largura: 2, el: Pendencias },
  { id: "andamento-transcricao", rotulo: "Transcrição dos áudios", largura: 2, el: Transcricao },
  { id: "andamento-extracoes", rotulo: "Texto extraído das mídias", largura: 4, el: Extracoes },
  { id: "andamento-confianca", rotulo: "Confiança da transcrição", largura: 3, el: Confianca },
  { id: "andamento-duracao", rotulo: "Duração dos áudios", largura: 3, el: Duracao },
  { id: "andamento-ia", rotulo: "Uso da IA", largura: 6, el: UsoIa },
  { id: "andamento-equipe", rotulo: "Produção por analista (só administradores)", largura: 6, mostrar: (d) => !!d.equipe, el: Equipe },
]);

function Barras({ itens, c }: { itens: { faixa: string; n: number }[]; c: string }) {
  return (
    <EChart
      altura={200}
      opcao={
        {
          tooltip: { trigger: "axis" },
          grid: { left: 40, right: 8, top: 10, bottom: 24 },
          xAxis: { type: "category", data: itens.map((i) => i.faixa) },
          yAxis: { type: "value" },
          series: [{ type: "bar", data: itens.map((i) => i.n), itemStyle: { color: c, borderRadius: [4, 4, 0, 0] }, barMaxWidth: 28 }],
        } as never
      }
    />
  );
}
