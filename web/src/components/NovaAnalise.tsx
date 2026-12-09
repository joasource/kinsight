import { useEstadoQueReinicia } from "@/lib/reinicia";
import clsx from "clsx";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Calculator, Globe, Play, ShieldAlert, Sparkles, TriangleAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, previaDe } from "@/api/client";
import type { EstimativaAnalise, PerfisLlm, Tarefa } from "@/api/types";
import { num } from "@/lib/format";
import { useMeta } from "./Layout";
import { Carregando, Modal, Segmentado, useToast } from "./ui";

type Escopo = "caso" | "conta" | "conversas" | "amostra";

function tempo(seg: number) {
  if (seg < 90) return `${seg} s`;
  const m = Math.round(seg / 60);
  return m < 90 ? `${m} min` : `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")} min`;
}

const ROTULO_TIPO_ANALISE: Record<string, string> = { audio: "áudios", texto: "mensagens", imagem: "imagens", video: "vídeos", documento: "documentos" };

export default function NovaAnalise({ onClose, conversa }: { onClose: () => void; conversa?: number }) {
  const nav = useNavigate();
  const toast = useToast();
  const { data: meta } = useMeta();
  const { data: pf } = useQuery({
    queryKey: ["llm-perfis"],
    queryFn: () => api.get<PerfisLlm>("/llm/perfis"),
  });
  const [perfil, setPerfil] = useState("");
  const [escopo, setEscopo] = useState<Escopo>(conversa ? "conversas" : "amostra");
  const [conta, setConta] = useState("");
  const [conversas, setConversas] = useState(conversa ? String(conversa) : "");
  const [limite, setLimite] = useState(200);
  const [reanalisar, setReanalisar] = useState(false);
  const [paralelo, setParalelo] = useState("");
  const [promocoes, setPromocoes] = useState(false);
  const [atividade, setAtividade] = useState(false);
  const [fotos, setFotos] = useState(false);

  useEffect(() => {
    if (pf && !perfil) setPerfil(pf.padrao);
  }, [pf, perfil]);

  const params = () => ({
    perfil: perfil || null,
    contas: escopo === "conta" && conta ? [Number(conta)] : [],
    conversas:
      escopo === "conversas"
        ? conversas
            .split(/[\s,;]+/)
            .map(Number)
            .filter((n) => n > 0)
        : [],
    limite_itens: escopo === "amostra" ? limite : null,
    reanalisar,
    paralelo: paralelo ? Math.min(64, Math.max(1, Number(paralelo))) : null,
    ...(promocoes ? { incluir_promocoes: true } : {}),
    ...(atividade ? { incluir_atividade: true } : {}),
    ...(fotos ? { incluir_google_fotos: true } : {}),
  });

  // a estimativa vale para estes parâmetros: mudou algum, some
  const [est, setEst] = useEstadoQueReinicia<EstimativaAnalise | null>(JSON.stringify(params()), () => null);

  const estimar = useMutation({
    mutationFn: () => previaDe("analise_llm", params()),
    onSuccess: setEst,
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const iniciar = useMutation({
    mutationFn: () => api.post<Tarefa>("/tarefas", { operacao: "analise_llm", parametros: params() }),
    onSuccess: (t) => nav(`/tarefas/${t.id}`),
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });

  const sel = pf?.perfis.find((p) => p.nome === perfil);
  const bloqueio =
    sel?.remoto && !sel.allow_remote
      ? "Este perfil aponta para servidor externo e não tem allow_remote: true no config.yaml."
      : sel?.remoto && !pf?.autorizacao_externo
        ? "O caso não tem autorização registrada para envio a provedor externo (Configurações do caso)."
        : sel?.chave_presente === false
          ? `Falta a chave de API (${sel.api_key_env}) no arquivo .env do servidor.`
          : null;

  return (
    <Modal titulo="Nova análise por IA" onClose={onClose} largura="max-w-2xl">
      {!pf ? (
        <Carregando />
      ) : (
        <div className="space-y-5">
          <div>
            <div className="mb-1.5 text-sm font-medium">Modelo</div>
            <div className="grid gap-2 sm:grid-cols-2">
              {pf.perfis.map((p) => (
                <button
                  key={p.nome}
                  onClick={() => setPerfil(p.nome)}
                  className={clsx(
                    "rounded-xl border px-3 py-2.5 text-left transition",
                    perfil === p.nome ? "border-accent bg-accent-soft/50" : "border-border hover:border-border-strong",
                  )}
                >
                  <div className="flex items-center gap-1.5 text-sm font-medium">
                    {p.remoto ? <Globe className="size-3.5 text-warn" /> : <Sparkles className="size-3.5 text-accent" />}
                    {p.nome}
                    {p.nome === pf.padrao && <span className="chip py-0 text-[0.625rem]">padrão</span>}
                    {p.detectado && <span className="chip py-0 text-[0.625rem]">detectado</span>}
                  </div>
                  <div className="mt-0.5 truncate text-xs text-muted">
                    {p.detectado
                      ? `ajustes de ${p.herda_de}${p.apelidos.length ? ` · = ${p.apelidos.join(", ")}` : ""}`
                      : `${p.modelo} · ${p.remoto ? "externo" : "local"} · ${p.max_concorrencia} em paralelo`}
                  </div>
                  {p.chave_presente === false && <div className="mt-0.5 text-[0.6875rem] text-danger">sem chave de API</div>}
                </button>
              ))}
            </div>
          </div>

          <div>
            <div className="mb-1.5 text-sm font-medium">O que analisar</div>
            <Segmentado<Escopo>
              valor={escopo}
              onChange={setEscopo}
              opcoes={[
                { valor: "amostra", rotulo: "Amostra (calibrar)" },
                { valor: "conversas", rotulo: "Conversas" },
                { valor: "conta", rotulo: "Uma conta" },
                { valor: "caso", rotulo: "Todo o caso" },
              ]}
            />
            <div className="mt-2.5">
              {escopo === "amostra" && (
                <label className="flex items-center gap-2 text-sm text-muted">
                  Primeiros
                  <input className="input w-24" type="number" min={1} value={limite} onChange={(e) => setLimite(Math.max(1, Number(e.target.value)))} />
                  itens, na ordem conta → conversa → data. Bom para ajustar briefing e categorias antes do caso inteiro.
                </label>
              )}
              {escopo === "conversas" && (
                <input
                  className="input w-full"
                  placeholder="IDs das conversas, separados por vírgula (ex.: 12, 57)"
                  value={conversas}
                  onChange={(e) => setConversas(e.target.value)}
                />
              )}
              {escopo === "conta" && (
                <select className="input w-full" value={conta} onChange={(e) => setConta(e.target.value)}>
                  <option value="">Escolha a conta…</option>
                  {meta?.contas.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.rotulo || c.telefone} ({num(c.n)} áudios)
                    </option>
                  ))}
                </select>
              )}
              {escopo === "caso" && (
                <div className="text-sm text-muted">Todas as conversas do caso. Blocos já analisados com o mesmo pedido são reaproveitados sem custo.</div>
              )}
            </div>
          </div>

          <label className="flex cursor-pointer items-start gap-3">
            <input type="checkbox" className="mt-1 size-4 accent-[var(--accent)]" checked={reanalisar} onChange={(e) => setReanalisar(e.target.checked)} />
            <div>
              <div className="text-sm font-medium">Ignorar resultados anteriores</div>
              <div className="text-xs text-muted">Chama o modelo de novo mesmo para trechos já respondidos (para comparar execuções).</div>
            </div>
          </label>

          {!!meta?.emails_gmail && (
            <label className="flex cursor-pointer items-start gap-3">
              <input type="checkbox" className="mt-1 size-4 accent-[var(--accent)]" checked={promocoes} onChange={(e) => setPromocoes(e.target.checked)} />
              <div>
                <div className="text-sm font-medium">Incluir Promoções e Social do Gmail</div>
                <div className="text-xs text-muted">Por padrão os e-mails dessas duas categorias ficam fora da triagem; Atualizações entram.</div>
              </div>
            </label>
          )}

          {!!meta?.atividades_google && (
            <label className="flex cursor-pointer items-start gap-3">
              <input type="checkbox" className="mt-1 size-4 accent-[var(--accent)]" checked={atividade} onChange={(e) => setAtividade(e.target.checked)} />
              <div>
                <div className="text-sm font-medium">Incluir navegação, apps e vídeos da Minha Atividade</div>
                <div className="text-xs text-muted">Por padrão ficam fora da triagem; pesquisas, Maps, Gemini e Assistente entram.</div>
              </div>
            </label>
          )}

          {!!meta?.fotos_google && (
            <label className="flex cursor-pointer items-start gap-3">
              <input type="checkbox" className="mt-1 size-4 accent-[var(--accent)]" checked={fotos} onChange={(e) => setFotos(e.target.checked)} />
              <div>
                <div className="text-sm font-medium">Incluir o Google Fotos</div>
                <div className="text-xs text-muted">Por padrão as mídias do Google Fotos ficam fora da triagem; numa conversa escolhida, entram.</div>
              </div>
            </label>
          )}

          <label className="flex flex-wrap items-center gap-x-3 gap-y-1.5 rounded-xl border border-border p-3 text-sm">
            <span className="font-medium">Em paralelo</span>
            <input
              className="input w-20 text-center"
              type="number"
              min={1}
              max={64}
              placeholder={sel ? String(sel.max_concorrencia) : ""}
              value={paralelo}
              onChange={(e) => setParalelo(e.target.value)}
            />
            <span className="min-w-48 flex-1 text-xs text-muted">conversas ao mesmo tempo (vazio: o do perfil). Baixe se o provedor responder 429.</span>
          </label>

          {sel?.remoto && !bloqueio && (
            <div className="flex gap-2 rounded-xl border border-warn/40 bg-warn/5 p-3 text-xs text-warn">
              <ShieldAlert className="size-4 shrink-0" />
              As transcrições serão enviadas a um provedor externo ({sel.base_url}). O envio fica registrado na análise e na auditoria do caso.
            </div>
          )}
          {bloqueio && (
            <div className="flex gap-2 rounded-xl border border-danger/40 p-3 text-xs text-danger">
              <TriangleAlert className="size-4 shrink-0" />
              <span>
                {bloqueio}{" "}
                {bloqueio.includes("Configurações") && (
                  <Link to="/caso" className="underline" onClick={onClose}>
                    Abrir configurações
                  </Link>
                )}
              </span>
            </div>
          )}

          {est && (
            <div className="fade-in grid grid-cols-2 gap-x-6 gap-y-1.5 rounded-xl bg-surface-2/60 p-4 text-sm sm:grid-cols-3">
              <Dado k="Itens" v={num(est.itens)} d={est.repetidos ? `+${num(est.repetidos)} repetidos herdam` : undefined} />
              <Dado k="Conversas / blocos" v={`${num(est.conversas)} / ${num(est.blocos)}`} d={`${est.concorrencia} em paralelo`} />
              <Dado k="Tempo estimado" v={tempo(est.segundos)} />
              <Dado k="Tokens de entrada" v={num(est.tokens_entrada)} />
              <Dado k="Tokens de saída" v={num(est.tokens_saida)} />
              <Dado
                k="Custo estimado"
                v={est.custo_usd == null ? "—" : `US$ ${est.custo_usd.toFixed(2)}`}
                d={est.custo_usd == null && est.remoto ? "preços não configurados" : undefined}
              />
              {est.com_mensagens && est.por_tipo && (
                <div className="col-span-full mt-1 text-xs text-muted">
                  {Object.entries(est.por_tipo)
                    .sort((x, y) => y[1] - x[1])
                    .map(([t, n]) => `${num(n)} ${ROTULO_TIPO_ANALISE[t] ?? t}`)
                    .join(" · ")}
                  {est.contexto ? ` · mais ${num(est.contexto)} linhas só de contexto (ligações, avisos, mensagens curtas, mídias sem texto)` : ""}
                </div>
              )}
              {!est.briefing && (
                <div className="col-span-full mt-1 text-xs text-warn">O caso não tem briefing: a relevância será avaliada de forma genérica.</div>
              )}
              <div className="col-span-full mt-1 text-[0.6875rem] text-faint">{est.observacao}</div>
            </div>
          )}

          <div className="flex justify-end gap-2 border-t border-border pt-4">
            <button className="btn" onClick={() => estimar.mutate()} disabled={!!bloqueio || estimar.isPending}>
              <Calculator className="size-4" /> {estimar.isPending ? "Estimando…" : "Estimar"}
            </button>
            <button className="btn btn-primary" onClick={() => iniciar.mutate()} disabled={!!bloqueio || !est || iniciar.isPending}>
              <Play className="size-4" /> Iniciar análise
            </button>
          </div>
        </div>
      )}
    </Modal>
  );
}

function Dado({ k, v, d }: { k: string; v: string; d?: string }) {
  return (
    <div>
      <div className="text-xs text-faint">{k}</div>
      <div className="font-medium tabular-nums">{v}</div>
      {d && <div className="text-[0.6875rem] text-muted">{d}</div>}
    </div>
  );
}
