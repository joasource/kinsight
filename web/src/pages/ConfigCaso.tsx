import { invalidarTudo } from "@/lib/invalidar";
import clsx from "clsx";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Cpu, Download, Gauge, FileText, Scale, FolderOutput, Plus, RefreshCw, Save, Share2, ShieldAlert, Sparkles, Trash2, TriangleAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "@/api/client";
import type { CasoSelecionado, Categoria, ConfigSalva, DeteccaoJanela, PerfilCriado, PerfilLlm, PerfisLlm, ConfigCaso as TConfig, Tarefa } from "@/api/types";
import { AcessosCaso } from "@/components/Acessos";
import { CampoCaminho } from "@/components/Caminho";
import { FormCalibrar, FormComparar } from "@/components/Janela";
import { Cabecalho } from "@/components/Layout";
import { Carregando, useToast } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { useCaso } from "@/lib/caso";
import { fusos } from "./Casos";

const ROTULOS: Record<string, string> = {
  timezone: "fuso horário",
  sessao_gap_minutos: "intervalo de sessão",
  confianca_baixa: "limiar de confiança",
};

function Campo({ titulo, ajuda, children }: { titulo: string; ajuda?: string; children: React.ReactNode }) {
  return (
    <div>
      <div className="mb-1.5 text-sm font-medium">{titulo}</div>
      {children}
      {ajuda && <div className="mt-1 text-xs text-muted">{ajuda}</div>}
    </div>
  );
}

export default function ConfigCaso() {
  const { admin, podeEditar } = useAuth();
  const { caso, recarregar } = useCaso();
  const qc = useQueryClient();
  const nav = useNavigate();
  const toast = useToast();
  const { data } = useQuery({ queryKey: ["caso-config"], queryFn: () => api.get<CasoSelecionado>("/caso") });
  const [f, setF] = useState<TConfig | null>(null);
  const [pendente, setPendente] = useState<string[]>([]);
  const [destino, setDestino] = useState("");
  useEffect(() => {
    if (data) setF(data.config);
  }, [data]);

  const iniciar = useMutation({
    mutationFn: (body: { operacao: string; parametros?: Record<string, unknown> }) => api.post<Tarefa>("/tarefas", body),
    onSuccess: (t) => nav(`/tarefas/${t.id}`),
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const salvar = useMutation({
    mutationFn: () => api.put<ConfigSalva>("/caso/config", f),
    onSuccess: (r) => {
      toast("Configuração salva.");
      setPendente((p) => [...new Set([...p, ...r.reprocessar])]);
      qc.invalidateQueries({ queryKey: ["caso-config"] });
      qc.invalidateQueries({ queryKey: ["meta"] });
      // Fuso novo: a lista de casos traz o fuso de exibição; o resto é refeito para sair já nele.
      const fusoMudou = r.config.timezone !== data?.config.timezone;
      recarregar().then(() => {
        if (fusoMudou) invalidarTudo(qc);
      });
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });

  if (!data || !f) return <Carregando tela />;
  const alterado = JSON.stringify(f) !== JSON.stringify(data.config);
  return (
    <div className="flex h-full flex-col">
      <Cabecalho titulo="Configurações do caso" sub={`${data.slug} · ${data.pasta}`} />
      <div className="min-h-0 flex-1 overflow-y-auto p-6">
        <div className="mx-auto max-w-3xl space-y-5">
          {pendente.length > 0 && (
            <div className="card flex flex-wrap items-center justify-between gap-3 border-warn/50 p-4">
              <div className="flex gap-2 text-sm">
                <TriangleAlert className="mt-0.5 size-4 shrink-0 text-warn" />
                <div>
                  <b>{pendente.map((p) => ROTULOS[p] ?? p).join(", ")}</b> mudou. O acervo continua com os valores antigos até ser reprocessado.
                </div>
              </div>
              <button className="btn btn-primary" onClick={() => iniciar.mutate({ operacao: "reprocessar" })} disabled={iniciar.isPending}>
                <RefreshCw className="size-4" /> Reprocessar agora
              </button>
            </div>
          )}
          <form
            className="card space-y-4 p-6"
            onSubmit={(e) => {
              e.preventDefault();
              salvar.mutate();
            }}
          >
            <fieldset disabled={!admin} className="space-y-4">
              <Campo titulo="Nome do caso">
                <input className="input w-full" value={f.nome} onChange={(e) => setF({ ...f, nome: e.target.value })} maxLength={120} />
              </Campo>
              <Campo titulo="Descrição">
                <textarea
                  className="input h-20 w-full resize-none"
                  value={f.descricao ?? ""}
                  onChange={(e) => setF({ ...f, descricao: e.target.value || null })}
                  maxLength={2000}
                />
              </Campo>
              <div className="grid gap-4 sm:grid-cols-3">
                <Campo titulo="Fuso horário" ajuda="Exibição dos horários (gravados em UTC). America/Sao_Paulo = UTC−3.">
                  <select className="input w-full" value={f.timezone} onChange={(e) => setF({ ...f, timezone: e.target.value })}>
                    {fusos().map((z) => (
                      <option key={z}>{z}</option>
                    ))}
                  </select>
                </Campo>
                <Campo titulo="Nova sessão após (min)" ajuda="Intervalo sem áudios que separa sessões de conversa.">
                  <input
                    className="input w-full"
                    type="number"
                    min={1}
                    max={1440}
                    value={f.sessao_gap_minutos}
                    onChange={(e) => setF({ ...f, sessao_gap_minutos: Number(e.target.value) })}
                  />
                </Campo>
                <Campo titulo="Confiança baixa abaixo de" ajuda="Transcrições de origem abaixo disso ficam marcadas como duvidosas.">
                  <input
                    className="input w-full"
                    type="number"
                    min={0}
                    max={1}
                    step={0.05}
                    value={f.confianca_baixa}
                    onChange={(e) => setF({ ...f, confianca_baixa: Number(e.target.value) })}
                  />
                </Campo>
              </div>
              <SecaoLlm f={f} setF={setF} />
              <div className="space-y-4 border-t border-border pt-5">
                <div className="flex items-center gap-2 font-semibold">
                  <FileText className="size-4 text-accent" /> Relatório
                </div>
                <div className="grid gap-4 sm:grid-cols-3">
                  <Campo titulo="Órgão / unidade">
                    <input className="input w-full" value={f.orgao ?? ""} maxLength={200} onChange={(e) => setF({ ...f, orgao: e.target.value || null })} />
                  </Campo>
                  <Campo titulo="Procedimento" ajuda="Inquérito, IPL ou processo.">
                    <input
                      className="input w-full"
                      value={f.procedimento ?? ""}
                      maxLength={200}
                      onChange={(e) => setF({ ...f, procedimento: e.target.value || null })}
                    />
                  </Campo>
                  <Campo titulo="Responsável">
                    <input
                      className="input w-full"
                      value={f.responsavel ?? ""}
                      maxLength={200}
                      onChange={(e) => setF({ ...f, responsavel: e.target.value || null })}
                    />
                  </Campo>
                  <Campo titulo="Nº do relatório">
                    <input
                      className="input w-full"
                      value={f.numero_relatorio ?? ""}
                      maxLength={60}
                      onChange={(e) => setF({ ...f, numero_relatorio: e.target.value || null })}
                    />
                  </Campo>
                  <Campo titulo="Operação">
                    <input
                      className="input w-full"
                      value={f.operacao ?? ""}
                      maxLength={200}
                      onChange={(e) => setF({ ...f, operacao: e.target.value || null })}
                    />
                  </Campo>
                  <Campo titulo="Autos">
                    <input className="input w-full" value={f.autos ?? ""} maxLength={300} onChange={(e) => setF({ ...f, autos: e.target.value || null })} />
                  </Campo>
                  <Campo titulo="Destinatário">
                    <input
                      className="input w-full"
                      value={f.destinatario ?? ""}
                      maxLength={300}
                      onChange={(e) => setF({ ...f, destinatario: e.target.value || null })}
                    />
                  </Campo>
                </div>
                <Campo titulo="Cabeçalho" ajuda="Linhas abaixo do órgão: unidade, endereço, telefone.">
                  <textarea
                    className="input w-full"
                    rows={2}
                    value={f.cabecalho_relatorio ?? ""}
                    maxLength={600}
                    onChange={(e) => setF({ ...f, cabecalho_relatorio: e.target.value || null })}
                  />
                </Campo>
                <Campo titulo="Introdução" ajuda="Objeto e contexto. Vazio: texto padrão.">
                  <textarea
                    className="input w-full"
                    rows={4}
                    value={f.introducao ?? ""}
                    maxLength={10000}
                    onChange={(e) => setF({ ...f, introducao: e.target.value || null })}
                  />
                </Campo>
                <Campo titulo="Conclusão" ajuda="Vazio: o relatório sai com o espaço marcado para escrever.">
                  <textarea
                    className="input w-full"
                    rows={4}
                    value={f.conclusao ?? ""}
                    maxLength={10000}
                    onChange={(e) => setF({ ...f, conclusao: e.target.value || null })}
                  />
                </Campo>
              </div>
              <div className="space-y-4 border-t border-border pt-5">
                <div className="flex items-center gap-2 font-semibold">
                  <Share2 className="size-4 text-accent" /> Cruzamento entre casos
                </div>
                <Campo
                  titulo="Autorização para o cruzamento entre casos"
                  ajuda="Obrigatória para comparar este caso com outros. Registre quem autorizou, o documento e a data. Toda alteração fica na auditoria."
                >
                  <textarea
                    className="input h-24 w-full resize-y text-sm"
                    value={f.autorizacao_entre_casos ?? ""}
                    onChange={(e) => setF({ ...f, autorizacao_entre_casos: e.target.value || null })}
                    maxLength={2000}
                    placeholder="Vazio: o caso não entra no cruzamento entre casos."
                  />
                </Campo>
              </div>
              <div className="space-y-4 border-t border-border pt-5">
                <div className="flex items-center gap-2 font-semibold">
                  <FolderOutput className="size-4 text-accent" /> Saídas do caso
                </div>
                <Campo
                  titulo="Pasta de saída"
                  ajuda="Onde o servidor grava relatórios, pacotes do leitor, exportações e pacotes do caso. Vazio: a pasta exports/ do caso. O que já foi gerado na pasta anterior continua listado para baixar."
                >
                  <CampoCaminho
                    modo="diretorio"
                    valor={f.pasta_saida ?? ""}
                    onChange={(v) => setF({ ...f, pasta_saida: v || null })}
                    placeholder="Padrão: pasta exports/ do caso"
                    titulo="Pasta de saída do caso"
                  />
                </Campo>
              </div>
            </fieldset>
            {admin ? (
              <div className="flex justify-end border-t border-border pt-4">
                <button className="btn btn-primary" disabled={!alterado || salvar.isPending}>
                  <Save className="size-4" /> Salvar
                </button>
              </div>
            ) : (
              <div className="text-xs text-muted">Somente administradores alteram a configuração do caso.</div>
            )}
          </form>

          {admin && caso && <AcessosCaso slug={caso.slug} />}

          {podeEditar && (
            <div className="grid gap-4 md:grid-cols-2">
              <div className="card flex flex-col p-5">
                <div className="font-semibold">Reprocessar</div>
                <div className="mt-1 flex-1 text-sm text-muted">
                  Recalcula horário local, sessões e situação das transcrições com a configuração atual. Não relê o CSV nem altera revisões.
                </div>
                <button className="btn mt-4 self-start" onClick={() => iniciar.mutate({ operacao: "reprocessar" })} disabled={iniciar.isPending}>
                  <RefreshCw className="size-4" /> Reprocessar
                </button>
              </div>
              <div className="card flex flex-col p-5">
                <div className="font-semibold">Exportação completa</div>
                <div className="mt-1 text-sm text-muted">
                  CSV, Excel, JSONL, TXT por conversa, participantes, estatísticas, grafo GraphML e manifesto com SHA-256, gravados no servidor.
                </div>
                <div className="mt-3">
                  <CampoCaminho modo="diretorio" valor={destino} onChange={setDestino} placeholder="Padrão: pasta de saída do caso" titulo="Pasta de destino" />
                </div>
                <button
                  className="btn mt-3 self-start"
                  onClick={() => iniciar.mutate({ operacao: "exportar", parametros: { destino: destino || null } })}
                  disabled={iniciar.isPending}
                >
                  <Download className="size-4" /> Gerar exportação
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

/** Modelo detectado no Ollama (sem perfil no config.yaml): de onde vêm os ajustes e o botão para fixá-lo. */
function PerfilDetectado({ perfil, onCriado }: { perfil?: PerfilLlm; onCriado: (nome: string) => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const criar = useMutation({
    mutationFn: () => api.post<PerfilCriado>(`/llm/perfis/${encodeURIComponent(perfil!.nome)}/criar`, {}),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["llm-perfis"] });
      onCriado(r.perfil);
      toast(`Perfil ${r.perfil} criado no config.yaml. Salve a configuração para o caso usá-lo.`);
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  if (!perfil?.detectado) return null;
  return (
    <div className="mt-2 space-y-1.5 rounded-md border border-border p-2.5 text-xs">
      <div>
        Modelo <b>{perfil.modelo}</b> detectado no Ollama, sem perfil no config.yaml. Usa os ajustes de <b>{perfil.herda_de}</b> (janela{" "}
        {perfil.context_window.toLocaleString("pt-BR")} tokens): calibre antes de uso pesado.
      </div>
      <button
        type="button"
        className="btn btn-ghost text-xs"
        onClick={() => criar.mutate()}
        disabled={criar.isPending}
        title="Grava o perfil no config.yaml com esses ajustes (cópia de segurança e auditoria; vale sem reiniciar)."
      >
        <Plus className="size-3.5" /> {criar.isPending ? "Criando…" : "Criar perfil"}
      </button>
    </div>
  );
}

/** Janela de contexto que o modelo aceita × a do perfil, situação na GPU e sugestão (só leitura). */
function DetectarJanela({ perfil, ollama }: { perfil: string; ollama: boolean }) {
  const m = useMutation({ mutationFn: () => api.get<DeteccaoJanela>(`/llm/perfis/${encodeURIComponent(perfil)}/detectar`) });
  const [aberto, setAberto] = useState<"calibrar" | "comparar" | null>(null);
  const alternar = (x: "calibrar" | "comparar") => setAberto((a) => (a === x ? null : x));
  const d = m.data?.perfil === perfil ? m.data : undefined;
  return (
    <div className="mt-2 space-y-2">
      <div className="flex flex-wrap gap-1">
        <button type="button" className="btn btn-ghost text-xs" onClick={() => m.mutate()} disabled={m.isPending}>
          <Cpu className="size-3.5" /> {m.isPending ? "Consultando…" : "Detectar janela do modelo"}
        </button>
        {ollama && (
          <button
            type="button"
            className="btn btn-ghost text-xs"
            onClick={() => alternar("calibrar")}
            title="Mede até onde a janela cabe inteira na GPU e prova a qualidade com fatos plantados numa conversa fictícia (nenhum dado do caso). Leva de 15 a 25 minutos; não rode com outra tarefa usando a GPU."
          >
            <Gauge className="size-3.5" /> Calibrar automaticamente
          </button>
        )}
        <button
          type="button"
          className="btn btn-ghost text-xs"
          onClick={() => alternar("comparar")}
          title="Gera fatos e dossiês de conversas do caso com a janela atual e com outra, num rascunho (o caso não muda), e diz se a outra piora. Aprovada, dá para gravar."
        >
          <Scale className="size-3.5" /> Comparar janelas
        </button>
      </div>
      {aberto === "calibrar" && <FormCalibrar perfil={perfil} onClose={() => setAberto(null)} />}
      {aberto === "comparar" && <FormComparar perfil={perfil} onClose={() => setAberto(null)} />}
      {m.isError && <div className="text-xs text-danger">{String((m.error as Error).message)}</div>}
      {d && (
        <div className="space-y-1 rounded-md border border-border p-2.5 text-xs">
          <div>
            Perfil <b>{d.perfil}</b> · janela {d.context_window.toLocaleString("pt-BR")} tokens (resposta até {d.max_tokens_saida.toLocaleString("pt-BR")})
          </div>
          {d.janela_modelo != null && <div>Máximo do modelo: {d.janela_modelo.toLocaleString("pt-BR")} tokens</div>}
          {d.avisos.map((a) => (
            <div key={a} className="text-muted">
              • {a}
            </div>
          ))}
          {d.calibracao && (
            <div className={clsx(d.calibracao.desatualizada && "text-warn")}>
              Última calibração:{" "}
              <Link to={`/tarefas/${d.calibracao.tarefa}`} className="text-accent hover:underline">
                tarefa #{d.calibracao.tarefa}
              </Link>
              {d.calibracao.em && ` em ${new Date(d.calibracao.em).toLocaleString("pt-BR")}`} · cabe até{" "}
              {d.calibracao.maximo ? d.calibracao.maximo.context_window.toLocaleString("pt-BR") : "—"} · recomendada{" "}
              <b>{d.calibracao.recomendacao ? d.calibracao.recomendacao.context_window.toLocaleString("pt-BR") : "—"}</b>
              {!d.calibracao.com_qualidade && " (sem prova de qualidade)"}
              {d.calibracao.desatualizada && " · desatualizada"}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function SecaoLlm({ f, setF }: { f: TConfig; setF: (f: TConfig) => void }) {
  const { data: pf } = useQuery({
    queryKey: ["llm-perfis"],
    queryFn: () => api.get<PerfisLlm>("/llm/perfis"),
  });
  const setCat = (i: number, c: Partial<Categoria>) => setF({ ...f, categorias: f.categorias.map((x, j) => (j === i ? { ...x, ...c } : x)) });
  const chaveValida = (k: string) => /^[a-z0-9_]+$/.test(k);
  return (
    <div className="space-y-4 border-t border-border pt-5">
      <div className="flex items-center gap-2 font-semibold">
        <Sparkles className="size-4 text-accent" /> Análise por IA
      </div>
      <Campo
        titulo="Briefing da investigação"
        ajuda="Objetivo, investigados (nomes completos, apelidos, telefones), pessoas relacionadas e fatos já conhecidos. O modelo usa este texto para julgar a relevância de cada áudio; mudá-lo faz a próxima análise refazer os blocos."
      >
        <textarea
          className="input h-56 w-full resize-y leading-relaxed"
          value={f.briefing ?? ""}
          onChange={(e) => setF({ ...f, briefing: e.target.value || null })}
          maxLength={20000}
          placeholder="Ex.: A investigação apura… O investigado principal é Fulano de Tal, conhecido como…"
        />
      </Campo>
      <div className="grid gap-4 sm:grid-cols-2">
        <Campo titulo="Perfil de LLM padrão" ajuda="Pode ser trocado a cada análise.">
          <select className="input w-full" value={f.llm_perfil ?? ""} onChange={(e) => setF({ ...f, llm_perfil: e.target.value || null })}>
            <option value="">Padrão da instalação{pf ? ` (${pf.perfis.find((p) => p.nome === pf.padrao)?.nome ?? pf.padrao})` : ""}</option>
            <optgroup label="Perfis do config.yaml">
              {pf?.perfis
                .filter((p) => !p.detectado)
                .map((p) => (
                  <option key={p.nome} value={p.nome}>
                    {p.nome} · {p.modelo} {p.remoto ? "(externo)" : "(local)"}
                  </option>
                ))}
            </optgroup>
            {pf?.perfis.some((p) => p.detectado) && (
              <optgroup label="Detectados no Ollama">
                {pf.perfis
                  .filter((p) => p.detectado)
                  .map((p) => (
                    <option key={p.nome} value={p.nome}>
                      {p.modelo}
                      {p.apelidos.length ? ` (= ${p.apelidos.join(", ")})` : ""} · ajustes de {p.herda_de}
                    </option>
                  ))}
              </optgroup>
            )}
          </select>
          {pf && (
            <PerfilDetectado perfil={pf.perfis.find((p) => p.nome === (f.llm_perfil || pf.padrao))} onCriado={(nome) => setF({ ...f, llm_perfil: nome })} />
          )}
          {pf && (
            <DetectarJanela perfil={f.llm_perfil || pf.padrao} ollama={pf.perfis.find((p) => p.nome === (f.llm_perfil || pf.padrao))?.tipo === "ollama"} />
          )}
        </Campo>
        <Campo
          titulo="Autorização para LLM externo"
          ajuda="Obrigatória para enviar transcrições a provedor fora da rede (ex.: OpenAI). Registre quem autorizou, o documento e a data. Toda alteração fica na auditoria."
        >
          <textarea
            className="input h-24 w-full resize-y text-sm"
            value={f.autorizacao_llm_externo ?? ""}
            onChange={(e) => setF({ ...f, autorizacao_llm_externo: e.target.value || null })}
            maxLength={2000}
            placeholder="Vazio: somente modelos locais."
          />
          {f.autorizacao_llm_externo && (
            <div className="mt-1 flex items-center gap-1 text-xs text-warn">
              <ShieldAlert className="size-3.5" /> Envio externo liberado neste caso.
            </div>
          )}
        </Campo>
      </div>
      <Campo
        titulo="Categorias"
        ajuda="Chave curta (letras minúsculas, números e _) e descrição do que entra na categoria. O modelo só usa as chaves desta lista."
      >
        <div className="space-y-1.5">
          {f.categorias.map((c, i) => (
            <div key={i} className="flex gap-1.5">
              <input
                className={clsx("input w-48 font-mono text-xs", !chaveValida(c.chave) && "border-danger")}
                value={c.chave}
                onChange={(e) => setCat(i, { chave: e.target.value.toLowerCase().replace(/\s+/g, "_") })}
                maxLength={40}
              />
              <input className="input min-w-0 flex-1 text-sm" value={c.descricao} onChange={(e) => setCat(i, { descricao: e.target.value })} maxLength={300} />
              <button
                type="button"
                className="btn btn-ghost px-2 text-faint hover:text-danger"
                onClick={() => setF({ ...f, categorias: f.categorias.filter((_, j) => j !== i) })}
                title="Remover"
              >
                <Trash2 className="size-4" />
              </button>
            </div>
          ))}
          <button
            type="button"
            className="btn btn-ghost px-2 text-xs text-accent"
            onClick={() => setF({ ...f, categorias: [...f.categorias, { chave: "nova_categoria", descricao: "Descreva o que entra aqui" }] })}
            disabled={f.categorias.length >= 40}
          >
            <Plus className="size-3.5" /> Adicionar categoria
          </button>
        </div>
      </Campo>
    </div>
  );
}
