import clsx from "clsx";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, Check, ExternalLink, FileText, Scale, ListChecks, Monitor, Terminal, Trash2, Unlock } from "lucide-react";
import { Fragment, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "@/api/client";
import type { Calibracao, Comparacao, DeteccaoJanela, JanelaAplicada, LadoComparacao, Resultados, Tarefa } from "@/api/types";
import { BotaoAdmin, ConfirmarAcao, useAcaoAdmin } from "@/components/AdminAcoes";
import { CertidaoGoogle } from "@/components/CertidaoGoogle";
import { FormComparar } from "@/components/Janela";
import { Cabecalho } from "@/components/Layout";
import { ComLinksDeItem, LinkItem } from "@/components/IrParaItem";
import { ativa, Barra, dataUtc, duracao, ESTADO, EstadoChip, Log, textoProgresso, useTarefaAoVivo } from "@/components/Tarefas";
import { Carregando, Erro, Kpi, Vazio, useToast } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { useCaso } from "@/lib/caso";
import { num } from "@/lib/format";
import { VoltarCelular } from "@/lib/celular";

const ROTULO_PARAM: Record<string, string> = {
  csv: "CSV",
  pasta_audios: "Pasta dos áudios",
  conferir_hash: "Conferir SHA-256",
  rotulo: "Rótulo",
  fonte_id: "Fonte",
  destino: "Destino",
  pasta_destino: "Pasta de destino",
  perfil: "Perfil de LLM",
  conversas: "Conversas",
  contas: "Contas",
  limite_itens: "Limite de itens",
  reanalisar: "Ignorar resultados anteriores",
  tokens_por_bloco: "Tokens por bloco",
};

function valor(v: unknown) {
  if (v === null || v === undefined || v === "") return "—";
  if (typeof v === "boolean") return v ? "sim" : "não";
  if (Array.isArray(v)) return v.length ? v.join(", ") : "todas";
  return String(v);
}

function horas(seg: number) {
  const h = Math.floor(seg / 3600);
  const m = Math.round((seg % 3600) / 60);
  return h ? `${h} h ${m} min` : `${m} min`;
}

/** Resultado da calibração da janela: o que cabe na GPU, a prova de qualidade, o tempo estimado para o caso e a
 * recomendação, com "Aplicar ao perfil" e "Comparar em conversas do caso". */
function ResultadoCalibracao({ r, tarefaId }: { r: Calibracao; tarefaId: number }) {
  const { admin } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const [confirmar, setConfirmar] = useState(false);
  // A recomendação vale pela regra atual (recalculada das provas guardadas) e só na calibração mais recente.
  const { data: det } = useQuery({
    queryKey: ["llm-detectar", r.perfil],
    queryFn: () => api.get<DeteccaoJanela>(`/llm/perfis/${encodeURIComponent(r.perfil)}/detectar`),
    enabled: admin,
  });
  const ult = det?.calibracao;
  const superada = ult != null && ult.tarefa !== tarefaId;
  const rec = ult && !superada ? ult.recomendacao : r.recomendacao;
  const motivo = ult && !superada ? ult.motivo : r.motivo;
  const mx = r.maximo ?? null;
  // Janela maior só com comparação em conversas reais aprovando: a prova sintética já recomendou janela que piorava o caso.
  const cmp = det?.comparacao ?? null;
  const pedeComparacao = rec != null && rec.context_window > r.atual.context_window;
  const cmpValida = cmp != null && !cmp.desatualizada;
  const liberada = !pedeComparacao || (cmpValida && cmp.aprovada);
  const aplicar = useMutation({
    mutationFn: () => api.post<JanelaAplicada>(`/llm/perfis/${encodeURIComponent(r.perfil)}/janela`, { ...rec!, forcar: !liberada }),
    onSuccess: (x) => {
      toast(
        x.perfil !== r.perfil
          ? `Perfil ${x.perfil} criado no config.yaml com essa janela (cópia: ${x.copia.split("/").pop()}).`
          : `Gravado no config.yaml (cópia: ${x.copia.split("/").pop()}).`,
      );
      qc.invalidateQueries({ queryKey: ["llm-perfis"] });
      setConfirmar(false);
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const [comparar, setComparar] = useState(false);
  const mesmo = rec && rec.context_window === r.atual.context_window && rec.max_tokens_saida === r.atual.max_tokens_saida;
  const est = Object.fromEntries((r.estimativa_caso ?? []).map((e) => [e.janela, e]));
  const media = (xs: number[]) => (xs.length ? Math.round(xs.reduce((a, b) => a + b, 0) / xs.length) : null);
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi rotulo="Perfil" valor={r.perfil} detalhe={r.modelo} />
        <Kpi rotulo="Janela atual" valor={num(r.atual.context_window)} detalhe={`resposta até ${num(r.atual.max_tokens_saida)}`} />
        <Kpi
          rotulo="Cabe na GPU até"
          valor={mx ? num(mx.context_window) : "—"}
          detalhe={r.gpu_inicial?.nome ?? (r.janela_modelo ? `modelo aceita ${num(r.janela_modelo)}` : undefined)}
        />
        <Kpi
          rotulo="Recomendada"
          valor={rec ? num(rec.context_window) : "—"}
          detalhe={rec ? `resposta até ${num(rec.max_tokens_saida)}` : "nenhuma coube com folga"}
          tom={rec ? "ok" : "warn"}
        />
      </div>
      {motivo && <div className="text-sm">Por quê: {motivo}.</div>}
      {superada && (
        <div className="text-sm text-warn">
          Há calibração mais recente deste perfil:{" "}
          <Link to={`/tarefas/${ult!.tarefa}`} className="text-accent hover:underline">
            tarefa #{ult!.tarefa}
          </Link>
          . Use a recomendação de lá.
        </div>
      )}

      {(r.qualidade?.length ?? 0) > 0 && (
        <div className="space-y-1">
          <div className="text-sm font-medium">Prova de qualidade (fatos plantados em conversa fictícia)</div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-muted">
                <tr>
                  <th className="py-1 pr-3">Janela</th>
                  <th className="py-1 pr-3">Lote fatos / dossiê</th>
                  <th className="py-1 pr-3">Fatos achados</th>
                  <th className="py-1 pr-3" title="Achou o fato plantado, mas citou outro item">
                    Item errado
                  </th>
                  <th className="py-1 pr-3">Perdidos</th>
                  <th className="py-1 pr-3">Tempo por pedido</th>
                  <th className="py-1">Síntese do caso</th>
                </tr>
              </thead>
              <tbody>
                {r.qualidade!.map((q) => {
                  const recomendada = rec?.context_window === q.janela;
                  const tf = media(q.chamadas.filter((c) => c.parte === "fatos").map((c) => c.segundos));
                  const td = media(q.chamadas.filter((c) => c.parte === "dossie").map((c) => c.segundos));
                  const perdidos = Object.entries(q.perdidos_em.reduce<Record<string, number>>((a, x) => ({ ...a, [x]: (a[x] ?? 0) + 1 }), {}));
                  return (
                    <tr key={q.janela} className={clsx("border-t border-border", recomendada && "bg-ok/10 font-medium")}>
                      <td className="py-1 pr-3 tabular-nums">
                        {num(q.janela)}
                        {recomendada && " ★"}
                      </td>
                      <td className="py-1 pr-3 tabular-nums">
                        {num(q.lote_fatos)} / {num(q.lote_dossie)}
                      </td>
                      <td className={clsx("py-1 pr-3 tabular-nums", q.taxa >= 0.95 ? "text-ok" : q.taxa >= 0.8 ? "text-warn" : "text-danger")}>
                        {q.achados} de {q.total} ({Math.round(q.taxa * 100)}%)
                      </td>
                      <td className={clsx("py-1 pr-3 tabular-nums", q.item_errado ? "text-danger" : undefined)}>{q.item_errado ?? "—"}</td>
                      <td className="py-1 pr-3">
                        {perdidos.length ? perdidos.map(([k, n]) => `${n} no ${k}`).join(", ") : "—"}
                        {q.erros.length ? ` · ${q.erros.length} erro(s)` : ""}
                      </td>
                      <td className="py-1 pr-3 tabular-nums">
                        {tf != null ? `fatos ${tf} s` : "—"} · {td != null ? `dossiê ${td} s` : "—"}
                      </td>
                      <td className="py-1 tabular-nums">
                        {est[q.janela]
                          ? `~${horas(est[q.janela].segundos)} (${num(est[q.janela].chamadas_fatos + est[q.janela].chamadas_dossie)} chamadas)`
                          : "—"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="text-xs text-muted">
            Seis fatos plantados no começo, no meio e no fim de conversas do tamanho dos lotes de cada janela, nos prompts reais de fatos e dossiê, com números
            de item como os de um caso de verdade. “Item errado”: achou o fato, mas citou outro número (não conta como achado). Aceita a maior janela que acha
            pelo menos 95% do que a melhor acha. O tempo do caso é estimado pelas respostas reais já feitas nele.
          </div>
        </div>
      )}

      <details>
        <summary className="cursor-pointer text-sm font-medium">Memória da GPU por janela</summary>
        <div className="mt-2 overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-muted">
              <tr>
                <th className="py-1 pr-3">Janela</th>
                <th className="py-1 pr-3">Na GPU</th>
                <th className="py-1 pr-3">VRAM livre</th>
                <th className="py-1 pr-3">Carga</th>
                <th className="py-1 pr-3">Velocidade</th>
                <th className="py-1 pr-3">Pedido grande</th>
                <th className="py-1">Situação</th>
              </tr>
            </thead>
            <tbody>
              {r.medidas.map((m) => (
                <tr key={m.janela} className="border-t border-border">
                  <td className="py-1 pr-3 tabular-nums">{num(m.janela)}</td>
                  <td className="py-1 pr-3 tabular-nums">{m.fracao_gpu == null ? "—" : `${Math.round(m.fracao_gpu * 100)}%`}</td>
                  <td className="py-1 pr-3 tabular-nums">{m.livre_mib == null ? "—" : `${num(m.livre_mib)} MiB`}</td>
                  <td className="py-1 pr-3 tabular-nums">{m.carga_s == null ? "—" : `${m.carga_s} s`}</td>
                  <td className="py-1 pr-3 tabular-nums">{m.tokens_s ? `${m.tokens_s} tok/s` : "—"}</td>
                  <td className="py-1 pr-3 tabular-nums">{m.prova_tokens ? `${num(m.prova_tokens)} tok em ${m.prova_s} s` : "—"}</td>
                  <td className={clsx("py-1", m.com_folga ? "text-ok" : m.coube ? "text-warn" : "text-danger")}>
                    {mx?.context_window === m.janela
                      ? "máximo que cabe"
                      : m.com_folga
                        ? "cabe"
                        : m.coube
                          ? `cabe sem folga (< ${r.folga_mib} MiB livres)`
                          : `não cabe${m.erro ? ` · ${m.erro}` : " · parte foi para a CPU"}`}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>

      {rec && admin && !superada && (
        <div className="flex flex-wrap items-center gap-2">
          {!mesmo && !confirmar && (
            <button className="btn btn-primary" onClick={() => setConfirmar(true)}>
              <Check className="size-4" /> Aplicar ao perfil
            </button>
          )}
          {!mesmo && confirmar && (
            <>
              <span className="text-sm">
                Gravar no config.yaml, perfil <b>{r.perfil}</b>: janela {num(r.atual.context_window)} → <b>{num(rec.context_window)}</b>, resposta{" "}
                {num(r.atual.max_tokens_saida)} → <b>{num(rec.max_tokens_saida)}</b>?
                {!liberada && <span className="text-danger"> Sem comparação real aprovando: fica registrado na auditoria.</span>}
              </span>
              <button
                className={clsx("btn", liberada ? "btn-primary" : "border-danger text-danger")}
                onClick={() => aplicar.mutate()}
                disabled={aplicar.isPending || aplicar.isSuccess}
              >
                {aplicar.isSuccess ? "Gravado" : liberada ? "Confirmar" : "Aplicar mesmo assim"}
              </button>
              <button className="btn" onClick={() => setConfirmar(false)}>
                Cancelar
              </button>
            </>
          )}
          <button
            className="btn"
            onClick={() => setComparar((x) => !x)}
            title="Gera fatos e dossiês de conversas do caso com as duas janelas, num rascunho (o caso não muda), para você comparar antes de aplicar."
          >
            <Scale className="size-4" /> Comparar em conversas do caso
          </button>
        </div>
      )}
      {comparar && rec && (
        <FormComparar
          perfil={r.perfil}
          sugestoes={[rec.context_window, ...(r.qualidade ?? []).map((q) => q.janela), ...(mx ? [mx.context_window] : [])]}
          onClose={() => setComparar(false)}
        />
      )}
      {rec && admin && !superada && !mesmo && pedeComparacao && (
        <div className={clsx("text-sm", cmpValida && cmp.aprovada ? "text-ok" : "text-warn")}>
          {cmp && cmp.desatualizada ? (
            <>
              A comparação em conversas do caso (
              <Link to={`/tarefas/${cmp.tarefa}`} className="text-accent hover:underline">
                tarefa #{cmp.tarefa}
              </Link>
              ) é de antes da mudança na síntese (prompts de fatos e dossiê): compare de novo antes de aplicar.
            </>
          ) : cmp ? (
            <>
              A comparação em conversas do caso (
              <Link to={`/tarefas/${cmp.tarefa}`} className="text-accent hover:underline">
                tarefa #{cmp.tarefa}
              </Link>
              , {cmp.conversas} conversa(s)){" "}
              {cmp.aprovada ? `aprovou a janela ${num(rec.context_window)}.` : `reprovou a janela ${num(rec.context_window)}: ${cmp.motivos.join("; ")}.`}
            </>
          ) : (
            <>
              Antes de aumentar a janela, compare em conversas do caso: a prova fictícia não pega todos os erros (ex.: o modelo citar o número de item errado
              com lote maior).
            </>
          )}
        </div>
      )}
      {mesmo && <div className="text-xs text-muted">O perfil já está com os valores recomendados.</div>}
      <div className="text-xs text-muted">
        Aplicar faz cópia de segurança do config.yaml, registra na auditoria e vale a partir da próxima tarefa, sem reiniciar o servidor. Medido com a placa
        como estava agora: se outros programas passarem a usar a GPU, ou o modelo ou a placa mudarem, calibre de novo.
      </div>
    </div>
  );
}

/** Dossiê compacto para a comparação lado a lado. */
function DossieCurto({ x }: { x: LadoComparacao }) {
  if (x.erro) return <div className="text-sm text-danger">{x.erro}</div>;
  const d = x.dossie ?? {};
  return (
    <div className="space-y-2 text-[0.8125rem] leading-relaxed">
      {(d.sintese ?? []).map((e, i) => (
        <p key={i} className={clsx(e.sem_fonte && "text-warn")}>
          {e.texto}{" "}
          <span className="text-xs">
            {e.audios.map((a) => (
              <Fragment key={a}>
                {" "}
                <LinkItem alvo={{ tipo: "item", id: a }} />
              </Fragment>
            ))}
          </span>
        </p>
      ))}
      {(d.cronologia?.length ?? 0) > 0 && (
        <ul className="list-disc space-y-0.5 pl-5">
          {d.cronologia!.map((e, i) => (
            <li key={i} className={clsx(e.sem_fonte && "text-warn")}>
              {e.data && <span className="text-muted">{e.data} · </span>}
              {e.texto}{" "}
              <span className="text-xs">
                {e.audios.map((a) => (
                  <Fragment key={a}>
                    {" "}
                    <LinkItem alvo={{ tipo: "item", id: a }} />
                  </Fragment>
                ))}
              </span>
            </li>
          ))}
        </ul>
      )}
      {(x.fatos_lista?.length ?? 0) > 0 && (
        <details>
          <summary className="cursor-pointer text-xs text-muted">{x.fatos_lista!.length} fatos</summary>
          <ul className="mt-1 list-disc space-y-0.5 pl-5 text-xs">
            {x.fatos_lista!.map((f, i) => (
              <li key={i} className={clsx(f.trecho_confere === 0 && "text-warn")}>
                [{f.tipo}] {f.descricao}
                {f.valor ? ` · ${f.valor}` : ""} <LinkItem alvo={{ tipo: "item", id: f.audio_id }} />
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

/** Aprovada: grava a candidata no perfil (o servidor confere se é a comparação mais recente dessa janela, com os
 * prompts atuais, e, se a janela aumenta, se a última calibração mostrou que cabe na GPU). */
function AplicarComparada({ r }: { r: Comparacao }) {
  const toast = useToast();
  const qc = useQueryClient();
  const [confirmar, setConfirmar] = useState(false);
  const j = r.candidata.context_window;
  const aplicar = useMutation({
    mutationFn: () => api.post<JanelaAplicada>(`/llm/perfis/${encodeURIComponent(r.perfil)}/janela-comparada`, { janela: j }),
    onSuccess: (x) => {
      toast(
        x.perfil !== r.perfil
          ? `Perfil ${x.perfil} criado no config.yaml com a janela ${num(j)} (cópia: ${x.copia.split("/").pop()}).`
          : `Janela ${num(j)} gravada no config.yaml (cópia: ${x.copia.split("/").pop()}).`,
      );
      qc.invalidateQueries({ queryKey: ["llm-perfis"] });
      qc.invalidateQueries({ queryKey: ["llm-detectar", r.perfil] });
      setConfirmar(false);
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  if (!confirmar)
    return (
      <button type="button" className="btn btn-primary" onClick={() => setConfirmar(true)} disabled={aplicar.isSuccess}>
        <Check className="size-4" /> {aplicar.isSuccess ? "Gravado" : "Aplicar esta janela"}
      </button>
    );
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="text-sm">
        Gravar no config.yaml, perfil <b>{r.perfil}</b>: janela <b>{num(j)}</b>, resposta até <b>{num(r.candidata.max_tokens_saida)}</b>?
      </span>
      <button type="button" className="btn btn-primary" onClick={() => aplicar.mutate()} disabled={aplicar.isPending}>
        Confirmar
      </button>
      <button type="button" className="btn" onClick={() => setConfirmar(false)}>
        Cancelar
      </button>
    </div>
  );
}

/** Resultado da comparação de janelas: números por conversa e os dois dossiês lado a lado. */
function ResultadoComparacao({ r }: { r: Comparacao }) {
  const { admin } = useAuth();
  const a = r.atual.context_window;
  const c = r.candidata.context_window;
  const ta = r.totais.atual;
  const tc = r.totais.candidata;
  const linhas: [keyof typeof ta, string][] = [
    ["fatos", "Fatos"],
    ["trechos_divergentes", "Citações que não conferem"],
    ["fatos_refs_invalidas", "Fatos com item inexistente"],
    ["sem_fonte", "Afirmações sem fonte"],
    ["dossie_refs_invalidas", "Referências inválidas no dossiê"],
    ["pessoas", "Pessoas"],
    ["cronologia", "Entradas na cronologia"],
    ["chamadas", "Chamadas novas"],
    ["segundos", "Tempo (s)"],
    ["erros", "Falhas"],
  ];
  return (
    <div className="space-y-4">
      <div className="text-sm">
        Perfil <b>{r.perfil}</b> ({r.modelo}) · janela atual <b>{num(a)}</b> × candidata <b>{num(c)}</b> · rascunho em memória: os resultados do caso não
        mudaram.
      </div>
      {r.veredito && (
        <div className={clsx("card p-3 text-sm", r.veredito.aprovada ? "border-ok/50 bg-ok/10" : "border-danger/50 bg-danger/10")}>
          <b>
            Veredito: janela {num(c)} {r.veredito.aprovada ? "aprovada" : "reprovada"}
          </b>
          {r.veredito.aprovada ? " — não piorou nas conversas comparadas. Leia os dossiês antes de aplicar." : ` — ${r.veredito.motivos.join("; ")}.`}
        </div>
      )}
      {admin && r.veredito?.aprovada && <AplicarComparada r={r} />}
      <table className="w-full max-w-xl text-sm">
        <thead className="text-left text-xs text-muted">
          <tr>
            <th className="py-1 pr-3">Total nas {r.conversas.length} conversas</th>
            <th className="py-1 pr-3 text-right">{num(a)}</th>
            <th className="py-1 text-right">{num(c)}</th>
          </tr>
        </thead>
        <tbody>
          {linhas.map(([k, rot]) => (
            <tr key={k} className="border-t border-border">
              <td className="py-1 pr-3">{rot}</td>
              <td className="py-1 pr-3 text-right tabular-nums">{num(ta[k] ?? 0)}</td>
              <td className="py-1 text-right tabular-nums">{num(tc[k] ?? 0)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="text-xs text-muted">
        Mais fatos e mais entradas na cronologia é bom só se forem corretos; citações que não conferem e afirmações sem fonte são os sinais de piora. Leia os
        dossiês abaixo antes de decidir.
      </div>
      {r.conversas.map((cv) => (
        <details key={cv.id} className="card p-3">
          <summary className="cursor-pointer text-sm font-medium">
            Conversa #{cv.id} · {num(cv.itens)} itens relevantes
          </summary>
          <div className="mt-3 grid gap-4 lg:grid-cols-2">
            {(
              [
                ["atual", a],
                ["candidata", c],
              ] as const
            ).map(([lado, j]) => (
              <div key={lado} className="space-y-2">
                <div className="text-xs font-semibold uppercase text-muted">
                  Janela {num(j)} · {cv[lado].chamadas} chamadas novas · {cv[lado].segundos} s
                </div>
                <DossieCurto x={cv[lado]} />
              </div>
            ))}
          </div>
        </details>
      ))}
    </div>
  );
}

/** Fim da importação do retorno de dados cadastrais do Google: a certidão dos ofícios desta importação, e o resto do
 *  resultado como sempre. */
function ResultadoGoogleCadastral({ r }: { r: Resultados["importar_google"] }) {
  const [aberta, setAberta] = useState(false);
  const ids = (r.retornos ?? []).map((x) => x.retorno_id);
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn btn-primary" onClick={() => setAberta(true)}>
          <FileText className="size-4" /> Certidão de recebimento
        </button>
        <Link to="/fontes/retornos-google" className="btn">
          <ExternalLink className="size-4" /> Retornos do Google
        </Link>
      </div>
      {aberta && <CertidaoGoogle inicial={ids} onClose={() => setAberta(false)} />}
      <pre className="overflow-x-auto rounded-xl bg-surface-2 p-3 font-mono text-[0.71875rem] text-muted">{JSON.stringify(r, null, 2)}</pre>
    </div>
  );
}

export function Resultado({ t }: { t: Tarefa }) {
  // Cada condição testa a operação e o resultado juntos: assim o tipo do resultado é o da operação.
  if (t.operacao === "calibrar_janela" && t.resultado) return <ResultadoCalibracao r={t.resultado} tarefaId={t.id} />;
  if (t.operacao === "comparar_janela" && t.resultado) return <ResultadoComparacao r={t.resultado} />;
  if (t.operacao === "ler_formatos" && t.resultado) {
    const r = t.resultado;
    return (
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi rotulo="Lidos" valor={num(r.lidos)} tom="ok" />
        <Kpi rotulo="Não abriram" valor={num(r.ilegiveis)} tom={r.ilegiveis ? "warn" : "ok"} />
      </div>
    );
  }
  if (t.operacao === "analise_llm" && t.resultado) {
    const r = t.resultado;
    const rel = r.relevancia;
    return (
      <div className="space-y-3">
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Kpi rotulo="Itens analisados" valor={num(r.itens)} detalhe={`+${num(r.herdados)} herdados · análise #${r.analise_id}`} />
          <Kpi
            rotulo="Relevância alta / média"
            valor={`${num(rel["3"])} / ${num(rel["2"])}`}
            detalhe={`${num(rel["1"])} baixa · ${num(rel["0"])} irrelevante`}
          />
          <Kpi rotulo="Blocos" valor={num(r.blocos)} detalhe={`${num(r.blocos_cache)} reaproveitados · ${num(r.blocos_falha)} falhas`} />
          <Kpi
            rotulo="Tokens"
            valor={num((r.tokens_entrada ?? 0) + (r.tokens_saida ?? 0))}
            detalhe={`${r.modelo}${r.custo_usd != null ? ` · US$ ${Number(r.custo_usd).toFixed(2)}` : ""}${r.remoto ? " · externo" : ""}`}
          />
        </div>
        {(r.itens_faltando > 0 || r.trechos_divergentes > 0) && (
          <div className="text-xs text-warn">
            {r.itens_faltando > 0 && `${num(r.itens_faltando)} itens ficaram sem resposta (rode de novo para completar). `}
            {r.trechos_divergentes > 0 && `${num(r.trechos_divergentes)} citações não conferem literalmente com a transcrição.`}
          </div>
        )}
        {(r.trechos_ajustados ?? 0) > 0 && (
          <div className="text-xs text-muted">{num(r.trechos_ajustados ?? 0)} citações quase literais foram trocadas pela redação exata da transcrição.</div>
        )}
        <Link to="/triagem" className="btn btn-primary">
          <ExternalLink className="size-4" /> Abrir a triagem
        </Link>
      </div>
    );
  }
  if (t.operacao === "exportar" && t.resultado) {
    const r = t.resultado;
    return (
      <div className="card p-4 text-sm">
        {num(r.arquivos)} arquivos gerados em <span className="break-all font-mono text-xs">{r.destino}</span> (com manifesto.json e SHA-256 de cada arquivo).
      </div>
    );
  }
  if (t.operacao === "importar_google" && t.resultado?.retornos?.length) return <ResultadoGoogleCadastral r={t.resultado} />;
  if (!t.resultado) return null;
  return <pre className="overflow-x-auto rounded-xl bg-surface-2 p-3 font-mono text-[0.71875rem] text-muted">{JSON.stringify(t.resultado, null, 2)}</pre>;
}

type AcaoTarefa = { tipo: "destravar" | "apagar" | "limpar"; t?: Tarefa };

/** Ações do modo administrador sobre tarefas (instância): destravar, apagar do histórico, limpar o histórico. */
function AcaoTarefaAdmin({ acao, onClose, onApagada }: { acao: AcaoTarefa; onClose: () => void; onApagada?: () => void }) {
  const executar = useAcaoAdmin();
  const { caso } = useCaso();
  const t = acao.t;
  if (acao.tipo === "destravar" && t)
    return (
      <ConfirmarAcao
        titulo={`Destravar a tarefa #${t.id}`}
        texto={
          <>
            Marca “{t.titulo}” como <b>interrompida</b> e pede ao processo, se ainda estiver vivo, que pare no próximo ponto seguro. Use quando a tarefa ficou
            presa em “{t.estado}” (processo morto, máquina reiniciada).
          </>
        }
        botao="Destravar"
        onClose={onClose}
        onConfirmar={async (o) => {
          await executar((forcar) => api.post(`/admin/instancia/tarefas/${t.id}/destravar`, { ...o, forcar }), `Tarefa #${t.id} destravada.`);
        }}
      />
    );
  const uma = acao.tipo === "apagar" && t;
  return (
    <ConfirmarAcao
      titulo={uma ? `Apagar a tarefa #${t.id} do histórico` : "Limpar o histórico de tarefas do caso"}
      texto={
        <>
          {uma ? `Remove “${t.titulo}” e o registro dela` : "Remove todas as tarefas finalizadas deste caso e seus registros"} da lista de tarefas. O resultado
          delas no caso não muda e o registro permanente continua em Administração → Execuções. Pode ser desfeito em Operações (escopo Instância).
        </>
      }
      botao={uma ? "Apagar do histórico" : "Limpar histórico"}
      perigo
      onClose={onClose}
      onConfirmar={async (o) => {
        const r = await executar(
          (forcar) => api.post("/admin/instancia/tarefas/apagar", { ...o, forcar, ...(uma ? { ids: [t.id] } : { caso: caso?.slug }) }),
          uma ? `Tarefa #${t.id} apagada do histórico.` : "Histórico de tarefas limpo.",
        );
        if (r) onApagada?.();
      }}
    />
  );
}

function Detalhe({ id }: { id: number }) {
  const { tarefa: t, eventos, error } = useTarefaAoVivo(id);
  const [acaoAdmin, setAcaoAdmin] = useState<AcaoTarefa | null>(null);
  const nav = useNavigate();
  const { user, admin } = useAuth();
  const toast = useToast();
  const cancelar = useMutation({
    mutationFn: () => api.post<Tarefa>(`/tarefas/${id}/cancelar`),
    onSuccess: () => toast("Cancelamento solicitado."),
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  if (error) return <Erro erro={error} />;
  if (!t) return <Carregando />;
  const podeCancelar = ativa(t) && (admin || t.usuario === user?.login) && !t.cancelar;
  return (
    <div className="space-y-5 fade-in">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-lg font-semibold">
              <ComLinksDeItem texto={t.titulo} />
            </h2>
            <EstadoChip estado={t.estado} />
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
            <span>#{t.id}</span>
            <span className="flex items-center gap-1">
              {t.origem === "cli" ? <Terminal className="size-3.5" /> : <Monitor className="size-3.5" />} {t.usuario} (
              {t.origem === "cli" ? "linha de comando" : "interface"})
            </span>
            <span>criada {dataUtc(t.criado_em)}</span>
            <span>duração {duracao(t.iniciado_em, t.finalizado_em)}</span>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {podeCancelar && (
            <button className="btn text-danger" onClick={() => cancelar.mutate()} disabled={cancelar.isPending}>
              <Ban className="size-4" /> Cancelar
            </button>
          )}
          {ativa(t) ? (
            <BotaoAdmin titulo="Marcar como interrompida (tarefa presa)" onClick={() => setAcaoAdmin({ tipo: "destravar", t })}>
              <Unlock className="size-3.5" /> Destravar
            </BotaoAdmin>
          ) : (
            <BotaoAdmin perigo titulo="Apagar do histórico de tarefas" onClick={() => setAcaoAdmin({ tipo: "apagar", t })}>
              <Trash2 className="size-3.5" /> Apagar do histórico
            </BotaoAdmin>
          )}
        </div>
      </div>
      {acaoAdmin && <AcaoTarefaAdmin acao={acaoAdmin} onClose={() => setAcaoAdmin(null)} onApagada={() => nav("/tarefas")} />}

      {ativa(t) && (
        <div className="card p-4">
          <div className="mb-2 flex justify-between text-sm">
            <span>{t.cancelar ? "Cancelando…" : t.estado === "fila" ? "Aguardando na fila…" : textoProgresso(t)}</span>
          </div>
          <Barra feito={t.feito} total={t.total} indeterminada={t.estado === "fila" || !t.total} />
          {t.operacao === "analise_llm" && t.estado === "executando" && (
            <div className="mt-2 text-xs text-muted">
              {t.mensagem && (
                <span className="text-text">
                  <ComLinksDeItem texto={t.mensagem} />.{" "}
                </span>
              )}
              Cada bloco é gravado ao terminar: se cancelar, rodar de novo retoma de onde parou sem repetir chamadas.
            </div>
          )}
        </div>
      )}

      {(t.estado === "concluida" || t.estado === "parcial") && (
        <div className="space-y-3">
          <Resultado t={t} />
          {["reprocessar", "remover_fonte"].includes(t.operacao) && (
            <div className="flex gap-2">
              <Link to="/" className="btn">
                Ver painel
              </Link>
              <Link to="/fontes" className="btn">
                Ver fontes
              </Link>
            </div>
          )}
        </div>
      )}
      {t.erro && t.estado !== "concluida" && (
        <div className={clsx("card p-4 text-sm", t.estado === "parcial" ? "border-warn/40 text-warn" : "border-danger/40 text-danger")}>{t.erro}</div>
      )}

      <div className="grid gap-5 xl:grid-cols-[1fr_1.4fr]">
        <div>
          <div className="label mb-2">Parâmetros</div>
          <dl className="card grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 p-4 text-sm">
            {Object.entries(t.parametros).map(([k, v]) => (
              <div key={k} className="contents">
                <dt className="text-muted">{ROTULO_PARAM[k] ?? k}</dt>
                <dd className="break-all font-mono text-xs leading-5">{valor(v)}</dd>
              </div>
            ))}
            {!Object.keys(t.parametros).length && <dd className="col-span-2 text-muted">Sem parâmetros (usa a configuração do caso).</dd>}
          </dl>
        </div>
        <div>
          <div className="label mb-2">Registro</div>
          <Log eventos={eventos} />
        </div>
      </div>
    </div>
  );
}

export default function Tarefas() {
  const { id } = useParams();
  const nav = useNavigate();
  const { data, isLoading } = useQuery({
    queryKey: ["tarefas", "todas"],
    queryFn: () => api.get<Tarefa[]>("/tarefas", { limit: 200 }),
    refetchInterval: (q) => (q.state.data?.some(ativa) ? 2000 : 15000),
  });
  const sel = id ? Number(id) : data?.[0]?.id;
  const [limpar, setLimpar] = useState(false);
  return (
    <div className="flex h-full flex-col">
      <Cabecalho titulo="Tarefas" sub="Importações, reprocessamentos e exportações do caso, pela interface ou pela linha de comando.">
        <BotaoAdmin perigo titulo="Apagar do histórico todas as tarefas finalizadas deste caso" onClick={() => setLimpar(true)}>
          <Trash2 className="size-3.5" /> Limpar histórico
        </BotaoAdmin>
      </Cabecalho>
      {limpar && <AcaoTarefaAdmin acao={{ tipo: "limpar" }} onClose={() => setLimpar(false)} onApagada={() => nav("/tarefas")} />}
      <div className="k-md flex min-h-0 flex-1" data-detalhe={!!id}>
        <div className="k-md-lista w-96 shrink-0 overflow-y-auto border-r border-border">
          {isLoading ? (
            <Carregando />
          ) : !data?.length ? (
            <Vazio titulo="Nenhuma tarefa ainda">Importe dados em Fontes para começar.</Vazio>
          ) : (
            data.map((t) => {
              const E = ESTADO[t.estado];
              return (
                <button
                  key={t.id}
                  onClick={() => nav(`/tarefas/${t.id}`)}
                  className={clsx(
                    "block w-full border-b border-border/60 px-4 py-3 text-left transition",
                    sel === t.id ? "bg-accent-soft" : "hover:bg-surface-2",
                  )}
                >
                  <div className="flex items-center gap-2">
                    <E.icone className={clsx("size-4 shrink-0", E.cor, t.estado === "executando" && "animate-spin")} />
                    <span className="min-w-0 flex-1 truncate text-sm font-medium">{t.titulo}</span>
                    {t.origem === "cli" && <Terminal className="size-3.5 text-faint" />}
                  </div>
                  <div className="mt-1 flex justify-between pl-6 text-xs text-muted">
                    <span>{t.usuario}</span>
                    <span>{dataUtc(t.criado_em)}</span>
                  </div>
                  {t.estado === "executando" && (
                    <div className="mt-2 pl-6">
                      <Barra feito={t.feito} total={t.total} />
                    </div>
                  )}
                </button>
              );
            })
          )}
        </div>
        <div className="k-md-detalhe min-w-0 flex-1 overflow-y-auto p-6">
          <div className="k-voltar-faixa hidden">
            <VoltarCelular rotulo="Tarefas" onClick={() => nav("/tarefas")} />
          </div>
          {sel ? (
            <Detalhe key={sel} id={sel} />
          ) : (
            <div className="grid h-full place-items-center text-center text-sm text-muted">
              <div>
                <ListChecks className="mx-auto mb-2 size-8 text-faint" />
                Selecione uma tarefa.
                <div className="mt-3">
                  <Link to="/fontes/importar" className="btn">
                    <ExternalLink className="size-4" /> Importar dados
                  </Link>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
